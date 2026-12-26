"""Phase C2 shared code: data, transitions, stacked two-way FE DiD with wild cluster bootstrap-t.
Implements methods/METHODS_C2.md.

Developer and repo ids are re-hashed here with a random per-run salt (memory only). Everything
that depends on cluster order uses first-appearance order, never the hashed string, so results
do not depend on the salt.
"""

from __future__ import annotations

import hashlib
import math
import secrets
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from common import load_sessions

DAY = 86400.0
WIN = 14 * DAY
B = 1999
Z80 = 1.959964 + 0.841621
LOG_METRICS = ("log_tpt", "log_usd")
LEVEL_METRICS = ("churn", "retries", "turns")
METRICS = LOG_METRICS + LEVEL_METRICS


def hid(x: str, salt: str) -> str:
    """Salted hash used for in-memory ids."""
    return hashlib.sha256((salt + x).encode()).hexdigest()[:12]


def semver(v: str) -> tuple[int, ...]:
    """'2.1.34' -> (2, 1, 34)."""
    return tuple(int(p) for p in v.split("."))


def metric_values(r: dict) -> dict:
    """The five per-session metrics (None where undefined)."""
    tpt = r.get("tok_per_msg")
    usd = r.get("usd")
    return {
        "log_tpt": math.log(tpt) if tpt and tpt > 0 else None,
        "log_usd": math.log(usd) if usd and usd > 0 else None,
        "churn": (r["usd_create"] / usd)
        if usd and usd > 0 and r.get("usd_create") is not None
        else None,
        "retries": r.get("retries"),
        "turns": r.get("turns"),
    }


@dataclass
class S:
    """One session as C2 sees it."""

    dev: str
    repo: str
    start: float
    version: str
    vkey: tuple
    model: str | None
    week: int
    m: dict
    src: str | None = None


def load(work: Path) -> dict[str, list[S]]:
    """Known-id developers' sessions (solo transcripts excluded), sorted by start."""
    salt = secrets.token_hex(16)
    by: dict[str, list[S]] = defaultdict(list)
    for r in load_sessions(work):
        if r["dev"].startswith("solo:") or not r.get("version") or r.get("start") is None:
            continue
        iso = datetime.fromtimestamp(r["start"], tz=timezone.utc).isocalendar()
        s = S(
            hid(r["dev"], salt),
            hid(str(r.get("repo")), salt),
            r["start"],
            r["version"],
            semver(r["version"]),
            r.get("model"),
            iso[0] * 100 + iso[1],
            metric_values(r),
            r.get("src"),
        )
        by[s.dev].append(s)
    for v in by.values():
        v.sort(key=lambda s: s.start)
    return dict(by)


def modal(xs: list) -> object:
    """Most frequent non-empty value, ties broken alphabetically."""
    c = Counter(x for x in xs if x)
    if not c:
        return None
    top = max(c.values())
    return sorted(k for k, n in c.items() if n == top)[0]


@dataclass
class Treated:
    """A treated developer at one transition."""

    dev: str
    t0: float
    pre: list[S]
    post: list[S]


def transition_events(data: dict[str, list[S]]) -> dict[str, list[tuple[str, float, int]]]:
    """version -> [(dev, t0, index)] of first entry into that version from an earlier one."""
    out: dict[str, list] = defaultdict(list)
    for dev, ss in data.items():
        seen: set[str] = set()
        for i in range(1, len(ss)):
            v = ss[i].version
            if v != ss[i - 1].version and ss[i - 1].vkey < ss[i].vkey and v not in seen:
                seen.add(v)
                out[v].append((dev, ss[i].start, i))
    return out


def treated_for(
    data: dict[str, list[S]], v: str, events: list, same_model: bool = True, min_side: int = 3
) -> list[Treated]:
    """Qualifying treated developers for version v."""
    vk = semver(v)
    res = []
    for dev, t0, _ in events:
        ss = data[dev]
        pre = [s for s in ss if t0 - WIN <= s.start < t0 and s.vkey < vk]
        post = [s for s in ss if t0 <= s.start < t0 + WIN and s.version == v]
        if same_model:
            mm = modal([s.model for s in pre + post])
            pre = [s for s in pre if s.model == mm]
            post = [s for s in post if s.model == mm]
        if len(pre) >= min_side and len(post) >= min_side:
            res.append(Treated(dev, t0, pre, post))
    return res


def controls_for(
    data: dict[str, list[S]], v: str, treated: list[Treated], same_model: bool = True
) -> dict[str, list[S]]:
    """Not-yet-treated control developers' sessions for version v."""
    vk = semver(v)
    tdev = {t.dev for t in treated}
    lo = min(t.t0 for t in treated) - WIN
    hi = max(t.t0 for t in treated) + WIN
    out = {}
    for dev, ss in data.items():
        if dev in tdev:
            continue
        w = [s for s in ss if lo <= s.start < hi and s.vkey < vk]
        if same_model:
            mm = modal([s.model for s in w])
            w = [s for s in w if s.model == mm]
        if len(w) >= 3:
            out[dev] = w
    return out


# ---------------------------------------------------------------- estimator ------------------
@dataclass
class Fit:
    """A fitted effect with its wild-cluster-bootstrap-t interval."""

    beta: float
    se: float
    lo: float
    hi: float
    n: int
    clusters: int
    ybar0: float | None


