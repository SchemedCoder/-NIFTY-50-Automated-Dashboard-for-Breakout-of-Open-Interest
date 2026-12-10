"""Simulation profiles and paper-trading P&L tracker for the 5-Rule OI Strategy."""

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional

from src.config import SYMBOLS, StrategyConfig
from src.fetchers.simulator import SimulatorFetcher
from src.models import MarketSnapshot
from src.strategy import evaluate_snapshot


@dataclass(frozen=True)
class TradingProfile:
    """Named strategy & risk preset for live or simulated trading."""

    profile_id: str
    name: str
    description: str
    starting_capital_inr: float
    lots_per_trade: int
    strategy_config: StrategyConfig


SIMULATION_PROFILES: Dict[str, TradingProfile] = {
    "balanced_5rule": TradingProfile(
        profile_id="balanced_5rule",
        name="Balanced 5-Rule (Sanjay Kathuria Standard)",
        description="Post-11:30 AM IST filter ON, PCR >= 1.15 / <= 0.85, VWAP ±0.25%, Target +35 pts / SL -25 pts.",
        starting_capital_inr=100_000.0,
        lots_per_trade=1,
        strategy_config=StrategyConfig(
            enforce_time_filter=True,
            bullish_pcr_threshold=1.15,
            bearish_pcr_threshold=0.85,
            vwap_band_pct=0.25,
            target_points=35.0,
            stop_loss_points=25.0,
        ),
    ),
    "scalper_30_25": TradingProfile(
        profile_id="scalper_30_25",
        name="Fast Scalper (30 Target / 25 SL)",
        description="Tighter 30-pt profit booking with 25-pt strict SL and slightly wider VWAP pullback band (±0.35%).",
        starting_capital_inr=100_000.0,
        lots_per_trade=1,
        strategy_config=StrategyConfig(
            enforce_time_filter=True,
            bullish_pcr_threshold=1.10,
            bearish_pcr_threshold=0.90,
            vwap_band_pct=0.35,
            target_points=30.0,
            stop_loss_points=25.0,
        ),
    ),
    "high_conviction_40_30": TradingProfile(
        profile_id="high_conviction_40_30",
        name="High-Conviction Runner (40 Target / 30 SL)",
        description="Stricter PCR >= 1.25 / <= 0.80 confirmation, tight VWAP ±0.20% entry, Target +40 pts / SL -30 pts.",
        starting_capital_inr=150_000.0,
        lots_per_trade=2,
        strategy_config=StrategyConfig(
            enforce_time_filter=True,
            bullish_pcr_threshold=1.25,
            bearish_pcr_threshold=0.80,
            bullish_chg_pcr_threshold=1.25,
            bearish_chg_pcr_threshold=0.80,
            vwap_band_pct=0.20,
            target_points=40.0,
            stop_loss_points=30.0,
        ),
    ),
    "sandbox_all_day": TradingProfile(
        profile_id="sandbox_all_day",
        name="All-Day Sandbox (11:30 Filter OFF)",
        description="Observation & stress-test profile with pre-11:30 AM override enabled to test morning whipsaws.",
        starting_capital_inr=100_000.0,
        lots_per_trade=1,
        strategy_config=StrategyConfig(
            enforce_time_filter=False,
            bullish_pcr_threshold=1.15,
            bearish_pcr_threshold=0.85,
            vwap_band_pct=0.25,
            target_points=35.0,
            stop_loss_points=25.0,
        ),
    ),
}


