"""Sanjay Kathuria 5-Rule Intraday Options Strategy Engine & OI Analytics."""

from datetime import datetime
from typing import Dict, List, Optional, Tuple
import pytz

from src.config import SYMBOLS, StrategyConfig
from src.models import MarketSnapshot, OptionStrikeData, RuleCheck, TradeSetup

IST = pytz.timezone("Asia/Kolkata")


def now_ist() -> datetime:
    """Return current timezone-aware IST datetime."""
    return datetime.now(IST)


def compute_atm_strike(spot_price: float, strike_step: int) -> float:
    """Round spot price to the nearest option strike step."""
    if strike_step <= 0:
        return round(spot_price)
    return float(round(spot_price / strike_step) * strike_step)


def compute_max_pain(strikes: List[OptionStrikeData]) -> float:
    """Calculate option Max Pain strike (minimum total payout for option writers)."""
    if not strikes:
        return 0.0
    min_payout = None
    max_pain_strike = strikes[0].strike
    for candidate in strikes:
        expiry_spot = candidate.strike
        total_payout = 0.0
        for s in strikes:
            if expiry_spot > s.strike:
                total_payout += (expiry_spot - s.strike) * max(s.ce_oi, 0)
            elif expiry_spot < s.strike:
                total_payout += (s.strike - expiry_spot) * max(s.pe_oi, 0)
        if min_payout is None or total_payout < min_payout:
            min_payout = total_payout
            max_pain_strike = expiry_spot
    return float(max_pain_strike)


def classify_market_phase(hhmm: str, cfg: StrategyConfig) -> Tuple[str, bool]:
    """Return (market_phase_label, is_post_1130_trading_window)."""
    if hhmm < cfg.market_open_hhmm:
        return "PRE_MARKET", False
    if hhmm < cfg.entry_start_hhmm:
        return "MORNING_VOLATILITY_WAIT", False
    if hhmm <= cfg.entry_cutoff_hhmm:
        return "ACTIVE_TRADING_WINDOW", True
    if hhmm <= cfg.market_close_hhmm:
        return "SQUARE_OFF_ZONE", False
    return "MARKET_CLOSED", False


def safe_ratio(numerator: float, denominator: float, fallback: float = 1.0) -> float:
    """Safely divide two OI aggregates, guarding against zero or negative denominators."""
    if denominator <= 0:
        if numerator > 0:
            return 2.5
        return fallback
    if numerator <= 0:
        return 0.25
    return numerator / denominator


def classify_buildup_regime(
    spot_change: float,
    total_ce_chg_oi: int,
    total_pe_chg_oi: int,
) -> str:
    """Classify intraday institutional buildup from Spot move and Net OI change."""
    net_oi_added = total_ce_chg_oi + total_pe_chg_oi
    if abs(spot_change) < 1e-6 and net_oi_added == 0:
        return "Neutral"
    if spot_change >= 0 and net_oi_added >= 0:
        return "Long Buildup" if total_pe_chg_oi >= total_ce_chg_oi else "Call Writing Cap"
    if spot_change < 0 and net_oi_added >= 0:
        return "Short Buildup" if total_ce_chg_oi >= total_pe_chg_oi else "Put Support Absorption"
    if spot_change >= 0 and net_oi_added < 0:
        return "Short Covering"
    return "Long Unwinding"


def detect_oi_trap(
    spot_price: float,
    vwap: float,
    atm_ce_chg_oi: int,
    atm_pe_chg_oi: int,
) -> Optional[str]:
    """Detect divergence between Spot vs VWAP and ATM Change in OI (OI Trap)."""
    if vwap <= 0:
        return None
    if spot_price > vwap and atm_ce_chg_oi > 0 and atm_ce_chg_oi > max(atm_pe_chg_oi * 1.35, 1):
        return "Bull Trap Risk: Spot above VWAP, but Call writers aggressively adding ATM CE OI"
    if spot_price < vwap and atm_pe_chg_oi > 0 and atm_pe_chg_oi > max(atm_ce_chg_oi * 1.35, 1):
        return "Bear Trap Risk: Spot below VWAP, but Put writers aggressively adding ATM PE OI"
    return None


