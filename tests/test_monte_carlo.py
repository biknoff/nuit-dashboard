"""Ported test suite for the NUIT dashboard Pyodide simulator.

Mirrors cocktail_audit_repo/dashboard/tests/test_dashboard.py with
two adaptations:
  - parse_profile_yaml is dropped (Account Profiles MDs are out of scope).
  - df.equals(...) replaced with list-equality (rows are dicts now).
"""
from __future__ import annotations
import sys
from pathlib import Path
import numpy as np
import pytest

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "src"))

from account_loader import load_all_specs, load_spec, ACCOUNT_KEYS
from monte_carlo import (
    StrategyParams,
    simulate_account,
    _simulate_tradeify,
    _simulate_purdia,
)


# ---------------------------------------------------------------- JSON loading


def test_all_specs_load():
    specs = load_all_specs()
    assert set(specs.keys()) == set(ACCOUNT_KEYS)
    for k, s in specs.items():
        assert "display_name" in s
        assert "seat_cost" in s
        assert "profit_split_trader" in s


def test_profile_md_yaml_parses():
    """Replaced: confirm every spec has firm field (parity check)."""
    for k in ACCOUNT_KEYS:
        s = load_spec(k)
        assert "firm" in s


def test_purdia_operator_corrections_present():
    p = load_spec("purdia_100k")
    assert p["seat_cost"] == 600
    assert p["temp_sfa"]["profit_cap_for_lfa_transfer"] == 10000
    assert p["temp_sfa"]["drawdown_amount"] == 0
    assert p["paths"]["A"]["net_profit_per_cycle"] == 1830
    assert p["paths"]["A"]["activation_fee"] == 0
    assert "B" in p["paths"] and "C" in p["paths"]


def test_tradeify_seat_costs():
    assert load_spec("tradeify_growth")["seat_cost"] == 87
    assert load_spec("tradeify_select_flex")["seat_cost"] == 100
    assert load_spec("tradeify_select_daily")["seat_cost"] == 100


# ---------------------------------------------------------------- Determinism


def test_simulator_deterministic_with_fixed_seed():
    spec = load_spec("tradeify_growth")
    strat = StrategyParams(mean=300, std=500, active_rate=0.7, sizing_scale=1.0)
    r1 = simulate_account(spec, strat, n_paths=200, horizon=120, seed=123)
    r2 = simulate_account(spec, strat, n_paths=200, horizon=120, seed=123)
    assert r1 == r2


# ---------------------------------------------------------------- Buffer math


def test_select_daily_buffer_math_1000_cycle():
    spec = load_spec("tradeify_select_daily")
    pay = spec["payout"]
    balance = 53100.0
    cycle_profit = 1000.0
    gross = min(2 * cycle_profit, pay["payout_cap"], balance - pay["buffer_floor"])
    assert gross == 1000.0
    net = gross * spec["profit_split_trader"]
    assert net == pytest.approx(900.0)


def test_select_daily_min_payout_threshold():
    spec = load_spec("tradeify_select_daily")
    pay = spec["payout"]
    cycle = pay["minimum_cycle_profit_for_min_payout"]
    balance_needed = pay["minimum_balance_for_min_payout"]
    assert cycle == 125
    assert balance_needed == 52350
    assert 2 * cycle == pay["minimum_payout"]


# ---------------------------------------------------------------- Path A math


def test_purdia_path_a_cycle_net_1830():
    spec = load_spec("purdia_100k")
    path_a = spec["paths"]["A"]
    gross = path_a["temp_sfa_gross_payout"]
    net = gross * spec["profit_split_trader"]
    assert net == pytest.approx(2430.0)
    cycle_net = net - path_a["seat_cost"]
    assert cycle_net == pytest.approx(1830.0)
    assert path_a["net_profit_per_cycle"] == 1830


def test_purdia_path_a_sim_passes_sfa_with_strong_strategy():
    spec = load_spec("purdia_100k")
    daily = np.full(252, 500.0)
    daily[:10] = 350.0
    res = _simulate_purdia(spec, daily, 252, "A")
    assert res.passed_eval
    assert res.reached_first_payout
    assert res.total_net_withdrawn == pytest.approx(2430.0)


# ---------------------------------------------------------------- Consistency


def test_growth_funded_35pct_consistency_blocks_skewed_profits():
    spec = load_spec("tradeify_growth")
    daily = np.zeros(60)
    daily[0] = 3001.0
    daily[1] = 1500.0
    for i in range(2, 7):
        daily[i] = 200.0
    res = _simulate_tradeify(spec, daily, 60, is_select_eval=False)
    assert res.passed_eval
    assert res.n_payouts == 0


def test_select_flex_40pct_eval_consistency_blocks_one_day_pass():
    spec = load_spec("tradeify_select_flex")
    daily = np.zeros(20)
    daily[0] = 3001.0
    res = _simulate_tradeify(spec, daily, 20, is_select_eval=True)
    daily[1] = 2000.0
    daily[2] = 2500.0
    res = _simulate_tradeify(spec, daily, 20, is_select_eval=True)
    assert not res.passed_eval, "Should still fail consistency at boundary"
    daily[3] = 1000.0
    res = _simulate_tradeify(spec, daily, 20, is_select_eval=True)
    assert res.passed_eval


def test_growth_eval_passes_in_one_day_no_consistency():
    spec = load_spec("tradeify_growth")
    daily = np.zeros(20)
    daily[0] = 3001.0
    res = _simulate_tradeify(spec, daily, 20, is_select_eval=False)
    assert res.passed_eval


# ---------------------------------------------------------------- Drawdown


def test_tradeify_intraday_dd_breach_kills_account():
    spec = load_spec("tradeify_growth")
    daily = np.array([-2001.0] + [0.0] * 30)
    res = _simulate_tradeify(spec, daily, 31, is_select_eval=False)
    assert not res.blew_account

    spec_flex = load_spec("tradeify_select_flex")
    res2 = _simulate_tradeify(spec_flex, daily, 31, is_select_eval=True)
    assert res2.blew_account
