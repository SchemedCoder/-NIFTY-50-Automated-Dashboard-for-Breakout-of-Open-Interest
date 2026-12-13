"""CLI collector for GitHub Actions scheduled updates & local real-time loops."""

import argparse
import os
import time
from pathlib import Path
from typing import List, Optional

from src.config import SYMBOLS, StrategyConfig, load_strategy_config
from src.fetchers import DhanFetcher, NSEFetcher, SASFetcher, SimulatorFetcher
from src.models import MarketSnapshot
from src.profiles import SIMULATION_PROFILES, run_profile_simulation
from src.strategy import evaluate_snapshot
from src.storage import (
    append_snapshot_to_history,
    export_sim_profile_reports,
    export_web_dashboard_data,
    update_web_manifest,
)


def resolve_fetcher(mode: str, scenario: str = "bullish_crossover"):
    """Select fetcher by explicit mode or auto priority (SAS -> Dhan -> NSE)."""
    mode = mode.lower()
    if mode == "simulator":
        return SimulatorFetcher(scenario=scenario)
    if mode == "sas":
        return SASFetcher()
    if mode == "dhan":
        return DhanFetcher()
    if mode == "nse":
        return NSEFetcher()
    if mode == "auto":
        if os.getenv("SAS_ACCESS_TOKEN") or (
            os.getenv("SAS_USER_ID") and os.getenv("SAS_PASSWORD") and os.getenv("SAS_TOTP_SECRET")
        ):
            return SASFetcher()
        if os.getenv("DHAN_CLIENT_ID") and os.getenv("DHAN_ACCESS_TOKEN"):
            return DhanFetcher()
        return NSEFetcher()
    raise ValueError(f"Unknown mode: {mode}")


def collect_once(
    symbols: List[str],
    mode: str = "auto",
    fallback_simulator: bool = True,
    scenario: str = "bullish_crossover",
    history_dir: Path = Path("data/history"),
    web_data_dir: Path = Path("docs/data"),
    cfg: Optional[StrategyConfig] = None,
) -> List[MarketSnapshot]:
    """Fetch, evaluate, persist history, and export dashboard JSON for given symbols."""
    cfg = cfg or load_strategy_config()
    fetcher = resolve_fetcher(mode, scenario=scenario)
    snapshots: List[MarketSnapshot] = []

    for sym in symbols:
        sym = sym.upper()
        sym_cfg = StrategyConfig(
            entry_start_hhmm=cfg.entry_start_hhmm,
            entry_cutoff_hhmm=cfg.entry_cutoff_hhmm,
            enforce_time_filter=cfg.enforce_time_filter,
            bullish_pcr_threshold=cfg.bullish_pcr_threshold,
            bearish_pcr_threshold=cfg.bearish_pcr_threshold,
            bullish_chg_pcr_threshold=cfg.bullish_chg_pcr_threshold,
            bearish_chg_pcr_threshold=cfg.bearish_chg_pcr_threshold,
            atm_strike_window=cfg.atm_strike_window,
            oi_diff_breakout_threshold=cfg.oi_diff_breakout_threshold,
            smc_imbalance_ratio=cfg.smc_imbalance_ratio,
            require_oi_diff_breakout=cfg.require_oi_diff_breakout,
            require_near_vwap_band=cfg.require_near_vwap_band,
            vwap_band_pct=cfg.vwap_band_pct,
            target_points=cfg.target_points,
            stop_loss_points=cfg.stop_loss_points,
            lot_size=cfg.lot_size if sym == "NIFTY" else SYMBOLS.get(sym, SYMBOLS["NIFTY"]).default_lot_size,
        )
        try:
            payload = fetcher.fetch(sym)
        except Exception as exc:
            if not fallback_simulator:
                raise
            print(f"[WARN] Live fetch failed for {sym} ({exc}); using simulator fallback.")
            payload = SimulatorFetcher(step_index=31, scenario=scenario).fetch(sym)
            payload.source = f"simulator_fallback ({type(exc).__name__})"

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
            cfg=sym_cfg,
            india_vix=payload.india_vix,
            vwap_series=payload.vwap_series,
        )
        history_points = append_snapshot_to_history(snap, history_dir=history_dir)
        export_web_dashboard_data(snap, history_points, web_data_dir=web_data_dir)
        snapshots.append(snap)
        print(
            f"[{snap.time_ist} IST] {snap.symbol} | Spot {snap.spot_price:.2f} | "
            f"VWAP {snap.vwap:.2f} | PCR {snap.pcr_oi:.2f} | ΔOI PCR {snap.pcr_chg_oi:.2f} | "
            f"Signal: {snap.signal_action} ({snap.source})"
        )

    if snapshots:
        update_web_manifest(snapshots, web_data_dir=web_data_dir)
    return snapshots


