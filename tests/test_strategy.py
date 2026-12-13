"""Unit tests for the 5-Rule Sanjay Kathuria intraday options strategy engine."""

from datetime import datetime
import pytz

from src.config import StrategyConfig, load_strategy_config
from src.models import OptionStrikeData
from src.strategy import (
    classify_buildup_regime,
    compute_atm_strike,
    compute_max_pain,
    evaluate_snapshot,
)

IST = pytz.timezone("Asia/Kolkata")


def _sample_strikes(bullish: bool = True) -> list[OptionStrikeData]:
    strikes = []
    for k in (24150, 24200, 24250, 24300, 24350):
        if bullish:
            ce_oi, ce_chg = 1_200_000, -50_000
            pe_oi, pe_chg = 2_000_000, 450_000
        else:
            ce_oi, ce_chg = 2_100_000, 480_000
            pe_oi, pe_chg = 1_100_000, -40_000
        strikes.append(
            OptionStrikeData(
                strike=float(k),
                ce_oi=ce_oi,
                ce_chg_oi=ce_chg,
                ce_ltp=140.0,
                ce_iv=13.5,
                pe_oi=pe_oi,
                pe_chg_oi=pe_chg,
                pe_ltp=132.0,
                pe_iv=14.0,
            )
        )
    return strikes


def test_pre_1130_blocks_entry_even_when_bullish():
    ts = IST.localize(datetime(2026, 12, 10, 10, 45))
    snap = evaluate_snapshot(
        symbol="NIFTY",
        timestamp_dt=ts,
        source="test",
        expiry_date="10-Dec-2026",
        spot_price=24255.0,
        prev_close=24200.0,
        vwap=24250.0,
        vwap_source="test",
        strikes=_sample_strikes(bullish=True),
        cfg=StrategyConfig(enforce_time_filter=True),
    )
    assert snap.market_phase == "MORNING_VOLATILITY_WAIT"
    assert snap.signal_action == "WATCH CE"
    assert snap.rules[0].passed is False


def test_post_1130_bullish_near_vwap_triggers_buy_ce_with_target_and_sl():
    ts = IST.localize(datetime(2026, 12, 10, 11, 45))
    cfg = StrategyConfig(target_points=35.0, stop_loss_points=25.0, lot_size=75)
    snap = evaluate_snapshot(
        symbol="NIFTY",
        timestamp_dt=ts,
        source="test",
        expiry_date="10-Dec-2026",
        spot_price=24258.0,
        prev_close=24200.0,
        vwap=24250.0,
        vwap_source="test",
        strikes=_sample_strikes(bullish=True),
        cfg=cfg,
    )
    assert snap.signal_action == "BUY CE"
    assert snap.signal_strength == 5
    assert snap.oi_diff_breakout_status == "BULLISH_DIFF_BREAK"
    assert snap.trade_setup is not None
    assert snap.trade_setup.option_type == "CE"
    assert snap.trade_setup.entry_price == 140.0
    assert snap.trade_setup.target_price == 175.0
    assert snap.trade_setup.stop_loss_price == 115.0
    assert snap.trade_setup.risk_reward_ratio == 1.4
    assert snap.trade_setup.max_risk_inr == 1875.0
    assert snap.trade_setup.expected_reward_inr == 2625.0


def test_post_1130_bearish_near_vwap_triggers_buy_pe():
    ts = IST.localize(datetime(2026, 12, 10, 12, 15))
    snap = evaluate_snapshot(
        symbol="NIFTY",
        timestamp_dt=ts,
        source="test",
        expiry_date="10-Dec-2026",
        spot_price=24242.0,
        prev_close=24300.0,
        vwap=24250.0,
        vwap_source="test",
        strikes=_sample_strikes(bullish=False),
        cfg=StrategyConfig(target_points=40.0, stop_loss_points=30.0),
    )
    assert snap.signal_action == "BUY PE"
    assert snap.trade_setup is not None
    assert snap.trade_setup.option_type == "PE"
    assert snap.trade_setup.target_price == 172.0
    assert snap.trade_setup.stop_loss_price == 102.0


def test_extended_from_vwap_downgrades_to_watch():
    ts = IST.localize(datetime(2026, 12, 10, 12, 30))
    snap = evaluate_snapshot(
        symbol="NIFTY",
        timestamp_dt=ts,
        source="test",
        expiry_date="10-Dec-2026",
        spot_price=24450.0,  # ~0.82% above VWAP (> 0.25% band)
        prev_close=24200.0,
        vwap=24250.0,
        vwap_source="test",
        strikes=_sample_strikes(bullish=True),
        cfg=StrategyConfig(vwap_band_pct=0.25),
    )
    assert snap.signal_action == "WATCH CE"
    assert snap.rules[2].passed is False


