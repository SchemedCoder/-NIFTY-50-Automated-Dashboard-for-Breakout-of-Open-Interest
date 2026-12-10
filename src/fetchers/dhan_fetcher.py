"""Optional DhanHQ v2 API fetcher for reliable cloud/GitHub Actions live option chain data."""

import os
from datetime import datetime
from typing import Any, Dict, List, Optional
import pytz
import requests

from src.fetchers.base import BaseFetcher, RawMarketPayload
from src.fetchers.nse_fetcher import NSEFetcher
from src.models import OptionStrikeData

IST = pytz.timezone("Asia/Kolkata")

DHAN_SECURITY_MAP: Dict[str, Dict[str, Any]] = {
    "NIFTY": {"UnderlyingScrip": 13, "UnderlyingSeg": "IDX_I"},
    "BANKNIFTY": {"UnderlyingScrip": 25, "UnderlyingSeg": "IDX_I"},
    "FINNIFTY": {"UnderlyingScrip": 27, "UnderlyingSeg": "IDX_I"},
}


class DhanFetcher(BaseFetcher):
    """Fetch live option chain from DhanHQ v2 when DHAN_CLIENT_ID & DHAN_ACCESS_TOKEN are set."""

    name = "dhan_live"
    BASE_URL = "https://api.dhan.co/v2"

    def __init__(
        self,
        client_id: Optional[str] = None,
        access_token: Optional[str] = None,
        timeout: int = 12,
    ):
        self.client_id = client_id or os.getenv("DHAN_CLIENT_ID", "")
        self.access_token = access_token or os.getenv("DHAN_ACCESS_TOKEN", "")
        self.timeout = timeout
        if not self.client_id or not self.access_token:
            raise RuntimeError("DHAN_CLIENT_ID and DHAN_ACCESS_TOKEN are required for DhanFetcher")

    def _headers(self) -> Dict[str, str]:
        return {
            "Content-Type": "application/json",
            "access-token": self.access_token,
            "client-id": self.client_id,
        }

    def fetch(self, symbol: str) -> RawMarketPayload:
        symbol = symbol.upper()
        sec = DHAN_SECURITY_MAP.get(symbol)
        if not sec:
            raise ValueError(f"Unsupported symbol for DhanFetcher: {symbol}")

        exp_resp = requests.post(
            f"{self.BASE_URL}/optionchain/expirylist",
            headers=self._headers(),
            json=sec,
            timeout=self.timeout,
        )
        exp_resp.raise_for_status()
        expiries = exp_resp.json().get("data") or []
        if not expiries:
            raise RuntimeError(f"No expiries returned by DhanHQ for {symbol}")
        nearest_expiry = expiries[0]

        oc_resp = requests.post(
            f"{self.BASE_URL}/optionchain",
            headers=self._headers(),
            json={**sec, "Expiry": nearest_expiry},
            timeout=self.timeout,
        )
        oc_resp.raise_for_status()
        data = oc_resp.json().get("data") or {}
        spot_price = float(data.get("last_price") or 0.0)
        oc_map = data.get("oc") or {}

        strikes: List[OptionStrikeData] = []
        for strike_str, leg_data in oc_map.items():
            strike_val = float(strike_str)
            ce = leg_data.get("ce") or {}
            pe = leg_data.get("pe") or {}
            ce_oi = int(ce.get("oi") or 0)
            ce_prev_oi = int(ce.get("previous_oi") or ce_oi)
            pe_oi = int(pe.get("oi") or 0)
            pe_prev_oi = int(pe.get("previous_oi") or pe_oi)
            strikes.append(
                OptionStrikeData(
                    strike=strike_val,
                    ce_oi=ce_oi,
                    ce_chg_oi=ce_oi - ce_prev_oi,
                    ce_volume=int(ce.get("volume") or 0),
                    ce_iv=float(ce.get("implied_volatility") or 0.0),
                    ce_ltp=float(ce.get("last_price") or 0.0),
                    pe_oi=pe_oi,
                    pe_chg_oi=pe_oi - pe_prev_oi,
                    pe_volume=int(pe.get("volume") or 0),
                    pe_iv=float(pe.get("implied_volatility") or 0.0),
                    pe_ltp=float(pe.get("last_price") or 0.0),
                )
            )
        strikes.sort(key=lambda s: s.strike)

        # Reuse Yahoo Finance intraday bars for VWAP & prev_close
        vwap_val, vwap_series, prev_close = NSEFetcher(timeout=self.timeout)._fetch_yahoo_intraday(symbol)
        if vwap_val <= 0:
            vwap_val = spot_price
            vwap_source = "spot_anchor_fallback"
        else:
            vwap_source = "yahoo_intraday"

        return RawMarketPayload(
            symbol=symbol,
            timestamp_dt=datetime.now(IST),
            source=self.name,
            expiry_date=nearest_expiry,
            spot_price=spot_price,
            prev_close=prev_close or spot_price,
            vwap=round(vwap_val, 2),
            vwap_source=vwap_source,
            strikes=strikes,
            india_vix=None,
            vwap_series=vwap_series,
        )