@dataclass
class SimulatedTrade:
    """Single paper trade tracked through intraday ticks."""

    trade_id: int
    symbol: str
    option_symbol: str
    option_type: str
    strike: float
    entry_time: str
    entry_price: float
    target_price: float
    stop_loss_price: float
    lots: int
    lot_size: int
    exit_time: Optional[str] = None
    exit_price: Optional[float] = None
    status: str = "OPEN"  # OPEN, TARGET_HIT, SL_HIT, EOD_CLOSE
    pnl_points: float = 0.0
    pnl_inr: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class SimProfileReport:
    """Summary metrics and trade ledger for a simulated profile run."""

    profile_id: str
    profile_name: str
    description: str
    symbol: str
    scenario: str
    starting_capital_inr: float
    ending_capital_inr: float
    net_pnl_inr: float
    net_pnl_points: float
    return_pct: float
    total_trades: int
    wins: int
    losses: int
    win_rate_pct: float
    trades: List[SimulatedTrade] = field(default_factory=list)
    equity_curve: List[Dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "profile_id": self.profile_id,
            "profile_name": self.profile_name,
            "description": self.description,
            "symbol": self.symbol,
            "scenario": self.scenario,
            "starting_capital_inr": round(self.starting_capital_inr, 2),
            "ending_capital_inr": round(self.ending_capital_inr, 2),
            "net_pnl_inr": round(self.net_pnl_inr, 2),
            "net_pnl_points": round(self.net_pnl_points, 2),
            "return_pct": round(self.return_pct, 2),
            "total_trades": self.total_trades,
            "wins": self.wins,
            "losses": self.losses,
            "win_rate_pct": round(self.win_rate_pct, 2),
            "trades": [t.to_dict() for t in self.trades],
            "equity_curve": self.equity_curve,
        }


def _find_strike_ltp(snap: MarketSnapshot, strike: float, opt_type: str) -> float:
    for row in snap.strikes:
        if row.strike == strike:
            return row.ce_ltp if opt_type == "CE" else row.pe_ltp
    return snap.atm_ce_ltp if opt_type == "CE" else snap.atm_pe_ltp