def classify_smc_breakout(
    atm_ce_chg_oi: int,
    atm_pe_chg_oi: int,
    atm_net_chg_oi: int,
    pcr_chg_oi: float,
    diff_thresh: int,
    smc_ratio: float,
) -> str:
    """Classify SMC Nitin Murarka two-sided PE-CE Change in OI breakout regime."""
    if atm_net_chg_oi >= diff_thresh:
        if atm_pe_chg_oi > 0 and atm_ce_chg_oi < 0:
            return "CE_SHORT_COVERING_BREAKOUT"
        if pcr_chg_oi >= smc_ratio:
            return "PE_WRITING_BREAKOUT"
    if atm_net_chg_oi <= -diff_thresh:
        if atm_ce_chg_oi > 0 and atm_pe_chg_oi < 0:
            return "PE_UNWINDING_BREAKDOWN"
        inv_ratio = 1.0 / max(smc_ratio, 1.0)
        if pcr_chg_oi <= inv_ratio:
            return "CE_WRITING_BREAKDOWN"
    return "RANGE_BOUND"


def compute_autotrender_signal(
    signal_action: str,
    pcr_chg_oi: float,
    smc_breakout_type: str,
    oi_trap_warning: Optional[str],
    time_rule_passed: bool,
) -> str:
    """Map breakout state and PE/CE ΔOI ratio to AutoTrender BUY/SELL strength."""
    if oi_trap_warning is not None or not time_rule_passed:
        return "NO TRADE"
    if signal_action == "BUY CE":
        if pcr_chg_oi >= 3.0 or smc_breakout_type == "CE_SHORT_COVERING_BREAKOUT":
            return "STRONG BUY"
        return "BUY"
    if signal_action == "BUY PE":
        if pcr_chg_oi <= 0.34 or smc_breakout_type == "PE_UNWINDING_BREAKDOWN":
            return "STRONG SELL"
        return "SELL"
    return "NO TRADE"


def _filter_atm_window(
    strikes: List[OptionStrikeData],
    atm_strike: float,
    strike_step: int,
    window_steps: int,
) -> List[OptionStrikeData]:
    max_dist = strike_step * window_steps
    subset = [s for s in strikes if abs(s.strike - atm_strike) <= max_dist]
    return subset if subset else strikes


