"""Strategy configuration, JSON preset loader, and Indian index symbol definitions."""

from dataclasses import dataclass, field
import json
from pathlib import Path
from typing import Any, Dict, List, Optional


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
    smc_imbalance_ratio: float = 1.5  # PE/CE ΔOI dominance ratio (SMC AutoTrender style)
    require_oi_diff_breakout: bool = False  # Require |PE ΔOI - CE ΔOI| >= threshold for BUY signal

    # Rule 3: VWAP confirmation (directional vs strict pullback band)
    require_near_vwap_band: bool = True
    vwap_band_pct: float = 0.25  # Within +/-0.25% of VWAP considered "near VWAP"

    # Rule 4 & 5: Option premium Target (30-40 pts) & Strict Stop Loss (25-30 pts)
    target_points: float = 35.0
    stop_loss_points: float = 25.0
    lot_size: int = 75

    # Market hours (IST)
    market_open_hhmm: str = "09:15"
    market_close_hhmm: str = "15:30"
    tracked_symbols: List[str] = field(default_factory=lambda: ["NIFTY"])


def load_strategy_params_file(params_path: Path = Path("strategy_params.json")) -> Dict[str, Any]:
    """Load root strategy_params.json if present (falls back to repo root)."""
    if not params_path.exists():
        repo_root_file = Path(__file__).resolve().parent.parent / "strategy_params.json"
        if repo_root_file.exists():
            params_path = repo_root_file
        else:
            return {}
    return json.loads(params_path.read_text(encoding="utf-8"))


def load_strategy_config(
    strategy_name: Optional[str] = None,
    params_path: Path = Path("strategy_params.json"),
) -> StrategyConfig:
    """Build a StrategyConfig from strategy_params.json for the selected strategy preset."""
    raw = load_strategy_params_file(params_path)
    if not raw:
        return StrategyConfig()

    chosen_name = strategy_name or raw.get("active_strategy") or "smc_nitin_murarka_oi_breakout"
    strategies = raw.get("strategies") or {}
    preset = strategies.get(chosen_name) or next(iter(strategies.values()), {})
    tracked = raw.get("tracked_symbols") or ["NIFTY"]

    return StrategyConfig(
        entry_start_hhmm=str(preset.get("entry_start_hhmm", "09:30")),
        entry_cutoff_hhmm=str(preset.get("entry_cutoff_hhmm", "15:15")),
        enforce_time_filter=bool(preset.get("enforce_time_filter", False)),
        bullish_pcr_threshold=float(preset.get("bullish_pcr_threshold", 1.10)),
        bearish_pcr_threshold=float(preset.get("bearish_pcr_threshold", 0.90)),
        bullish_chg_pcr_threshold=float(preset.get("bullish_chg_pcr_threshold", 1.25)),
        bearish_chg_pcr_threshold=float(preset.get("bearish_chg_pcr_threshold", 0.80)),
        atm_strike_window=int(preset.get("atm_strike_window", 8)),
        oi_diff_breakout_threshold=int(preset.get("oi_diff_breakout_threshold", 500_000)),
        smc_imbalance_ratio=float(preset.get("smc_imbalance_ratio", 1.5)),
        require_oi_diff_breakout=bool(preset.get("require_oi_diff_breakout", True)),
        require_near_vwap_band=bool(preset.get("require_near_vwap_band", False)),
        vwap_band_pct=float(preset.get("vwap_band_pct", 0.25)),
        target_points=float(preset.get("target_points", 35.0)),
        stop_loss_points=float(preset.get("stop_loss_points", 25.0)),
        lot_size=int(preset.get("lot_size", 75)),
        tracked_symbols=list(tracked),
    )
