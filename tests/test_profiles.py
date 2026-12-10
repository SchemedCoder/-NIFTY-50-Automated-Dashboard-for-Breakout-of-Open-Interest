"""Tests for simulation profiles and paper-trading P&L backtester."""

from src.profiles import SIMULATION_PROFILES, run_profile_simulation


def test_simulation_profiles_exist_and_run_bullish_session():
    assert "balanced_5rule" in SIMULATION_PROFILES
    report = run_profile_simulation(
        profile_id="balanced_5rule",
        symbol="NIFTY",
        scenario="bullish_crossover",
    )
    assert report.total_trades >= 1
    assert len(report.equity_curve) == 76
    assert report.trades[0].entry_time >= "11:30"


def test_oi_trap_scenario_protects_capital_with_zero_trades():
    report = run_profile_simulation(
        profile_id="balanced_5rule",
        symbol="NIFTY",
        scenario="oi_trap_whipsaw",
    )
    assert report.total_trades == 0
    assert report.net_pnl_inr == 0.0
    assert report.ending_capital_inr == report.starting_capital_inr
