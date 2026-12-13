"""Core data models for option chain snapshots, intraday OI series, and signals."""

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class OptionStrikeData:
    """Single strike slice from an option chain."""

    strike: float
    ce_oi: int = 0
    ce_chg_oi: int = 0
    ce_volume: int = 0
    ce_iv: float = 0.0
    ce_ltp: float = 0.0
    ce_net_chg: float = 0.0
    pe_oi: int = 0
    pe_chg_oi: int = 0
    pe_volume: int = 0
    pe_iv: float = 0.0
    pe_ltp: float = 0.0
    pe_net_chg: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class RuleCheck:
    """Evaluation status of one of the 5 strategy rules."""

    rule_number: int
    name: str
    passed: bool
    status_label: str
    detail: str

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class TradeSetup:
    """Actionable option entry setup with Target (30-40 pts) & SL (25-30 pts)."""

    action: str  # "BUY CE", "BUY PE", "WATCH", "WAIT"
    option_symbol: str
    strike: float
    option_type: str  # "CE" | "PE" | "NONE"
    entry_price: float
    target_price: float
    stop_loss_price: float
    target_points: float
    stop_loss_points: float
    risk_reward_ratio: float
    lot_size: int
    max_risk_inr: float
    expected_reward_inr: float

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class MarketSnapshot:
    """Complete live snapshot of spot, VWAP, OI, Change in OI, PCR, and strategy state."""

    symbol: str
    timestamp_ist: str
    date_ist: str
    time_ist: str
    source: str  # "nse_live", "dhan_live", "yahoo_nse_hybrid", "simulator"
    expiry_date: str
    spot_price: float
    prev_close: float
    spot_change: float
    spot_change_pct: float
    vwap: float
    vwap_source: str
    vwap_diff_pts: float
    vwap_diff_pct: float
    india_vix: Optional[float]
    atm_strike: float
    atm_ce_ltp: float
    atm_pe_ltp: float
    atm_ce_iv: float
    atm_pe_iv: float
    total_ce_oi: int
    total_pe_oi: int
    total_ce_chg_oi: int
    total_pe_chg_oi: int
    atm_ce_chg_oi: int
    atm_pe_chg_oi: int
    net_chg_oi: int  # total_pe_chg_oi - total_ce_chg_oi
    atm_net_chg_oi: int  # atm_pe_chg_oi - atm_ce_chg_oi
    oi_diff_breakout_threshold: int
    oi_diff_breakout_status: str  # "BULLISH_DIFF_BREAK", "BEARISH_DIFF_BREAK", "INSIDE_RANGE"
    smc_breakout_type: str  # CE_SHORT_COVERING_BREAKOUT, PE_WRITING_BREAKOUT, PE_UNWINDING_BREAKDOWN, CE_WRITING_BREAKDOWN, RANGE_BOUND
    autotrender_signal: str  # "STRONG BUY", "BUY", "STRONG SELL", "SELL", "NO TRADE"
    pcr_oi: float
    pcr_chg_oi: float
    max_ce_oi_strike: float
    max_pe_oi_strike: float
    max_ce_chg_oi_strike: float
    max_pe_chg_oi_strike: float
    max_pain_strike: float
    buildup_regime: str  # Long Buildup, Short Buildup, Short Covering, Long Unwinding, Neutral
    oi_trap_warning: Optional[str]
    market_phase: str
    signal_action: str  # "BUY CE", "BUY PE", "WATCH CE", "WATCH PE", "WAIT"
    signal_strength: int  # 0 to 5 rules passed
    signal_summary: str
    rules: List[RuleCheck] = field(default_factory=list)
    trade_setup: Optional[TradeSetup] = None
    strikes: List[OptionStrikeData] = field(default_factory=list)
    vwap_series: List[Dict[str, Any]] = field(default_factory=list)

    def to_history_point(self) -> Dict[str, Any]:
        """Compact time-series point stored for intraday Change in OI graphs."""
        return {
            "timestamp_ist": self.timestamp_ist,
            "time_ist": self.time_ist,
            "spot_price": round(self.spot_price, 2),
            "vwap": round(self.vwap, 2),
            "total_ce_oi": self.total_ce_oi,
            "total_pe_oi": self.total_pe_oi,
            "total_ce_chg_oi": self.total_ce_chg_oi,
            "total_pe_chg_oi": self.total_pe_chg_oi,
            "atm_ce_chg_oi": self.atm_ce_chg_oi,
            "atm_pe_chg_oi": self.atm_pe_chg_oi,
            "net_chg_oi": self.net_chg_oi,
            "atm_net_chg_oi": self.atm_net_chg_oi,
            "oi_diff_breakout_threshold": self.oi_diff_breakout_threshold,
            "oi_diff_breakout_status": self.oi_diff_breakout_status,
            "smc_breakout_type": self.smc_breakout_type,
            "autotrender_signal": self.autotrender_signal,
            "pcr_oi": round(self.pcr_oi, 3),
            "pcr_chg_oi": round(self.pcr_chg_oi, 3),
            "atm_strike": self.atm_strike,
            "atm_ce_ltp": round(self.atm_ce_ltp, 2),
            "atm_pe_ltp": round(self.atm_pe_ltp, 2),
            "signal_action": self.signal_action,
            "signal_strength": self.signal_strength,
            "buildup_regime": self.buildup_regime,
        }

    def to_dict(self) -> Dict[str, Any]:
        data = asdict(self)
        return data