def run_profile_simulation(
    profile_id: str = "balanced_5rule",
    symbol: str = "NIFTY",
    scenario: str = "bullish_crossover",
    upto_step: int = 75,
) -> SimProfileReport:
    """Replay a full simulated session using the chosen profile and track Target/SL paper P&L."""
    profile = SIMULATION_PROFILES.get(profile_id, SIMULATION_PROFILES["balanced_5rule"])
    symbol = symbol.upper()
    sym_meta = SYMBOLS.get(symbol, SYMBOLS["NIFTY"])
    base_cfg = profile.strategy_config
    cfg = StrategyConfig(
        entry_start_hhmm=base_cfg.entry_start_hhmm,
        entry_cutoff_hhmm=base_cfg.entry_cutoff_hhmm,
        enforce_time_filter=base_cfg.enforce_time_filter,
        bullish_pcr_threshold=base_cfg.bullish_pcr_threshold,
        bearish_pcr_threshold=base_cfg.bearish_pcr_threshold,
        bullish_chg_pcr_threshold=base_cfg.bullish_chg_pcr_threshold,
        bearish_chg_pcr_threshold=base_cfg.bearish_chg_pcr_threshold,
        atm_strike_window=base_cfg.atm_strike_window,
        vwap_band_pct=base_cfg.vwap_band_pct,
        target_points=base_cfg.target_points,
        stop_loss_points=base_cfg.stop_loss_points,
        lot_size=sym_meta.default_lot_size,
    )

    sim = SimulatorFetcher(scenario=scenario)
    payloads = sim.generate_full_session_history(symbol, upto_step=upto_step)

    capital = profile.starting_capital_inr
    trades: List[SimulatedTrade] = []
    open_trade: Optional[SimulatedTrade] = None
    equity_curve: List[Dict[str, Any]] = []

    for payload in payloads:
        snap = evaluate_snapshot(
            symbol=payload.symbol,
            timestamp_dt=payload.timestamp_dt,
            source=payload.source,
            expiry_date=payload.expiry_date,
            spot_price=payload.spot_price,
            prev_close=payload.prev_close,
            vwap=payload.vwap,
            vwap_source=payload.vwap_source,
            strikes=payload.strikes,
            cfg=cfg,
            india_vix=payload.india_vix,
            vwap_series=payload.vwap_series,
        )

        # Manage open simulated position first
        if open_trade is not None:
            ltp = _find_strike_ltp(snap, open_trade.strike, open_trade.option_type)
            qty = open_trade.lots * open_trade.lot_size
            hit_target = ltp >= open_trade.target_price
            hit_sl = ltp <= open_trade.stop_loss_price
            eod = snap.time_ist >= "15:15"

            if hit_target or hit_sl or eod:
                if hit_target:
                    exit_px = open_trade.target_price
                    open_trade.status = "TARGET_HIT"
                elif hit_sl:
                    exit_px = open_trade.stop_loss_price
                    open_trade.status = "SL_HIT"
                else:
                    exit_px = ltp
                    open_trade.status = "EOD_CLOSE"

                open_trade.exit_time = snap.time_ist
                open_trade.exit_price = round(exit_px, 2)
                open_trade.pnl_points = round(exit_px - open_trade.entry_price, 2)
                open_trade.pnl_inr = round(open_trade.pnl_points * qty, 2)
                capital += open_trade.pnl_inr
                trades.append(open_trade)
                open_trade = None

        # Open a new simulated trade if flat and signal triggers
        if open_trade is None and snap.signal_action in ("BUY CE", "BUY PE") and snap.trade_setup:
            ts = snap.trade_setup
            open_trade = SimulatedTrade(
                trade_id=len(trades) + 1,
                symbol=symbol,
                option_symbol=ts.option_symbol,
                option_type=ts.option_type,
                strike=ts.strike,
                entry_time=snap.time_ist,
                entry_price=ts.entry_price,
                target_price=ts.target_price,
                stop_loss_price=ts.stop_loss_price,
                lots=profile.lots_per_trade,
                lot_size=sym_meta.default_lot_size,
            )

        unrealized_inr = 0.0
        if open_trade is not None:
            cur_ltp = _find_strike_ltp(snap, open_trade.strike, open_trade.option_type)
            unrealized_inr = (cur_ltp - open_trade.entry_price) * open_trade.lots * open_trade.lot_size

        equity_curve.append(
            {
                "time_ist": snap.time_ist,
                "equity_inr": round(capital + unrealized_inr, 2),
                "realized_pnl_inr": round(capital - profile.starting_capital_inr, 2),
                "signal": snap.signal_action,
            }
        )

    if open_trade is not None:
        # Close remaining open position at last snapshot price
        last_snap = evaluate_snapshot(
            symbol=payloads[-1].symbol,
            timestamp_dt=payloads[-1].timestamp_dt,
            source=payloads[-1].source,
            expiry_date=payloads[-1].expiry_date,
            spot_price=payloads[-1].spot_price,
            prev_close=payloads[-1].prev_close,
            vwap=payloads[-1].vwap,
            vwap_source=payloads[-1].vwap_source,
            strikes=payloads[-1].strikes,
            cfg=cfg,
        )
        ltp = _find_strike_ltp(last_snap, open_trade.strike, open_trade.option_type)
        qty = open_trade.lots * open_trade.lot_size
        open_trade.exit_time = last_snap.time_ist
        open_trade.exit_price = round(ltp, 2)
        open_trade.status = "EOD_CLOSE"
        open_trade.pnl_points = round(ltp - open_trade.entry_price, 2)
        open_trade.pnl_inr = round(open_trade.pnl_points * qty, 2)
        capital += open_trade.pnl_inr
        trades.append(open_trade)

    net_pnl_inr = capital - profile.starting_capital_inr
    net_pnl_pts = sum(t.pnl_points for t in trades)
    wins = sum(1 for t in trades if t.pnl_inr > 0)
    losses = sum(1 for t in trades if t.pnl_inr <= 0)
    total = len(trades)
    win_rate = (wins / total * 100.0) if total > 0 else 0.0
    ret_pct = (net_pnl_inr / profile.starting_capital_inr * 100.0) if profile.starting_capital_inr > 0 else 0.0

    return SimProfileReport(
        profile_id=profile.profile_id,
        profile_name=profile.name,
        description=profile.description,
        symbol=symbol,
        scenario=scenario,
        starting_capital_inr=profile.starting_capital_inr,
        ending_capital_inr=capital,
        net_pnl_inr=net_pnl_inr,
        net_pnl_points=net_pnl_pts,
        return_pct=ret_pct,
        total_trades=total,
        wins=wins,
        losses=losses,
        win_rate_pct=win_rate,
        trades=trades,
        equity_curve=equity_curve,
    )
