"""Realistic intraday Change-in-OI & VWAP simulator for demo, backtesting & after-hours."""

import math
from datetime import datetime, timedelta
from typing import Dict, List, Optional
import pytz

from src.config import SYMBOLS
from src.fetchers.base import BaseFetcher, RawMarketPayload
from src.models import OptionStrikeData

IST = pytz.timezone("Asia/Kolkata")


class SimulatorFetcher(BaseFetcher):
    """Generates a coherent intraday session showing pre-11:30 noise and post-11:30 OI trends."""

    name = "simulator"

    def __init__(self, step_index: Optional[int] = None, scenario: str = "bullish_crossover"):
        """
        Args:
            step_index: 0..75 corresponding to 5-min bars from 09:15 to 15:30 IST.
                        If None, advances automatically on each fetch() call.
            scenario: "bullish_crossover" or "bearish_breakdown".
        """
        self._step = 28 if step_index is None else step_index  # default ~11:35 AM IST
        self._auto_advance = step_index is None
        self.scenario = scenario

    def fetch(self, symbol: str) -> RawMarketPayload:
        symbol = symbol.upper()
        sym_meta = SYMBOLS.get(symbol, SYMBOLS["NIFTY"])
        base_spot = 24250.0 if symbol == "NIFTY" else (52100.0 if symbol == "BANKNIFTY" else 23800.0)
        step_size = sym_meta.strike_step

        step = self._step % 76
        if self._auto_advance:
            self._step = (self._step + 1) % 76

        now_date = datetime.now(IST).replace(hour=9, minute=15, second=0, microsecond=0)
        ts_dt = now_date + timedelta(minutes=5 * step)

        # Build intraday spot + VWAP path up to current step
        vwap_series: List[Dict] = []
        cum_pv = 0.0
        cum_vol = 0.0
        spot = base_spot
        vwap = base_spot
        direction = -1.0 if self.scenario == "bearish_breakdown" else 1.0

        for i in range(step + 1):
            t_bar = now_date + timedelta(minutes=5 * i)
            if i < 27:  # 09:15 - 11:25 noisy morning chop
                drift = math.sin(i * 0.65) * (step_size * 0.9) - direction * (step_size * 0.25)
            elif self.scenario == "oi_trap_whipsaw":
                progress = i - 27
                drift = step_size * 0.55 + abs(math.sin(progress * 0.35)) * (step_size * 0.25)
            else:  # 11:30+ directional trend with a VWAP pullback around step 28-31
                progress = i - 27
                pullback = math.exp(-((progress - 3) ** 2) / 6.0) * (step_size * 0.65)
                drift = direction * (progress * step_size * 0.14 - pullback) + math.sin(i * 0.4) * (step_size * 0.12)

            bar_spot = base_spot + drift
            bar_vol = 120000 + int(45000 * abs(math.cos(i * 0.3)))
            if i >= 27:
                bar_vol = int(bar_vol * 1.45)
            cum_pv += bar_spot * bar_vol
            cum_vol += bar_vol
            bar_vwap = cum_pv / cum_vol
            vwap_series.append(
                {
                    "time_ist": t_bar.strftime("%H:%M"),
                    "close": round(bar_spot, 2),
                    "vwap": round(bar_vwap, 2),
                    "volume": bar_vol,
                }
            )
            spot = bar_spot
            vwap = bar_vwap

        # Anchor spot close to VWAP right after 11:30 for clean entry signal demonstration
        atm = round(spot / step_size) * step_size
        strikes: List[OptionStrikeData] = []
        post_1130 = step >= 27

        for offset in range(-10, 11):
            strike = float(atm + offset * step_size)
            dist = abs(offset)
            # Base OI forms natural walls at +/- 3 to 5 strikes
            base_ce_oi = int(max(180_000, (3_800_000 - dist * 290_000) * (1.25 if offset in (2, 4) else 0.9)))
            base_pe_oi = int(max(180_000, (3_900_000 - dist * 280_000) * (1.3 if offset in (-2, -4) else 0.9)))

            if not post_1130:
                # Choppy morning: both CE & PE adding nearly equally
                ce_chg = int(120_000 + 80_000 * math.sin(step * 0.5 + offset))
                pe_chg = int(115_000 + 80_000 * math.cos(step * 0.5 + offset))
            elif self.scenario == "oi_trap_whipsaw":
                # Bull-trap scenario: Spot floats above VWAP while Call writers aggressively add OI
                ce_chg = int((390_000 + (step - 27) * 35_000) * max(0.35, 1.35 - dist * 0.1))
                pe_chg = int((140_000 + (step - 27) * 8_000) * max(0.3, 1.0 - dist * 0.08))
            elif self.scenario == "bullish_crossover":
                # Put writers dominate near ATM & ITM/OTM supports; Calls unwind near ATM
                pe_boost = max(0.3, 1.4 - dist * 0.1)
                pe_chg = int((350_000 + (step - 27) * 42_000) * pe_boost)
                ce_chg = int((-90_000 if offset <= 0 else 110_000) + (step - 27) * (6_000 if offset > 2 else -5_000))
            else:
                # Bearish: Call writers dominate; Puts unwind
                ce_boost = max(0.3, 1.4 - dist * 0.1)
                ce_chg = int((360_000 + (step - 27) * 44_000) * ce_boost)
                pe_chg = int((-85_000 if offset >= 0 else 105_000) + (step - 27) * (5_000 if offset < -2 else -5_000))

            intrinsic_ce = max(0.0, spot - strike)
            intrinsic_pe = max(0.0, strike - spot)
            time_val = max(12.0, 145.0 * math.exp(-dist * 0.28))
            ce_ltp = round(intrinsic_ce + time_val + (12.0 if direction > 0 and post_1130 else 0.0), 2)
            pe_ltp = round(intrinsic_pe + time_val + (12.0 if direction < 0 and post_1130 else 0.0), 2)

            strikes.append(
                OptionStrikeData(
                    strike=strike,
                    ce_oi=max(50_000, base_ce_oi + ce_chg),
                    ce_chg_oi=ce_chg,
                    ce_volume=max(10_000, abs(ce_chg) * 6),
                    ce_iv=round(13.2 + dist * 0.35, 2),
                    ce_ltp=ce_ltp,
                    ce_net_chg=round(direction * 14.5 if offset == 0 else direction * 6.0, 2),
                    pe_oi=max(50_000, base_pe_oi + pe_chg),
                    pe_chg_oi=pe_chg,
                    pe_volume=max(10_000, abs(pe_chg) * 6),
                    pe_iv=round(13.6 + dist * 0.35, 2),
                    pe_ltp=pe_ltp,
                    pe_net_chg=round(-direction * 11.2 if offset == 0 else -direction * 5.0, 2),
                )
            )

        next_thursday = now_date + timedelta(days=(3 - now_date.weekday()) % 7)
        return RawMarketPayload(
            symbol=symbol,
            timestamp_dt=ts_dt,
            source=self.name,
            expiry_date=next_thursday.strftime("%d-%b-%Y"),
            spot_price=round(spot, 2),
            prev_close=round(base_spot - step_size * 0.4, 2),
            vwap=round(vwap, 2),
            vwap_source="simulator_intraday_vwap",
            strikes=strikes,
            india_vix=13.45,
            vwap_series=vwap_series,
        )

    def generate_full_session_history(self, symbol: str, upto_step: int = 34) -> List[RawMarketPayload]:
        """Generate a sequence of snapshots from 09:15 IST up to upto_step for immediate charting."""
        payloads: List[RawMarketPayload] = []
        saved_step = self._step
        saved_auto = self._auto_advance
        self._auto_advance = False
        try:
            for s in range(0, min(upto_step + 1, 76)):
                self._step = s
                payloads.append(self.fetch(symbol))
        finally:
            self._step = saved_step
            self._auto_advance = saved_auto
        return payloads
