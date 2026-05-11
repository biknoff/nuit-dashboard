"""Monte-Carlo seat lifecycle simulator (Pyodide port).

Ported verbatim from cocktail_audit_repo/dashboard/simulator.py with two
differences:
  1. Removed pandas dependency (returns list[dict] instead of DataFrame).
     Aggregation is done with plain Python / NumPy.
  2. Account specs are passed as plain dicts (loaded from JSON, not YAML).
The state machine and numerical behavior are identical to the source.
"""
from __future__ import annotations
from dataclasses import dataclass, field, asdict
from typing import Dict, Any, List, Optional
import numpy as np


# ----------------------------- Strategy ------------------------------------


@dataclass
class StrategyParams:
    mean: float = 200.0
    std: float = 600.0
    active_rate: float = 0.7
    sizing_scale: float = 1.0
    skew: float = 0.0

    def sample(self, rng: np.random.Generator, n_days: int) -> np.ndarray:
        active = rng.random(n_days) < self.active_rate
        if self.skew == 0.0:
            draws = rng.normal(self.mean, self.std, n_days)
        else:
            u = rng.random(n_days)
            mix = u < 0.5 + 0.5 * np.tanh(self.skew)
            draws = np.where(
                mix,
                rng.normal(self.mean + self.std * self.skew * 0.3, self.std, n_days),
                rng.normal(self.mean - self.std * self.skew * 0.3, self.std * 1.2, n_days),
            )
        draws = draws * self.sizing_scale
        draws = draws * active
        return draws


# ----------------------------- Path Result ---------------------------------


@dataclass
class PathResult:
    account_key: str
    passed_eval: bool = False
    reached_first_payout: bool = False
    blew_account: bool = False
    days_to_first_cash: Optional[int] = None
    total_gross_withdrawn: float = 0.0
    total_net_withdrawn: float = 0.0
    final_balance: float = 0.0
    days_lived: int = 0
    n_payouts: int = 0
    seat_cost: float = 0.0
    activation_fee: float = 0.0


# ----------------------------- Tradeify ------------------------------------


