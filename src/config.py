"""Strategy configuration and symbol definitions."""

from dataclasses import dataclass, field
from typing import Dict, List


@dataclass(frozen=True)
class SymbolConfig:
    """Market metadata for an Indian index option underlying."""

    symbol: str
    display_name: str
    yahoo_ticker: str
    futures_proxy_ticker: str
    strike_step: int
    default_lot_size: int


SYMBOLS: Dict[str, SymbolConfig] = {
    "NIFTY": SymbolConfig(
        symbol="NIFTY",
        display_name="NIFTY 50",
        yahoo_ticker="^NSEI",
        futures_proxy_ticker="NIFTYBEES.NS",
        strike_step=50,
        default_lot_size=75,
    ),
    "BANKNIFTY": SymbolConfig(
        symbol="BANKNIFTY",
        display_name="NIFTY BANK",
        yahoo_ticker="^NSEBANK",
        futures_proxy_ticker="BANKBEES.NS",
        strike_step=100,
        default_lot_size=30,
    ),
    "FINNIFTY": SymbolConfig(
        symbol="FINNIFTY",
        display_name="NIFTY FIN SERVICE",
        yahoo_ticker="NIFTY_FIN_SERVICE.NS",
        futures_proxy_ticker="NIFTYBEES.NS",
        strike_step=50,
        default_lot_size=65,
    ),
}


@dataclass
class StrategyConfig:
    """Parameters matching the 5 Proven Rules intraday options framework."""

    # Rule 1: Trade after 11:30 AM IST to skip opening whipsaws
    entry_start_hhmm: str = "11:30"
    entry_cutoff_hhmm: str = "15:10"
    enforce_time_filter: bool = True

    # Rule 2: PCR & Change in OI sentiment thresholds
    bullish_pcr_threshold: float = 1.15
    bearish_pcr_threshold: float = 0.85
    bullish_chg_pcr_threshold: float = 1.15
    bearish_chg_pcr_threshold: float = 0.85
    atm_strike_window: int = 8  # ATM +/- N strikes for focused ΔOI analysis
    oi_diff_breakout_threshold: int = 500_000  # Net (PE ΔOI - CE ΔOI) breakout threshold

    # Rule 3: Enter near VWAP
    vwap_band_pct: float = 0.25  # Within +/-0.25% of VWAP considered "near VWAP"

    # Rule 4 & 5: Option premium Target (30-40 pts) & Strict Stop Loss (25-30 pts)
    target_points: float = 35.0
    stop_loss_points: float = 25.0
    lot_size: int = 75

    # Market hours (IST)
    market_open_hhmm: str = "09:15"
    market_close_hhmm: str = "15:30"
    tracked_symbols: List[str] = field(default_factory=lambda: ["NIFTY", "BANKNIFTY"])
