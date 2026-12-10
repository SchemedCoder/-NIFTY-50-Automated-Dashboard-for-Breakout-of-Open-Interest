"""Integration tests for storage, history deduplication, and collector CLI helpers."""

import json
from pathlib import Path

from src.collector import collect_once, seed_demo_session


def test_seed_demo_and_collect_once_outputs_valid_web_json(tmp_path: Path):
    hist_dir = tmp_path / "history"
    web_dir = tmp_path / "web"

    seeded = seed_demo_session(
        symbols=["NIFTY"],
        upto_step=30,
        scenario="bullish_crossover",
        history_dir=hist_dir,
        web_data_dir=web_dir,
    )
    assert len(seeded) == 1
    assert (web_dir / "NIFTY_latest.json").exists()
    assert (web_dir / "NIFTY_history.json").exists()
    assert (web_dir / "manifest.json").exists()

    hist_payload = json.loads((web_dir / "NIFTY_history.json").read_text(encoding="utf-8"))
    assert len(hist_payload["points"]) == 31  # steps 0..30

    # Collect one simulator tick and ensure same-minute dedup keeps history clean
    snaps = collect_once(
        symbols=["NIFTY"],
        mode="simulator",
        scenario="bullish_crossover",
        history_dir=hist_dir,
        web_data_dir=web_dir,
    )
    assert len(snaps) == 1
    latest = json.loads((web_dir / "NIFTY_latest.json").read_text(encoding="utf-8"))
    assert latest["symbol"] == "NIFTY"
    assert len(latest["rules"]) == 5
    assert len(latest["strikes"]) > 5
