# Copyright 2026 Gaurav Gandhi
# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

"""0.17.2 price table: Fable 5.2 / Mythos 5.2, Opus 4.8 without fast mode, four retirements, and
the 2026-12-17 re-stamp.

Page fixture: the model table plus the "Data residency pricing", "Fast mode pricing" and "Web
search tool" sections copied verbatim from the saved official page (sha256
723e71f57cc9ba6f3c96ea5de4c09f369375e40f4baf46e14013563951db700d, retrieved 2026-12-17).
Retirement dates: the model-deprecations page (sha256
352de7be83c9cbd4b8bc36bbc8ef49fbd4529e205a0b08351170160320575307, retrieved 2026-12-17). Every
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

_FIXTURES = Path(__file__).parent / "fixtures" / "pricing"
_PAGE = _FIXTURES / "anthropic_pricing_2026-12-17_excerpt.md"
_PAGE_TEXT = _PAGE.read_text(encoding="utf-8")
_OCT_PAGE = _FIXTURES / "anthropic_pricing_2026-10-09_excerpt.md"
_BUNDLED = Path(__file__).resolve().parent.parent / "tracegauge" / "data" / "prices.json"
_PRICES: dict[str, Any] = load_price_table(_BUNDLED)

_NEW = ("claude-fable-5-2", "claude-mythos-5-2")
_RETIRED = {
    "claude-opus-4-1": "2026-08-05",
    "claude-opus-4": "2026-06-15",
    "claude-sonnet-4-5": "2026-11-30",
    "claude-sonnet-4": "2026-06-15",
}


def _turn(
    model: str,
    *,
    fresh: int = 0,
    created: int = 0,
    one_hour: int = 0,
    read: int = 0,
    out: int = 0,
    speed: str = "",
    geo: str = "",
) -> TurnDigest:
    return TurnDigest(
        turn_index=0,
        role="ai",
        tool_names=[],
        content_snippet="",
        token_count_input=fresh + created + read,
        token_count_output=out,
        cache_read=read,
        h2_duplicate=False,
        cache_creation=created,
        model=model,
        request_count=1,
        cache_creation_1h=one_hour,
        cache_creation_tier_known=created,
        speed=speed,
        inference_geo=geo,
    )


# --- the bundled table against the 2026-12-17 page --------------------------------------------


def test_bundled_table_matches_the_december_page_rows() -> None:
    assert compare_table(_PRICES, parse_vendor_table(_PAGE_TEXT)) == ([], [], [])


def test_bundled_table_matches_the_december_page_modifiers() -> None:
    assert compare_modifiers(_PRICES, parse_vendor_modifiers(_PAGE_TEXT)) == ([], [])


def test_vendor_check_exits_zero_on_the_bundled_table(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--page", str(_PAGE)]) == 0
    assert capsys.readouterr().out.startswith("OK: 22 page rows")


def test_the_october_page_no_longer_matches_the_bundled_table() -> None:
    # Fable/Mythos 5.2 are absent from the October page; that is case (c), a non-retired entry
    # the page does not list -- the check notices a table/page pairing that drifted.
    stale = compare_table(_PRICES, parse_vendor_table(_OCT_PAGE.read_text(encoding="utf-8")))[2]
    assert {s.split(":")[0] for s in stale} == set(_NEW)


# --- Fable 5.2 / Mythos 5.2 ------------------------------------------------------------------


@pytest.mark.parametrize("model", _NEW)
def test_new_models_resolve_exactly_by_date_suffix_and_by_prefix(model: str) -> None:
    assert _resolve_model(model, _PRICES) == (model, False, "")
    assert _resolve_model(f"{model}-20261201", _PRICES)[0] == model
    assert _resolve_model(f"{model}[1m]", _PRICES)[0] == model


def test_the_5_2_prefix_does_not_capture_dated_fable_5() -> None:
    # "claude-fable-5-20260801" starts with "claude-fable-5-2"; the date suffix is stripped
    # before any prefix is tried, so it must stay Fable 5.
    assert _resolve_model("claude-fable-5-20260801", _PRICES)[0] == "claude-fable-5"
    assert _resolve_model("claude-mythos-5-20260801", _PRICES)[0] == "claude-mythos-5"


@pytest.mark.parametrize("model", _NEW)
def test_new_models_standard_turn_hand_computed(model: str) -> None:
    # $8 in, $40 out, cache hit 0.025x = $0.20, 5m write 1.25x = $10.
    # 300k fresh = 2.40; 600k read = 0.12; 100k write = 1.00; 200k out = 8.00 -> 11.52
    tc = compute_turn_cost(
        _turn(model, fresh=300_000, read=600_000, created=100_000, out=200_000), _PRICES
    )
    assert tc.priced and tc.model_key == model
    assert tc.fresh_cost == pytest.approx(2.40, rel=1e-9)
    assert tc.cache_read_cost == pytest.approx(0.12, rel=1e-9)
    assert tc.cache_creation_cost == pytest.approx(1.00, rel=1e-9)
    assert tc.output_cost == pytest.approx(8.00, rel=1e-9)
    assert tc.total_usd == pytest.approx(11.52, rel=1e-9)


@pytest.mark.parametrize("model", _NEW)
def test_new_models_fast_and_geo_hand_computed(model: str) -> None:
    # Fast $16 in / $80 out; read 0.025x = $0.40; 5m write $20; 1h write $32.
    # 1M fresh 16.00 + 2M read 0.80 + (0.6M*20 + 0.4M*32 = 12.00 + 12.80) + 0.1M out 8.00
    #   = 49.60; with inference_geo=us x1.1 = 54.56
    big = {"fresh": 1_000_000, "created": 1_000_000, "one_hour": 400_000, "read": 2_000_000}
    fast = compute_turn_cost(_turn(model, out=100_000, speed="fast", **big), _PRICES)
    assert fast.total_usd == pytest.approx(49.60, rel=1e-9)
    assert (fast.fast_requests, fast.fast_unsupported_requests) == (1, 0)
    both = compute_turn_cost(_turn(model, out=100_000, speed="fast", geo="us", **big), _PRICES)
    assert both.total_usd == pytest.approx(54.56, rel=1e-9)


# --- Opus 4.8 fast mode removed ----------------------------------------------------------------


def test_opus_4_8_has_no_fast_rates_and_prices_fast_turns_at_standard() -> None:
    entry = _PRICES["models"]["claude-opus-4-8"]
    assert "fast_input_usd_per_mtok" not in entry and "fast_output_usd_per_mtok" not in entry
    # Standard $5 / $25: 1M*5 + 0.1M*25 = 7.50, counted as an unsupported fast request.
    tc = compute_turn_cost(
        _turn("claude-opus-4-8", fresh=1_000_000, out=100_000, speed="fast"), _PRICES
    )
    assert tc.total_usd == pytest.approx(7.50, rel=1e-9)
    assert (tc.fast_requests, tc.fast_unsupported_requests) == (0, 1)


# --- retirements ---------------------------------------------------------------------------------


@pytest.mark.parametrize(("model", "retired_on"), sorted(_RETIRED.items()))
def test_retired_per_the_deprecations_page_and_still_priced(model: str, retired_on: str) -> None:
    entry = _PRICES["models"][model]
    assert entry["retired"] is True
    assert entry["retired_on"] == retired_on
    assert entry["retired_source"].endswith("/model-deprecations")
    # Old transcripts still price: $3/$15 (Sonnet 4.x) or $15/$75 (Opus 4 / 4.1), 1M in.
    tc = compute_turn_cost(_turn(model, fresh=1_000_000), _PRICES)
    assert tc.priced and tc.total_usd == pytest.approx(entry["input_usd_per_mtok"], rel=1e-9)


def test_retired_entries_are_exempt_from_the_staleness_guard() -> None:
    far = date(2030, 1, 1)
    flagged = {key for key, *_ in check_price_table_staleness(_PRICES, today=far)}
    assert flagged.isdisjoint(_RETIRED)
    active = {k for k, v in _PRICES["models"].items() if not v.get("retired")}
    assert flagged == active


# --- the re-stamp -------------------------------------------------------------------------------


def test_every_active_entry_is_stamped_2026_12_17() -> None:
    assert _PRICES["as_of"] == "2026-12-17"
    stamps = {v["as_of"] for v in _PRICES["models"].values() if not v.get("retired")}
    assert stamps == {"2026-12-17"}


def test_freshness_gate_is_green_until_the_threshold() -> None:
    last_green = date(2026, 12, 17).toordinal() + STALE_THRESHOLD_DAYS
    assert check_price_table_staleness(_PRICES, today=date.fromordinal(last_green)) == []
    assert check_price_table_staleness(_PRICES, today=date.fromordinal(last_green + 1)) != []