def seed_demo_session(
    symbols: List[str],
    upto_step: int = 32,
    scenario: str = "bullish_crossover",
    history_dir: Path = Path("data/history"),
    web_data_dir: Path = Path("docs/data"),
) -> List[MarketSnapshot]:
    """Populate a realistic intraday Change-in-OI curve (09:15 to ~11:55 IST) for instant preview."""
    latest_snapshots: List[MarketSnapshot] = []
    sim = SimulatorFetcher(scenario=scenario)
    base_cfg = load_strategy_config()
    for sym in symbols:
        sym = sym.upper()
        sym_cfg = StrategyConfig(
            entry_start_hhmm=base_cfg.entry_start_hhmm,
            entry_cutoff_hhmm=base_cfg.entry_cutoff_hhmm,
            enforce_time_filter=base_cfg.enforce_time_filter,
            bullish_pcr_threshold=base_cfg.bullish_pcr_threshold,
            bearish_pcr_threshold=base_cfg.bearish_pcr_threshold,
            bullish_chg_pcr_threshold=base_cfg.bullish_chg_pcr_threshold,
            bearish_chg_pcr_threshold=base_cfg.bearish_chg_pcr_threshold,
            atm_strike_window=base_cfg.atm_strike_window,
            oi_diff_breakout_threshold=base_cfg.oi_diff_breakout_threshold,
            smc_imbalance_ratio=base_cfg.smc_imbalance_ratio,
            require_oi_diff_breakout=base_cfg.require_oi_diff_breakout,
            require_near_vwap_band=base_cfg.require_near_vwap_band,
            vwap_band_pct=base_cfg.vwap_band_pct,
            target_points=base_cfg.target_points,
            stop_loss_points=base_cfg.stop_loss_points,
            lot_size=base_cfg.lot_size if sym == "NIFTY" else SYMBOLS.get(sym, SYMBOLS["NIFTY"]).default_lot_size,
        )
        payloads = sim.generate_full_session_history(sym, upto_step=upto_step)
        history_points = []
        last_snap = None
        for p in payloads:
            snap = evaluate_snapshot(
                symbol=p.symbol,
                timestamp_dt=p.timestamp_dt,
                source=p.source,
                expiry_date=p.expiry_date,
                spot_price=p.spot_price,
                prev_close=p.prev_close,
                vwap=p.vwap,
                vwap_source=p.vwap_source,
                strikes=p.strikes,
                cfg=sym_cfg,
                india_vix=p.india_vix,
                vwap_series=p.vwap_series,
            )
            history_points = append_snapshot_to_history(snap, history_dir=history_dir)
            last_snap = snap
        if last_snap is not None:
            export_web_dashboard_data(last_snap, history_points, web_data_dir=web_data_dir)
            latest_snapshots.append(last_snap)
    if latest_snapshots:
        update_web_manifest(latest_snapshots, web_data_dir=web_data_dir)
    export_all_sim_profiles(symbols=symbols, scenario=scenario, web_data_dir=web_data_dir)
    return latest_snapshots


def export_all_sim_profiles(
    symbols: List[str],
    scenario: str = "bullish_crossover",
    web_data_dir: Path = Path("docs/data"),
) -> List[dict]:
    """Run all simulation profiles across requested symbols and export JSON report."""
    reports = []
    for sym in symbols:
        for pid in SIMULATION_PROFILES:
            rep = run_profile_simulation(profile_id=pid, symbol=sym, scenario=scenario)
            reports.append(rep.to_dict())
    export_sim_profile_reports(reports, web_data_dir=web_data_dir)
    return reports


def main() -> None:
    parser = argparse.ArgumentParser(description="NIFTY 50 Intraday OI Strategy Live Collector")
    parser.add_argument("--symbols", nargs="+", default=["NIFTY"])
    parser.add_argument("--strategy", default=None, help="Strategy preset name from strategy_params.json")
    parser.add_argument("--mode", choices=["auto", "nse", "sas", "dhan", "simulator"], default="auto")
    parser.add_argument(
        "--scenario",
        choices=["bullish_crossover", "bearish_breakdown", "oi_trap_whipsaw"],
        default="bullish_crossover",
    )
    parser.add_argument("--strict-live", action="store_true", help="Fail instead of falling back to simulator")
    parser.add_argument("--seed-demo", action="store_true", help="Seed full demo intraday OI curve")
    parser.add_argument("--simulate-profile", action="store_true", help="Run & export simulation profile reports")
    parser.add_argument("--loop", action="store_true", help="Continuously poll on local machine")
    parser.add_argument("--interval", type=int, default=15, help="Loop poll interval in seconds")
    parser.add_argument("--export-web", default="docs/data", help="Directory for web dashboard JSON files")
    parser.add_argument("--history-dir", default="data/history", help="Directory for daily history JSON")
    args = parser.parse_args()

    web_dir = Path(args.export_web)
    hist_dir = Path(args.history_dir)
    active_cfg = load_strategy_config(strategy_name=args.strategy)

    if args.simulate_profile:
        reps = export_all_sim_profiles(args.symbols, scenario=args.scenario, web_data_dir=web_dir)
        print(f"Exported {len(reps)} simulation profile reports -> {web_dir / 'sim_profiles.json'}")
        return

    if args.seed_demo:
        snaps = seed_demo_session(args.symbols, scenario=args.scenario, history_dir=hist_dir, web_data_dir=web_dir)
        print(f"Seeded demo intraday history for {[s.symbol for s in snaps]} -> {web_dir}")
        return

    if args.loop:
        print(f"Starting continuous collector every {args.interval}s (Ctrl+C to stop)...")
        while True:
            collect_once(
                symbols=args.symbols,
                mode=args.mode,
                fallback_simulator=not args.strict_live,
                scenario=args.scenario,
                history_dir=hist_dir,
                web_data_dir=web_dir,
                cfg=active_cfg,
            )
            time.sleep(max(3, args.interval))
    else:
        collect_once(
            symbols=args.symbols,
            mode=args.mode,
            fallback_simulator=not args.strict_live,
            scenario=args.scenario,
            history_dir=hist_dir,
            web_data_dir=web_dir,
            cfg=active_cfg,
        )


if __name__ == "__main__":
    main()