def evaluate_snapshot(
    symbol: str,
    timestamp_dt: datetime,
    source: str,
    expiry_date: str,
    spot_price: float,
    prev_close: float,
    vwap: float,
    vwap_source: str,
    strikes: List[OptionStrikeData],
    cfg: Optional[StrategyConfig] = None,
    india_vix: Optional[float] = None,
    vwap_series: Optional[List[Dict]] = None,
) -> MarketSnapshot:
    """Evaluate raw market/option-chain data against the 5 Proven Rules."""
    cfg = cfg or StrategyConfig()
    sym_meta = SYMBOLS.get(symbol, SYMBOLS["NIFTY"])
    strike_step = sym_meta.strike_step

    ts_ist = timestamp_dt.astimezone(IST) if timestamp_dt.tzinfo else IST.localize(timestamp_dt)
    time_hhmm = ts_ist.strftime("%H:%M")
    date_ist = ts_ist.strftime("%Y-%m-%d")

    sorted_strikes = sorted(strikes, key=lambda s: s.strike)
    atm_strike = compute_atm_strike(spot_price, strike_step)
    atm_row = min(sorted_strikes, key=lambda s: abs(s.strike - atm_strike), default=OptionStrikeData(strike=atm_strike))

    atm_window = _filter_atm_window(sorted_strikes, atm_strike, strike_step, cfg.atm_strike_window)

    total_ce_oi = sum(s.ce_oi for s in sorted_strikes)
    total_pe_oi = sum(s.pe_oi for s in sorted_strikes)
    total_ce_chg_oi = sum(s.ce_chg_oi for s in sorted_strikes)
    total_pe_chg_oi = sum(s.pe_chg_oi for s in sorted_strikes)

    atm_ce_chg_oi = sum(s.ce_chg_oi for s in atm_window)
    atm_pe_chg_oi = sum(s.pe_chg_oi for s in atm_window)

    net_chg_oi = total_pe_chg_oi - total_ce_chg_oi
    atm_net_chg_oi = atm_pe_chg_oi - atm_ce_chg_oi

    diff_thresh = max(1, int(cfg.oi_diff_breakout_threshold))
    if atm_net_chg_oi >= diff_thresh:
        oi_diff_breakout_status = "BULLISH_DIFF_BREAK"
    elif atm_net_chg_oi <= -diff_thresh:
        oi_diff_breakout_status = "BEARISH_DIFF_BREAK"
    else:
        oi_diff_breakout_status = "INSIDE_RANGE"

    pcr_oi = safe_ratio(total_pe_oi, total_ce_oi, fallback=1.0)
    pcr_chg_oi = safe_ratio(atm_pe_chg_oi, atm_ce_chg_oi, fallback=1.0)
    smc_breakout_type = classify_smc_breakout(
        atm_ce_chg_oi=atm_ce_chg_oi,
        atm_pe_chg_oi=atm_pe_chg_oi,
        atm_net_chg_oi=atm_net_chg_oi,
        pcr_chg_oi=pcr_chg_oi,
        diff_thresh=diff_thresh,
        smc_ratio=cfg.smc_imbalance_ratio,
    )

    max_ce_oi_strike = max(sorted_strikes, key=lambda s: s.ce_oi, default=atm_row).strike
    max_pe_oi_strike = max(sorted_strikes, key=lambda s: s.pe_oi, default=atm_row).strike
    max_ce_chg_oi_strike = max(sorted_strikes, key=lambda s: s.ce_chg_oi, default=atm_row).strike
    max_pe_chg_oi_strike = max(sorted_strikes, key=lambda s: s.pe_chg_oi, default=atm_row).strike
    max_pain_strike = compute_max_pain(sorted_strikes)

    spot_change = spot_price - prev_close if prev_close > 0 else 0.0
    spot_change_pct = (spot_change / prev_close * 100.0) if prev_close > 0 else 0.0

    effective_vwap = vwap if vwap > 0 else spot_price
    vwap_diff_pts = spot_price - effective_vwap
    vwap_diff_pct = (vwap_diff_pts / effective_vwap * 100.0) if effective_vwap > 0 else 0.0

    market_phase, in_time_window = classify_market_phase(time_hhmm, cfg)
    time_rule_passed = in_time_window or (not cfg.enforce_time_filter)

    # Rule 2: PCR & Change in OI sentiment alignment
    bullish_pcr = pcr_oi >= cfg.bullish_pcr_threshold or pcr_chg_oi >= cfg.bullish_chg_pcr_threshold
    bearish_pcr = pcr_oi <= cfg.bearish_pcr_threshold or pcr_chg_oi <= cfg.bearish_chg_pcr_threshold
    bullish_oi_flow = atm_net_chg_oi > 0 and pcr_chg_oi >= 1.05
    bearish_oi_flow = atm_net_chg_oi < 0 and pcr_chg_oi <= 0.95

    if cfg.require_oi_diff_breakout:
        bullish_oi_flow = (
            oi_diff_breakout_status == "BULLISH_DIFF_BREAK"
            and smc_breakout_type in ("CE_SHORT_COVERING_BREAKOUT", "PE_WRITING_BREAKOUT")
        )
        bearish_oi_flow = (
            oi_diff_breakout_status == "BEARISH_DIFF_BREAK"
            and smc_breakout_type in ("PE_UNWINDING_BREAKDOWN", "CE_WRITING_BREAKDOWN")
        )

    if bullish_pcr and bullish_oi_flow:
        sentiment_bias = "BULLISH"
        sentiment_passed = True
        sentiment_detail = (
            f"{smc_breakout_type} | PCR {pcr_oi:.2f} | ΔOI PCR {pcr_chg_oi:.2f} | "
            f"PE-CE Diff +{atm_net_chg_oi:,}"
        )
    elif bearish_pcr and bearish_oi_flow:
        sentiment_bias = "BEARISH"
        sentiment_passed = True
        sentiment_detail = (
            f"{smc_breakout_type} | PCR {pcr_oi:.2f} | ΔOI PCR {pcr_chg_oi:.2f} | "
            f"PE-CE Diff {atm_net_chg_oi:,}"
        )
    else:
        sentiment_bias = "NEUTRAL"
        sentiment_passed = False
        sentiment_detail = (
            f"{smc_breakout_type} (PCR {pcr_oi:.2f}, ΔOI PCR {pcr_chg_oi:.2f}, "
            f"Diff {atm_net_chg_oi:+,})"
        )

    # Rule 3: VWAP confirmation (strict pullback band vs SMC directional side of VWAP)
    near_vwap = abs(vwap_diff_pct) <= cfg.vwap_band_pct
    vwap_gate = near_vwap if cfg.require_near_vwap_band else True
    if sentiment_bias == "BULLISH":
        vwap_aligned = vwap_gate and vwap_diff_pct >= -0.05
    elif sentiment_bias == "BEARISH":
        vwap_aligned = vwap_gate and vwap_diff_pct <= 0.05
    else:
        vwap_aligned = near_vwap

    vwap_detail = (
        f"Spot {spot_price:,.2f} vs VWAP {effective_vwap:,.2f} "
        f"({vwap_diff_pts:+.1f} pts / {vwap_diff_pct:+.2f}%, band ±{cfg.vwap_band_pct:.2f}%)"
    )

    oi_trap_warning = detect_oi_trap(
        spot_price, effective_vwap, atm_ce_chg_oi, atm_pe_chg_oi
    )
    buildup_regime = classify_buildup_regime(spot_change, atm_ce_chg_oi, atm_pe_chg_oi)

    # Rule 4 & 5: Target (30-40 pts) & Strict Stop Loss (25-30 pts)
    target_pts = max(10.0, float(cfg.target_points))
    sl_pts = max(5.0, float(cfg.stop_loss_points))
    rr_ratio = round(target_pts / sl_pts, 2)
    lot_size = cfg.lot_size or sym_meta.default_lot_size

    rules = [
        RuleCheck(
            rule_number=1,
            name="Post-11:30 AM Trend Window",
            passed=time_rule_passed,
            status_label="ACTIVE" if time_rule_passed else market_phase,
            detail=f"IST {time_hhmm} (Rule window {cfg.entry_start_hhmm}–{cfg.entry_cutoff_hhmm})"
            + (" [Override ON]" if (not in_time_window and not cfg.enforce_time_filter) else ""),
        ),
        RuleCheck(
            rule_number=2,
            name="PCR & Change in OI Bias",
            passed=sentiment_passed and (oi_trap_warning is None),
            status_label=sentiment_bias if oi_trap_warning is None else "OI TRAP",
            detail=oi_trap_warning if oi_trap_warning else sentiment_detail,
        ),
        RuleCheck(
            rule_number=3,
            name="Near-VWAP Entry Zone",
            passed=vwap_aligned,
            status_label="IN ZONE" if vwap_aligned else ("EXTENDED" if not near_vwap else "MISALIGNED"),
            detail=vwap_detail,
        ),
        RuleCheck(
            rule_number=4,
            name="Defined Profit Target (30–40 pts)",
            passed=True,
            status_label=f"+{target_pts:.0f} PTS",
            detail=f"Target +{target_pts:.0f} pts/lot (₹{target_pts * lot_size:,.0f} per lot)",
        ),
        RuleCheck(
            rule_number=5,
            name="Strict Stop Loss (25–30 pts)",
            passed=True,
            status_label=f"-{sl_pts:.0f} PTS",
            detail=f"Hard SL -{sl_pts:.0f} pts/lot (₹{sl_pts * lot_size:,.0f} max risk, R:R 1:{rr_ratio})",
        ),
    ]

    core_passed = sum(1 for r in rules[:3] if r.passed)
    signal_strength = sum(1 for r in rules if r.passed) if core_passed > 0 else 2

    trade_setup: Optional[TradeSetup] = None
    if time_rule_passed and sentiment_passed and vwap_aligned and oi_trap_warning is None:
        if sentiment_bias == "BULLISH":
            signal_action = "BUY CE"
            opt_type = "CE"
            entry_px = max(atm_row.ce_ltp, 1.0)
            signal_summary = (
                f"FLASH ENTRY: BUY {symbol} {int(atm_row.strike)} CE near VWAP — "
                f"PE ΔOI leading, PCR {pcr_oi:.2f}, Target +{target_pts:.0f}, SL -{sl_pts:.0f}"
            )
        else:
            signal_action = "BUY PE"
            opt_type = "PE"
            entry_px = max(atm_row.pe_ltp, 1.0)
            signal_summary = (
                f"FLASH ENTRY: BUY {symbol} {int(atm_row.strike)} PE near VWAP — "
                f"CE ΔOI leading, PCR {pcr_oi:.2f}, Target +{target_pts:.0f}, SL -{sl_pts:.0f}"
            )
    elif sentiment_passed and oi_trap_warning is None:
        opt_type = "CE" if sentiment_bias == "BULLISH" else "PE"
        signal_action = f"WATCH {opt_type}"
        entry_px = max(atm_row.ce_ltp if opt_type == "CE" else atm_row.pe_ltp, 1.0)
        missing = []
        if not time_rule_passed:
            missing.append(f"wait for {cfg.entry_start_hhmm} IST")
        if not vwap_aligned:
            missing.append("wait for pullback near VWAP")
        signal_summary = f"{signal_action}: Bias is {sentiment_bias}; {', '.join(missing)}."
    else:
        signal_action = "WAIT"
        opt_type = "NONE"
        entry_px = 0.0
        if oi_trap_warning:
            signal_summary = f"NO TRADE: {oi_trap_warning}"
        elif not time_rule_passed:
            signal_summary = f"WAIT ({market_phase}): Avoiding pre-{cfg.entry_start_hhmm} AM volatility."
        else:
            signal_summary = "WAIT: Option chain sentiment neutral / lacks ΔOI confirmation."

    autotrender_signal = compute_autotrender_signal(
        signal_action=signal_action,
        pcr_chg_oi=pcr_chg_oi,
        smc_breakout_type=smc_breakout_type,
        oi_trap_warning=oi_trap_warning,
        time_rule_passed=time_rule_passed,
    )

    if opt_type in ("CE", "PE"):
        trade_setup = TradeSetup(
            action=signal_action,
            option_symbol=f"{symbol} {int(atm_row.strike)} {opt_type}",
            strike=atm_row.strike,
            option_type=opt_type,
            entry_price=round(entry_px, 2),
            target_price=round(entry_px + target_pts, 2),
            stop_loss_price=round(max(0.05, entry_px - sl_pts), 2),
            target_points=target_pts,
            stop_loss_points=sl_pts,
            risk_reward_ratio=rr_ratio,
            lot_size=lot_size,
            max_risk_inr=round(sl_pts * lot_size, 2),
            expected_reward_inr=round(target_pts * lot_size, 2),
        )

    return MarketSnapshot(
        symbol=symbol,
        timestamp_ist=ts_ist.isoformat(),
        date_ist=date_ist,
        time_ist=time_hhmm,
        source=source,
        expiry_date=expiry_date,
        spot_price=round(spot_price, 2),
        prev_close=round(prev_close, 2),
        spot_change=round(spot_change, 2),
        spot_change_pct=round(spot_change_pct, 2),
        vwap=round(effective_vwap, 2),
        vwap_source=vwap_source,
        vwap_diff_pts=round(vwap_diff_pts, 2),
        vwap_diff_pct=round(vwap_diff_pct, 3),
        india_vix=round(india_vix, 2) if india_vix is not None else None,
        atm_strike=atm_row.strike,
        atm_ce_ltp=round(atm_row.ce_ltp, 2),
        atm_pe_ltp=round(atm_row.pe_ltp, 2),
        atm_ce_iv=round(atm_row.ce_iv, 2),
        atm_pe_iv=round(atm_row.pe_iv, 2),
        total_ce_oi=total_ce_oi,
        total_pe_oi=total_pe_oi,
        total_ce_chg_oi=total_ce_chg_oi,
        total_pe_chg_oi=total_pe_chg_oi,
        atm_ce_chg_oi=atm_ce_chg_oi,
        atm_pe_chg_oi=atm_pe_chg_oi,
        net_chg_oi=net_chg_oi,
        atm_net_chg_oi=atm_net_chg_oi,
        oi_diff_breakout_threshold=diff_thresh,
        oi_diff_breakout_status=oi_diff_breakout_status,
        smc_breakout_type=smc_breakout_type,
        autotrender_signal=autotrender_signal,
        pcr_oi=round(pcr_oi, 3),
        pcr_chg_oi=round(pcr_chg_oi, 3),
        max_ce_oi_strike=max_ce_oi_strike,
        max_pe_oi_strike=max_pe_oi_strike,
        max_ce_chg_oi_strike=max_ce_chg_oi_strike,
        max_pe_chg_oi_strike=max_pe_chg_oi_strike,
        max_pain_strike=max_pain_strike,
        buildup_regime=buildup_regime,
        oi_trap_warning=oi_trap_warning,
        market_phase=market_phase,
        signal_action=signal_action,
        signal_strength=signal_strength,
        signal_summary=signal_summary,
        rules=rules,
        trade_setup=trade_setup,
        strikes=sorted_strikes,
        vwap_series=vwap_series or [],
    )