def _simulate_tradeify(spec: Dict[str, Any], daily_pnl: np.ndarray, horizon: int,
                       is_select_eval: bool) -> PathResult:
    key = spec["key"]
    res = PathResult(account_key=key, seat_cost=spec.get("seat_cost", 0))
    ev = spec["evaluation"]
    fn = spec["funded"]
    pay = spec["payout"]

    balance = ev["starting_balance"]
    peak_eod = balance
    dd_floor = peak_eod - ev["trailing_drawdown_amount"]
    pass_balance = ev["pass_balance"]
    eval_dll = ev.get("daily_loss_limit")
    eval_cons = ev.get("consistency_rule_pct")
    min_eval_days = ev.get("min_trading_days", 1)

    eval_daily_profits: List[float] = []
    day = 0
    in_funded = False

    while day < horizon and not in_funded:
        pnl = float(daily_pnl[day])
        if eval_dll is not None and pnl < -eval_dll:
            pnl = -eval_dll
        intraday_low = balance + min(0.0, pnl)
        if intraday_low <= dd_floor:
            res.blew_account = True
            res.days_lived = day + 1
            res.final_balance = max(intraday_low, 0)
            return res
        balance += pnl
        if pnl > 0:
            eval_daily_profits.append(pnl)
        day += 1

        if balance > peak_eod:
            peak_eod = balance
            dd_floor = peak_eod - ev["trailing_drawdown_amount"]

        if balance >= pass_balance and day >= min_eval_days:
            if eval_cons is not None and eval_daily_profits:
                total_profit = balance - ev["starting_balance"]
                biggest = max(eval_daily_profits)
                if total_profit > 0 and (biggest / total_profit) > eval_cons:
                    continue
            in_funded = True
            res.passed_eval = True

    if not in_funded:
        res.days_lived = day
        res.final_balance = balance
        return res

    # Funded phase
    fbalance = fn["starting_balance"]
    fpeak = fbalance
    fdd_amount = fn["trailing_drawdown_amount"]
    fdd_floor = fpeak - fdd_amount
    lock_trigger = fn["drawdown_lock_trigger_balance"]
    locked_floor = fn["locked_drawdown_floor"]
    locked = False
    fdll = fn.get("daily_loss_limit")

    funded_daily_profits: List[float] = []
    winning_days_in_cycle = 0
    cycle_profit_since_payout = 0.0
    n_approved_payouts = 0
    safety_buffer = 500.0

    policy = pay.get("frequency", "")
    win_day_threshold = pay.get("winning_day_threshold", 150)
    winning_days_required = pay.get("winning_days_required", 0)

    while day < horizon:
        pnl = float(daily_pnl[day])
        if fdll is not None and pnl < -fdll:
            pnl = -fdll
        intraday_low = fbalance + min(0.0, pnl)
        floor_now = locked_floor if locked else fdd_floor
        if intraday_low <= floor_now:
            res.blew_account = True
            res.days_lived = day + 1
            res.final_balance = max(intraday_low, 0)
            return res
        fbalance += pnl
        cycle_profit_since_payout += pnl
        if pnl > 0:
            funded_daily_profits.append(pnl)
        if pnl > win_day_threshold:
            winning_days_in_cycle += 1
        day += 1

        if fbalance > fpeak and not locked:
            fpeak = fbalance
            fdd_floor = fpeak - fdd_amount
            if fpeak >= lock_trigger:
                locked = True
                fdd_floor = locked_floor

        if policy == "daily_eligibility":
            buf_floor = pay["buffer_floor"]
            cap = pay["payout_cap"]
            min_payout = pay["minimum_payout"]
            min_cycle = pay["minimum_cycle_profit_for_min_payout"]
            if fbalance >= buf_floor and cycle_profit_since_payout >= min_cycle:
                gross = min(2 * cycle_profit_since_payout, cap, fbalance - buf_floor)
                if gross >= min_payout:
                    _apply_payout(res, gross, spec, day)
                    fbalance -= gross
                    n_approved_payouts += 1
                    cycle_profit_since_payout = 0.0
                    funded_daily_profits = []
                    winning_days_in_cycle = 0

        elif policy == "every_5_winning_days":
            if winning_days_in_cycle >= winning_days_required:
                cap = pay["payout_cap"]
                gross = min(0.50 * (fbalance - 50000), cap,
                            fbalance - locked_floor - safety_buffer)
                if gross >= 500:
                    _apply_payout(res, gross, spec, day)
                    fbalance -= gross
                    n_approved_payouts += 1
                    funded_daily_profits = []
                    winning_days_in_cycle = 0
                    cycle_profit_since_payout = 0.0
        else:
            min_bal = pay["minimum_balance_needed"]
            if (winning_days_in_cycle >= pay["minimum_profitable_days"]
                    and fbalance >= min_bal):
                total_profit = sum(funded_daily_profits) if funded_daily_profits else 0
                biggest = max(funded_daily_profits) if funded_daily_profits else 0
                if total_profit > 0 and (biggest / total_profit) <= pay["consistency_rule_pct"]:
                    tier_idx = min(n_approved_payouts + 1, 4)
                    tiers = pay["payout_tiers_gross"]
                    # Support both int and string keys (JSON vs YAML)
                    tier_cap = tiers.get(tier_idx, tiers.get(str(tier_idx)))
                    safe = fbalance - locked_floor - safety_buffer
                    gross = min(tier_cap, max(0, safe))
                    if gross >= pay["minimum_payout_request"]:
                        _apply_payout(res, gross, spec, day)
                        fbalance -= gross
                        n_approved_payouts += 1
                        funded_daily_profits = []
                        winning_days_in_cycle = 0
                        cycle_profit_since_payout = 0.0

    res.days_lived = day
    res.final_balance = fbalance
    res.n_payouts = n_approved_payouts
    return res


def _apply_payout(res: PathResult, gross: float, spec: Dict[str, Any], day: int) -> None:
    if not res.reached_first_payout:
        res.reached_first_payout = True
        res.days_to_first_cash = day
    net = gross * spec["profit_split_trader"]
    res.total_gross_withdrawn += gross
    res.total_net_withdrawn += net


# ----------------------------- Purdia --------------------------------------


