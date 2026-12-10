"""Snapshot history persistence and GitHub Pages JSON export utilities."""

import json
from pathlib import Path
from typing import Any, Dict, List

from src.models import MarketSnapshot


def ensure_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    return path


def load_history_points(history_file: Path) -> List[Dict[str, Any]]:
    """Load existing intraday history points from JSON if present."""
    if not history_file.exists():
        return []
    try:
        data = json.loads(history_file.read_text(encoding="utf-8"))
        if isinstance(data, list):
            return data
        if isinstance(data, dict) and isinstance(data.get("points"), list):
            return data["points"]
    except Exception:
        return []
    return []


def append_snapshot_to_history(
    snapshot: MarketSnapshot,
    history_dir: Path = Path("data/history"),
) -> List[Dict[str, Any]]:
    """Append (or replace matching HH:MM) snapshot point in daily history file."""
    ensure_dir(history_dir)
    history_file = history_dir / f"{snapshot.symbol}_{snapshot.date_ist}.json"
    points = load_history_points(history_file)
    new_point = snapshot.to_history_point()

    # Keep one clean point per HH:MM IST
    updated = [p for p in points if p.get("time_ist") != new_point["time_ist"]]
    updated.append(new_point)
    updated.sort(key=lambda p: p.get("time_ist", ""))

    history_file.write_text(json.dumps(updated, indent=2), encoding="utf-8")
    return updated


def export_web_dashboard_data(
    snapshot: MarketSnapshot,
    history_points: List[Dict[str, Any]],
    web_data_dir: Path = Path("docs/data"),
) -> None:
    """Write latest snapshot, history series, and manifest for the live web dashboard."""
    ensure_dir(web_data_dir)

    latest_path = web_data_dir / f"{snapshot.symbol}_latest.json"
    latest_path.write_text(json.dumps(snapshot.to_dict(), indent=2), encoding="utf-8")

    history_path = web_data_dir / f"{snapshot.symbol}_history.json"
    history_payload = {
        "symbol": snapshot.symbol,
        "date_ist": snapshot.date_ist,
        "points": history_points,
    }
    history_path.write_text(json.dumps(history_payload, indent=2), encoding="utf-8")


def update_web_manifest(
    snapshots: List[MarketSnapshot],
    web_data_dir: Path = Path("docs/data"),
) -> None:
    """Update docs/data/manifest.json with latest run metadata."""
    ensure_dir(web_data_dir)
    manifest_path = web_data_dir / "manifest.json"
    existing: Dict[str, Any] = {}
    if manifest_path.exists():
        try:
            existing = json.loads(manifest_path.read_text(encoding="utf-8"))
        except Exception:
            existing = {}

    symbols_meta = existing.get("symbols", {})
    for snap in snapshots:
        symbols_meta[snap.symbol] = {
            "symbol": snap.symbol,
            "last_updated_ist": snap.timestamp_ist,
            "time_ist": snap.time_ist,
            "source": snap.source,
            "signal_action": snap.signal_action,
            "spot_price": snap.spot_price,
            "pcr_oi": snap.pcr_oi,
            "pcr_chg_oi": snap.pcr_chg_oi,
        }

    manifest = {
        "updated_at_ist": snapshots[-1].timestamp_ist if snapshots else existing.get("updated_at_ist", ""),
        "available_symbols": sorted(symbols_meta.keys()),
        "symbols": symbols_meta,
    }
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")


def export_sim_profile_reports(
    reports: List[Dict[str, Any]],
    web_data_dir: Path = Path("docs/data"),
) -> None:
    """Export simulated profile reports for the GitHub Pages dashboard."""
    ensure_dir(web_data_dir)
    out_path = web_data_dir / "sim_profiles.json"
    out_path.write_text(json.dumps({"profiles": reports}, indent=2), encoding="utf-8")