def test_oi_trap_detected_when_spot_above_vwap_but_calls_added_heavily():
    ts = IST.localize(datetime(2026, 12, 10, 13, 0))
    # Spot above VWAP, yet Call writers added far more than Put writers
    strikes = [
        OptionStrikeData(strike=24250.0, ce_oi=2_000_000, ce_chg_oi=600_000, pe_oi=1_800_000, pe_chg_oi=100_000, ce_ltp=120, pe_ltp=120)
    ]
    snap = evaluate_snapshot(
        symbol="NIFTY",
        timestamp_dt=ts,
        source="test",
        expiry_date="10-Dec-2026",
        spot_price=24260.0,
        prev_close=24230.0,
        vwap=24245.0,
        vwap_source="test",
        strikes=strikes,
    )
    assert snap.oi_trap_warning is not None
    assert "Bull Trap Risk" in snap.oi_trap_warning
    assert snap.signal_action == "WAIT"


def test_atm_and_max_pain_and_buildup_helpers():
    assert compute_atm_strike(24273.0, 50) == 24250.0
    assert compute_atm_strike(52160.0, 100) == 52200.0
    assert classify_buildup_regime(45.0, 100_000, 300_000) == "Long Buildup"
    assert classify_buildup_regime(-45.0, 300_000, 100_000) == "Short Buildup"
    assert classify_buildup_regime(35.0, -200_000, -50_000) == "Short Covering"
    assert classify_buildup_regime(-35.0, -50_000, -200_000) == "Long Unwinding"

    strikes = [
        OptionStrikeData(strike=24200.0, ce_oi=500_000, pe_oi=2_500_000),
        OptionStrikeData(strike=24250.0, ce_oi=2_000_000, pe_oi=2_000_000),
        OptionStrikeData(strike=24300.0, ce_oi=2_500_000, pe_oi=500_000),
    ]
    assert compute_max_pain(strikes) == 24250.0


def test_load_strategy_config_presets_and_smc_two_sided_oi_breakout():
    cfg = load_strategy_config("smc_nitin_murarka_oi_breakout")
    assert cfg.require_oi_diff_breakout is True
    assert cfg.oi_diff_breakout_threshold == 500_000
    assert cfg.smc_imbalance_ratio == 1.5
    assert cfg.require_near_vwap_band is False

    # 1. Inside range (+200k < 500k): SMC breakout strategy stays WAIT
    ts = IST.localize(datetime(2026, 12, 10, 10, 15))
    small_diff_strikes = [
        OptionStrikeData(
            strike=24250.0,
            ce_oi=1_000_000,
            ce_chg_oi=100_000,
            pe_oi=1_500_000,
            pe_chg_oi=300_000,
            ce_ltp=140.0,
            pe_ltp=130.0,
        )
    ]
    snap = evaluate_snapshot(
        symbol="NIFTY",
        timestamp_dt=ts,
        source="test",
        expiry_date="10-Dec-2026",
        spot_price=24255.0,
        prev_close=24200.0,
        vwap=24250.0,
        vwap_source="test",
        strikes=small_diff_strikes,
        cfg=cfg,
    )
    assert snap.oi_diff_breakout_status == "INSIDE_RANGE"
    assert snap.smc_breakout_type == "RANGE_BOUND"
    assert snap.autotrender_signal == "NO TRADE"
    assert snap.signal_action == "WAIT"

    # 2. Upside CE Short-Covering Breakout (PE adding, CE unwinding -> Diff +650k): BUY CE even above tight VWAP band
    upside_strikes = [
        OptionStrikeData(
            strike=24250.0,
            ce_oi=1_000_000,
            ce_chg_oi=-150_000,
            pe_oi=1_600_000,
            pe_chg_oi=500_000,
            ce_ltp=150.0,
            pe_ltp=120.0,
        )
    ]
    snap_up = evaluate_snapshot(
        symbol="NIFTY",
        timestamp_dt=ts,
        source="test",
        expiry_date="10-Dec-2026",
        spot_price=24360.0,  # directional above VWAP
        prev_close=24200.0,
        vwap=24250.0,
        vwap_source="test",
        strikes=upside_strikes,
        cfg=cfg,
    )
    assert snap_up.oi_diff_breakout_status == "BULLISH_DIFF_BREAK"
    assert snap_up.smc_breakout_type == "CE_SHORT_COVERING_BREAKOUT"
    assert snap_up.autotrender_signal == "STRONG BUY"
    assert snap_up.signal_action == "BUY CE"

    # 3. Downside PE Unwinding Breakdown (CE adding, PE unwinding -> Diff -650k): BUY PE
    downside_strikes = [
        OptionStrikeData(
            strike=24250.0,
            ce_oi=1_600_000,
            ce_chg_oi=500_000,
            pe_oi=1_000_000,
            pe_chg_oi=-150_000,
            ce_ltp=115.0,
            pe_ltp=155.0,
        )
    ]
    snap_down = evaluate_snapshot(
        symbol="NIFTY",
        timestamp_dt=ts,
        source="test",
        expiry_date="10-Dec-2026",
        spot_price=24180.0,
        prev_close=24260.0,
        vwap=24250.0,
        vwap_source="test",
        strikes=downside_strikes,
        cfg=cfg,
    )
    assert snap_down.oi_diff_breakout_status == "BEARISH_DIFF_BREAK"
    assert snap_down.smc_breakout_type == "PE_UNWINDING_BREAKDOWN"
    assert snap_down.autotrender_signal == "STRONG SELL"
    assert snap_down.signal_action == "BUY PE"
