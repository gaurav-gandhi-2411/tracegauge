# Copyright 2026 Gaurav Gandhi
# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

"""0.17.3 price table: Opus 5.6 / Sonnet 5.6 and the 2027-01-02 re-stamp.

Page fixture: the model table plus the "Data residency pricing", "Fast mode pricing" and "Web
search tool" sections copied verbatim from the saved official page (sha256
04f664dbf11c8bcafb8317f951666f3b4d736c542b754cb82b47c92933d7d5c2, retrieved 2027-01-02). Every
dollar figure is hand-computed from the page's per-MTok rates in the comment above it, never
read back from the code under test. No network.
"""

from datetime import date
from pathlib import Path
from typing import Any

import pytest
from scripts.check_price_table_vs_vendor import (
    compare_modifiers,
    compare_table,
    main,
    parse_vendor_modifiers,
    parse_vendor_table,
)
from tracegauge._digest import TurnDigest
from tracegauge.cost import (
    STALE_THRESHOLD_DAYS,
    _resolve_model,
    check_price_table_staleness,
    compute_turn_cost,
    load_price_table,
)

_PAGE = Path(__file__).parent / "fixtures" / "pricing" / "anthropic_pricing_2027-01-02_excerpt.md"
_PAGE_TEXT = _PAGE.read_text(encoding="utf-8")
_BUNDLED = Path(__file__).resolve().parent.parent / "tracegauge" / "data" / "prices.json"
_PRICES: dict[str, Any] = load_price_table(_BUNDLED)

_OPUS, _SONNET = "claude-opus-5-6", "claude-sonnet-5-6"


def _big(model: str, *, speed: str = "", geo: str = "") -> TurnDigest:
    """1M fresh, 2M read, 1M written (0.6M for 5 minutes, 0.4M for 1 hour), 0.1M out."""
    return TurnDigest(
        turn_index=0,
        role="ai",
        tool_names=[],
        content_snippet="",
        token_count_input=4_000_000,
        token_count_output=100_000,
        cache_read=2_000_000,
        h2_duplicate=False,
        cache_creation=1_000_000,
        model=model,
        request_count=1,
        cache_creation_1h=400_000,
        cache_creation_tier_known=1_000_000,
        speed=speed,
        inference_geo=geo,
    )


# --- the bundled table against the 2027-01-02 page --------------------------------------------


def test_bundled_table_matches_the_page_rows_and_modifiers() -> None:
    assert compare_table(_PRICES, parse_vendor_table(_PAGE_TEXT)) == ([], [], [])
    assert compare_modifiers(_PRICES, parse_vendor_modifiers(_PAGE_TEXT)) == ([], [])


def test_vendor_check_exits_zero_on_the_bundled_table(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--page", str(_PAGE)]) == 0
    assert capsys.readouterr().out.startswith("OK: 24 page rows")


# --- Opus 5.6 / Sonnet 5.6 --------------------------------------------------------------------


@pytest.mark.parametrize("model", [_OPUS, _SONNET])
def test_new_models_resolve_exactly_and_with_a_suffix(model: str) -> None:
    # 0.17.2 returned no key for these ids, so their turns were left out of total_usd.
    assert _resolve_model(model, _PRICES) == (model, False, "")
    assert _resolve_model(f"{model}-20261221", _PRICES)[0] == model
    assert _resolve_model(f"{model}[1m]", _PRICES)[0] == model


@pytest.mark.parametrize(
    ("model", "fresh", "read", "write", "out", "total"),
    [
        # $4 in, $20 out, read 0.05x = $0.20, 5m write $5, 1h write $8:
        # 4.00 + 0.40 + (3.00 + 3.20) + 2.00 = 12.60
        (_OPUS, 4.00, 0.40, 6.20, 2.00, 12.60),
        # $2 in, $10 out, read 0.05x = $0.10, 5m write $2.50, 1h write $4:
        # 2.00 + 0.20 + (1.50 + 1.60) + 1.00 = 6.30
        (_SONNET, 2.00, 0.20, 3.10, 1.00, 6.30),
    ],
)
def test_standard_turn_hand_computed(
    model: str, fresh: float, read: float, write: float, out: float, total: float
) -> None:
    tc = compute_turn_cost(_big(model), _PRICES)
    assert tc.priced and tc.model_key == model
    assert tc.fresh_cost == pytest.approx(fresh, rel=1e-9)
    assert tc.cache_read_cost == pytest.approx(read, rel=1e-9)
    assert tc.cache_creation_cost == pytest.approx(write, rel=1e-9)
    assert tc.output_cost == pytest.approx(out, rel=1e-9)
    assert tc.total_usd == pytest.approx(total, rel=1e-9)


def test_opus_5_6_fast_and_geo_hand_computed() -> None:
    # Fast $8 in / $40 out; read $0.40; 5m write $10; 1h write $16:
    # 8.00 + 0.80 + (6.00 + 6.40) + 4.00 = 25.20; with inference_geo=us x1.1 = 27.72
    fast = compute_turn_cost(_big(_OPUS, speed="fast"), _PRICES)
    assert fast.total_usd == pytest.approx(25.20, rel=1e-9)
    assert (fast.fast_requests, fast.fast_unsupported_requests) == (1, 0)
    both = compute_turn_cost(_big(_OPUS, speed="fast", geo="us"), _PRICES)
    assert both.total_usd == pytest.approx(27.72, rel=1e-9)


def test_sonnet_5_6_has_no_fast_rates_and_takes_the_geo_multiplier() -> None:
    # The page lists no fast mode for Sonnet 5.6: priced standard (6.30) and counted.
    fast = compute_turn_cost(_big(_SONNET, speed="fast"), _PRICES)
    assert fast.total_usd == pytest.approx(6.30, rel=1e-9)
    assert (fast.fast_requests, fast.fast_unsupported_requests) == (0, 1)
    # 6.30 x 1.1 = 6.93
    assert compute_turn_cost(_big(_SONNET, geo="us"), _PRICES).total_usd == pytest.approx(
        6.93, rel=1e-9
    )


# --- the re-stamp -------------------------------------------------------------------------------


def test_every_active_entry_is_stamped_2027_01_02() -> None:
    assert _PRICES["as_of"] == "2027-01-02"
    stamps = {v["as_of"] for v in _PRICES["models"].values() if not v.get("retired")}
    assert stamps == {"2027-01-02"}


def test_freshness_gate_is_green_until_the_threshold() -> None:
    last_green = date(2027, 1, 2).toordinal() + STALE_THRESHOLD_DAYS
    assert check_price_table_staleness(_PRICES, today=date.fromordinal(last_green)) == []
    assert check_price_table_staleness(_PRICES, today=date.fromordinal(last_green + 1)) != []
