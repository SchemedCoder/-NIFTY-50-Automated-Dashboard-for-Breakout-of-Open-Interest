"""SAS Online (Alpha Trade / Stocko) live Indian market Option Chain fetcher."""

import os
from datetime import datetime
from typing import Any, Dict, List, Optional
import pytz
import requests

from src.fetchers.base import BaseFetcher, RawMarketPayload
from src.fetchers.nse_fetcher import NSEFetcher
from src.models import OptionStrikeData

IST = pytz.timezone("Asia/Kolkata")


class SASFetcher(BaseFetcher):
    """Fetch live Indian index option chain from SAS Online (alpha.sasonline.in / Stocko)."""

    name = "sas_live"

    def __init__(
        self,
        access_token: Optional[str] = None,
        user_id: Optional[str] = None,
        password: Optional[str] = None,
        totp_secret: Optional[str] = None,
        base_url: Optional[str] = None,
        timeout: int = 12,
    ):
        self.access_token = access_token or os.getenv("SAS_ACCESS_TOKEN", "")
        self.user_id = user_id or os.getenv("SAS_USER_ID", "")
        self.password = password or os.getenv("SAS_PASSWORD", "")
        self.totp_secret = totp_secret or os.getenv("SAS_TOTP_SECRET", "")
        self.base_url = (base_url or os.getenv("SAS_API_BASE_URL", "https://alpha.sasonline.in")).rstrip("/")
        self.timeout = timeout

        if not self.access_token and not (self.user_id and self.password and self.totp_secret):
            raise RuntimeError(
                "SAS Online credentials not configured. Set SAS_ACCESS_TOKEN "
                "(or SAS_USER_ID, SAS_PASSWORD, SAS_TOTP_SECRET)."
            )

    def _fetch_via_alphatrade_sdk(self, symbol: str) -> Optional[RawMarketPayload]:
        """Use the optional `alphatrade` Python SDK if installed in the environment."""
        try:
            from alphatrade import AlphaTrade  # type: ignore
        except ImportError:
            return None

        if self.access_token:
            client = AlphaTrade(access_token=self.access_token)
        else:
            client = AlphaTrade(login_id=self.user_id, password=self.password, twofa=self.totp_secret)

        df = client.get_option_chain(Underlying=symbol, exchange="INDEX", expiry=0)
        if df is None or df.empty:
            raise RuntimeError(f"SAS AlphaTrade returned empty option chain for {symbol}")

        strikes: List[OptionStrikeData] = []
        spot_price = float(df.get("spot_price", [0.0])[0]) if "spot_price" in df.columns else 0.0
        for _, row in df.iterrows():
            strikes.append(
                OptionStrikeData(
                    strike=float(row.get("strike_price") or row.get("strike") or 0.0),
                    ce_oi=int(row.get("ce_oi") or 0),
                    ce_chg_oi=int(row.get("ce_chg_oi") or row.get("ce_oi_change") or 0),
                    ce_volume=int(row.get("ce_volume") or 0),
                    ce_iv=float(row.get("ce_iv") or 0.0),
                    ce_ltp=float(row.get("ce_ltp") or 0.0),
                    pe_oi=int(row.get("pe_oi") or 0),
                    pe_chg_oi=int(row.get("pe_chg_oi") or row.get("pe_oi_change") or 0),
                    pe_volume=int(row.get("pe_volume") or 0),
                    pe_iv=float(row.get("pe_iv") or 0.0),
                    pe_ltp=float(row.get("pe_ltp") or 0.0),
                )
            )
        strikes = [s for s in strikes if s.strike > 0]
        strikes.sort(key=lambda s: s.strike)

        vwap_val, vwap_series, prev_close = NSEFetcher(timeout=self.timeout)._fetch_yahoo_intraday(symbol)
        if spot_price <= 0 and vwap_series:
            spot_price = float(vwap_series[-1]["close"])

        return RawMarketPayload(
            symbol=symbol,
            timestamp_dt=datetime.now(IST),
            source=self.name,
            expiry_date="CURRENT",
            spot_price=spot_price,
            prev_close=prev_close or spot_price,
            vwap=round(vwap_val if vwap_val > 0 else spot_price, 2),
            vwap_source="yahoo_intraday" if vwap_val > 0 else "spot_anchor_fallback",
            strikes=strikes,
            india_vix=None,
            vwap_series=vwap_series,
        )

    def _fetch_via_rest(self, symbol: str) -> RawMarketPayload:
        """Query SAS Online / Stocko Alpha REST Option Chain endpoint with Bearer token."""
        if not self.access_token:
            raise RuntimeError(
                "SAS_ACCESS_TOKEN is required for direct REST mode when the `alphatrade` package is not installed."
            )
        headers = {
            "Authorization": f"Bearer {self.access_token}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        url = f"{self.base_url}/api/v1/marketdata/optionchain"
        resp = requests.get(
            url,
            headers=headers,
            params={"symbol": symbol, "exchange": "NFO"},
            timeout=self.timeout,
        )
        resp.raise_for_status()
        body: Dict[str, Any] = resp.json()
        data = body.get("data") or body
        spot_price = float(data.get("spot_price") or data.get("underlying_value") or 0.0)
        expiry = str(data.get("expiry") or data.get("expiryDate") or "CURRENT")

        rows = data.get("strikes") or data.get("option_chain") or []
        strikes: List[OptionStrikeData] = []
        for row in rows:
            ce = row.get("CE") or row.get("ce") or {}
            pe = row.get("PE") or row.get("pe") or {}
            strike_val = float(row.get("strike") or row.get("strikePrice") or 0.0)
            if strike_val <= 0:
                continue
            strikes.append(
                OptionStrikeData(
                    strike=strike_val,
                    ce_oi=int(ce.get("oi") or ce.get("openInterest") or 0),
                    ce_chg_oi=int(ce.get("chg_oi") or ce.get("changeinOpenInterest") or 0),
                    ce_volume=int(ce.get("volume") or 0),
                    ce_iv=float(ce.get("iv") or ce.get("impliedVolatility") or 0.0),
                    ce_ltp=float(ce.get("ltp") or ce.get("lastPrice") or 0.0),
                    pe_oi=int(pe.get("oi") or pe.get("openInterest") or 0),
                    pe_chg_oi=int(pe.get("chg_oi") or pe.get("changeinOpenInterest") or 0),
                    pe_volume=int(pe.get("volume") or 0),
                    pe_iv=float(pe.get("iv") or pe.get("impliedVolatility") or 0.0),
                    pe_ltp=float(pe.get("ltp") or pe.get("lastPrice") or 0.0),
                )
            )
        if not strikes:
            raise RuntimeError(f"SAS REST returned empty option chain for {symbol}")
        strikes.sort(key=lambda s: s.strike)

        vwap_val, vwap_series, prev_close = NSEFetcher(timeout=self.timeout)._fetch_yahoo_intraday(symbol)
        if spot_price <= 0 and vwap_series:
            spot_price = float(vwap_series[-1]["close"])

        return RawMarketPayload(
            symbol=symbol,
            timestamp_dt=datetime.now(IST),
            source=self.name,
            expiry_date=expiry,
            spot_price=spot_price,
            prev_close=prev_close or spot_price,
            vwap=round(vwap_val if vwap_val > 0 else spot_price, 2),
            vwap_source="yahoo_intraday" if vwap_val > 0 else "spot_anchor_fallback",
            strikes=strikes,
            india_vix=None,
            vwap_series=vwap_series,
        )

    def fetch(self, symbol: str) -> RawMarketPayload:
        symbol = symbol.upper()
        sdk_res = self._fetch_via_alphatrade_sdk(symbol)
        if sdk_res is not None:
            return sdk_res
        return self._fetch_via_rest(symbol)