def _demean(a: np.ndarray, g: np.ndarray, ng: int) -> np.ndarray:
    if a.ndim == 1:
        s = np.bincount(g, weights=a, minlength=ng)
        c = np.bincount(g, minlength=ng)
        return a - (s / np.maximum(c, 1))[g]
    out = np.empty_like(a)
    for j in range(a.shape[1]):
        out[:, j] = _demean(a[:, j], g, ng)
    return out


def _codes(a: np.ndarray) -> np.ndarray:
    """Integer codes in first-appearance order (independent of the label strings)."""
    first: dict = {}
    return np.array([first.setdefault(x, len(first)) for x in a.tolist()], dtype=int)


def fit(
    y: np.ndarray,
    d: np.ndarray,
    grp: np.ndarray,
    week: np.ndarray,
    clus: np.ndarray,
    rng: np.random.Generator,
    boot: bool = True,
) -> Fit | None:
    """y = a_grp + g_week + beta*d. grp nested in clus. Wild cluster bootstrap-t (Rademacher)."""
    n = len(y)
    gi = _codes(grp)
    _, wi = np.unique(week, return_inverse=True)
    ci = _codes(clus)
    ng, nw, nc = gi.max() + 1, wi.max() + 1, ci.max() + 1
    if nc < 10:
        return None
    yt = _demean(y.astype(float), gi, ng)
    dt = _demean(d.astype(float), gi, ng)
    if nw > 1:
        Z = np.zeros((n, nw - 1))
        Z[np.arange(n)[wi > 0], wi[wi > 0] - 1] = 1.0
        Zt = _demean(Z, gi, ng)
        keep = np.abs(Zt).sum(axis=0) > 1e-12
        Zt = Zt[:, keep]
    else:
        Zt = np.zeros((n, 0))
    if Zt.shape[1]:
        Zp = np.linalg.pinv(Zt)
        xx = dt - Zt @ (Zp @ dt)
        yy = yt - Zt @ (Zp @ yt)
    else:
        Zp = np.zeros((0, n))
        xx, yy = dt, yt
    sxx = float(xx @ xx)
    if sxx < 1e-9:
        return None
    beta = float(xx @ yy) / sxx
    e = yy - beta * xx
    k = Zt.shape[1] + 1
    adj = (nc / (nc - 1)) * ((n - 1) / max(n - k, 1))
    sg = np.bincount(ci, weights=xx * e, minlength=nc)
    se = math.sqrt(adj * float(sg @ sg)) / sxx
    if not boot or se <= 0:
        q = 1.959964
    else:
        W = rng.choice(np.array([-1.0, 1.0]), size=(nc, B))
        # beta* - beta = sum_g w_g s_g / sxx
        db = (sg @ W) / sxx
        # residual* = M_Z(w o e) - xx*db ; cluster scores of it:
        # sum_{i in g} xx_i (w_g e_i) - sum_{i in g} xx_i Zt_i . (Zp (w o e)) - sum_g xx^2 * db
        if Zt.shape[1]:
            P = np.zeros((Zt.shape[1], nc))
            for j in range(Zt.shape[1]):
                P[j] = np.bincount(ci, weights=Zp[j] * e, minlength=nc)
            C = P @ W  # (k x B)
            XZ = np.zeros((nc, Zt.shape[1]))
            for j in range(Zt.shape[1]):
                XZ[:, j] = np.bincount(ci, weights=xx * Zt[:, j], minlength=nc)
            corr = XZ @ C
        else:
            corr = 0.0
        x2 = np.bincount(ci, weights=xx * xx, minlength=nc)
        Sst = sg[:, None] * W - corr - x2[:, None] * db[None, :]
        se_b = np.sqrt(adj * (Sst**2).sum(axis=0)) / sxx
        t = np.abs(db) / np.maximum(se_b, 1e-300)
        q = float(np.quantile(t, 0.975))
    return Fit(beta, se, beta - q * se, beta + q * se, n, int(nc), None)


def stack(treated: list[Treated], controls: dict[str, list[S]], metric: str, post_fn=None):
    """Arrays (y, d, grp, week, clus, ybar0) for one transition and metric."""
    y, d, g, w, c = [], [], [], [], []
    pre0 = []
    for t in treated:
        for s, dd in [(s, 0) for s in t.pre] + [(s, 1) for s in t.post]:
            val = s.m[metric]
            if val is None:
                continue
            if dd and post_fn:
                val = post_fn(val)
            y.append(val)
            d.append(dd)
            g.append(s.dev + "|" + s.repo)
            w.append(s.week)
            c.append(s.dev)
            if not dd:
                pre0.append(val)
    for dev, ss in controls.items():
        for s in ss:
            val = s.m[metric]
            if val is None:
                continue
            y.append(val)
            d.append(0)
            g.append(dev + "|" + s.repo)
            w.append(s.week)
            c.append(dev)
    if not y or sum(d) == 0:
        return None
    return (
        np.array(y, float),
        np.array(d, float),
        np.array(g),
        np.array(w),
        np.array(c),
        float(np.mean(pre0)) if pre0 else None,
    )


def estimate(treated, controls, metric, rng, post_fn=None, boot=True) -> Fit | None:
    """Fit the DiD for one transition and metric."""
    st = stack(treated, controls, metric, post_fn)
    if st is None:
        return None
    y, d, g, w, c, ybar0 = st
    f = fit(y, d, g, w, c, rng, boot)
    if f is None:
        return None
    f.ybar0 = ybar0
    return f


def relative(metric: str, x: float, ybar0: float | None) -> float | None:
    """Convert a beta-scale quantity to a relative effect."""
    if metric in LOG_METRICS:
        return math.expm1(x)
    return x / ybar0 if ybar0 else None