def _simulate_purdia(spec: Dict[str, Any], daily_pnl: np.ndarray, horizon: int,
                     path_key: str) -> PathResult:
    res = PathResult(account_key=spec["key"] + "_path_" + path_key,
                     seat_cost=spec["seat_cost"])
    path = spec["paths"][path_key]
    res.activation_fee = path.get("activation_fee", 0)

    sfa = spec["sfa"]
    temp = spec["temp_sfa"]

    sfa_balance = 0.0
    sfa_peak = 0.0
    sfa_dd_floor = -sfa["drawdown_amount"]
    sfa_green = 0
    day = 0
    sfa_done = False

    while day < horizon and not sfa_done:
        pnl = float(daily_pnl[day])
        intraday_low = sfa_balance + min(0.0, pnl)
        if intraday_low <= sfa_dd_floor:
            res.blew_account = True
            res.days_lived = day + 1
            return res
        sfa_balance += pnl
        if pnl > 0:
            sfa_green += 1
        day += 1
        if sfa_balance > sfa_peak:
            sfa_peak = sfa_balance
            sfa_dd_floor = sfa_peak - sfa["drawdown_amount"]
        if (sfa_balance >= sfa["profit_target"]
                and day >= sfa["min_trading_days"]
                and sfa_green >= sfa["min_profitable_days"]):
            sfa_done = True
            res.passed_eval = True

    if not sfa_done:
        res.days_lived = day
        return res

    temp_balance = temp["starting_balance"]
    temp_floor = 0.0
    transfer_eligible = temp_balance
    temp_eligible_cap = temp["profit_cap_for_lfa_transfer"]

    if path_key == "A":
        gross = path["temp_sfa_gross_payout"]
        if temp_balance - gross >= path["temp_sfa_residual"]:
            _apply_payout(res, gross, spec, day)
            temp_balance -= gross
        res.days_lived = day
        res.final_balance = temp_balance
        res.n_payouts = 1
        return res

    while day < horizon and temp_balance < temp_eligible_cap:
        pnl = float(daily_pnl[day])
        intraday_low = temp_balance + min(0.0, pnl)
        if intraday_low <= temp_floor:
            res.blew_account = True
            res.days_lived = day + 1
            return res
        temp_balance += pnl
        transfer_eligible = min(temp_balance, temp_eligible_cap)
        day += 1
        if temp_balance >= temp_eligible_cap:
            break

    if path_key == "C":
        gross = path["temp_sfa_gross_payout"]
        if temp_balance - gross >= path["temp_sfa_residual"]:
            _apply_payout(res, gross, spec, day)
            temp_balance -= gross
            res.n_payouts += 1
        transfer_eligible = min(temp_balance, temp_eligible_cap)

    lfa_min_transition = temp["min_balance_to_transition_to_lfa"]
    if transfer_eligible < lfa_min_transition:
        res.days_lived = day
        res.final_balance = temp_balance
        return res

    lfa = spec["lfa"]
    lfa_balance = transfer_eligible
    lfa_floor = lfa["minimum_balance_threshold"]
    safety_buffer = 500.0

    while day < horizon:
        pnl = float(daily_pnl[day])
        intraday_low = lfa_balance + min(0.0, pnl)
        if intraday_low <= lfa_floor:
            res.blew_account = True
            res.days_lived = day + 1
            res.final_balance = max(intraday_low, 0)
            return res
        lfa_balance += pnl
        day += 1
        safe = lfa_balance - lfa_floor - safety_buffer
        if safe >= 500:
            gross = min(safe, 2000)
            _apply_payout(res, gross, spec, day)
            lfa_balance -= gross
            res.n_payouts += 1

    res.days_lived = day
    res.final_balance = lfa_balance
    return res


# ----------------------------- Driver --------------------------------------


def simulate_account(spec: Dict[str, Any], strategy: StrategyParams,
                     n_paths: int = 5000, horizon: int = 252, seed: int = 42,
                     purdia_path: str = "A") -> List[Dict[str, Any]]:
    """Returns list[dict] (one row per path). Pandas-free for Pyodide."""
    rng = np.random.default_rng(seed)
    rows: List[Dict[str, Any]] = []
    is_purdia = spec.get("key") == "purdia_100k"
    for _ in range(n_paths):
        draws = strategy.sample(rng, horizon)
        if is_purdia:
            r = _simulate_purdia(spec, draws, horizon, purdia_path)
        else:
            r = _simulate_tradeify(spec, draws, horizon, is_select_eval=False)
        rows.append(asdict(r))
    return rows


def aggregate(rows: List[Dict[str, Any]], seat_cost: float,
              activation_fee: float = 0.0) -> Dict[str, float]:
    n = len(rows)
    if n == 0:
        return {}
    p_pass = sum(1 for r in rows if r["passed_eval"]) / n
    p_first_cash = sum(1 for r in rows if r["reached_first_payout"]) / n
    p_blew = sum(1 for r in rows if r["blew_account"]) / n
    fc = [r["days_to_first_cash"] for r in rows if r["reached_first_payout"]
          and r["days_to_first_cash"] is not None]
    e_days_first_cash = float(np.mean(fc)) if fc else float("nan")
    e_net_withdrawn = float(np.mean([r["total_net_withdrawn"] for r in rows]))
    total_cost = seat_cost + activation_fee
    ev_per_seat = e_net_withdrawn - total_cost
    roi = (ev_per_seat / total_cost) if total_cost > 0 else float("nan")
    avg_days_lived = float(np.mean([r["days_lived"] for r in rows]))
    cycles_per_year = (252.0 / avg_days_lived) if avg_days_lived > 0 else float("nan")
    return {
        "n_paths": n,
        "p_pass_eval_pct": 100 * p_pass,
        "p_first_payout_pct": 100 * p_first_cash,
        "p_blow_account_pct": 100 * p_blew,
        "E_days_to_first_cash": e_days_first_cash,
        "E_net_withdrawn_per_seat": e_net_withdrawn,
        "seat_cost": seat_cost,
        "activation_fee": activation_fee,
        "EV_per_seat": ev_per_seat,
        "ROI_pct": 100 * roi,
        "avg_days_lived": avg_days_lived,
        "cycles_per_year": cycles_per_year,
    }
