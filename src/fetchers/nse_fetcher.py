"""Live NSE Option Chain & Yahoo Finance intraday VWAP fetcher."""

from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple
import pytz
import requests

from src.config import SYMBOLS
from src.fetchers.base import BaseFetcher, RawMarketPayload
from src.models import OptionStrikeData

IST = pytz.timezone("Asia/Kolkata")

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://www.nseindia.com/option-chain",
}


def parse_nse_option_chain_json(
    payload: Dict[str, Any],
    expiry_override: Optional[str] = None,
) -> Tuple[float, str, List[OptionStrikeData]]:
    """Parse NSE option-chain JSON into (spot_price, expiry_date, OptionStrikeData list)."""
    records = payload.get("records", {})
    expiry_dates = records.get("expiryDates") or []
    target_expiry = expiry_override or (expiry_dates[0] if expiry_dates else "CURRENT")
    spot_price = float(records.get("underlyingValue") or 0.0)

    raw_rows = records.get("data") or []
    strikes: List[OptionStrikeData] = []
    for row in raw_rows:
        if target_expiry != "CURRENT" and row.get("expiryDate") != target_expiry:
            continue
        strike_val = float(row.get("strikePrice") or 0.0)
        if strike_val <= 0:
            continue
        ce = row.get("CE") or {}
        pe = row.get("PE") or {}
        if spot_price <= 0:
            spot_price = float(ce.get("underlyingValue") or pe.get("underlyingValue") or 0.0)

        strikes.append(
            OptionStrikeData(
                strike=strike_val,
                ce_oi=int(ce.get("openInterest") or 0),
                ce_chg_oi=int(ce.get("changeinOpenInterest") or 0),
                ce_volume=int(ce.get("totalTradedVolume") or 0),
                ce_iv=float(ce.get("impliedVolatility") or 0.0),
                ce_ltp=float(ce.get("lastPrice") or 0.0),
                ce_net_chg=float(ce.get("change") or 0.0),
                pe_oi=int(pe.get("openInterest") or 0),
                pe_chg_oi=int(pe.get("changeinOpenInterest") or 0),
                pe_volume=int(pe.get("totalTradedVolume") or 0),
                pe_iv=float(pe.get("impliedVolatility") or 0.0),
                pe_ltp=float(pe.get("lastPrice") or 0.0),
                pe_net_chg=float(pe.get("change") or 0.0),
            )
        )

    strikes.sort(key=lambda s: s.strike)
    return spot_price, target_expiry, strikes


def compute_intraday_vwap_from_bars(
    bars: List[Dict[str, Any]],
) -> Tuple[float, List[Dict[str, Any]], str]:
    """Compute cumulative intraday VWAP (or TWAP proxy if volume is 0) from OHLCV bars."""
    if not bars:
        return 0.0, [], "unavailable"

    has_volume = any((b.get("volume") or 0) > 0 for b in bars)
    cum_pv = 0.0
    cum_vol = 0.0
    series: List[Dict[str, Any]] = []

    for idx, bar in enumerate(bars, start=1):
        high = float(bar["high"])
        low = float(bar["low"])
        close = float(bar["close"])
        typical = (high + low + close) / 3.0
        vol = float(bar.get("volume") or 0.0)
        if has_volume:
            weight = max(vol, 0.0)
            cum_pv += typical * weight
            cum_vol += weight
            vwap_val = (cum_pv / cum_vol) if cum_vol > 0 else typical
        else:
            cum_pv += typical
            vwap_val = cum_pv / idx

        series.append(
            {
                "time_ist": bar["time_ist"],
                "close": round(close, 2),
                "vwap": round(vwap_val, 2),
                "volume": int(vol),
            }
        )

    latest_vwap = series[-1]["vwap"] if series else 0.0
    vwap_mode = "intraday_vwap" if has_volume else "intraday_twap_proxy"
    return latest_vwap, series, vwap_mode


class NSEFetcher(BaseFetcher):
    """Fetch live NSE Option Chain, India VIX, and intraday VWAP."""

    name = "nse_live"

    def __init__(self, timeout: int = 12):
        self.timeout = timeout
        self.session = requests.Session()
        self.session.headers.update(DEFAULT_HEADERS)
        self._warmed = False

    def _warm_cookies(self) -> None:
        if self._warmed:
            return
        self.session.get("https://www.nseindia.com", timeout=self.timeout)
        self.session.get("https://www.nseindia.com/option-chain", timeout=self.timeout)
        self._warmed = True

    def _fetch_nse_chain(self, symbol: str) -> Dict[str, Any]:
        self._warm_cookies()
        url = f"https://www.nseindia.com/api/option-chain-indices?symbol={symbol}"
        resp = self.session.get(url, timeout=self.timeout)
        if resp.status_code in (401, 403):
            self._warmed = False
            self._warm_cookies()
            resp = self.session.get(url, timeout=self.timeout)
        resp.raise_for_status()
        return resp.json()

    def _fetch_all_indices(self, symbol: str) -> Tuple[Optional[float], Optional[float]]:
        """Return (prev_close, india_vix) from NSE allIndices when available."""
        try:
            resp = self.session.get("https://www.nseindia.com/api/allIndices", timeout=self.timeout)
            resp.raise_for_status()
            items = resp.json().get("data", [])
            sym_name = SYMBOLS.get(symbol, SYMBOLS["NIFTY"]).display_name
            prev_close = None
            vix = None
            for item in items:
                idx_name = str(item.get("index") or "").upper()
                if idx_name == sym_name.upper():
                    prev_close = float(item.get("previousClose") or 0.0) or None
                elif idx_name == "INDIA VIX":
                    vix = float(item.get("last") or 0.0) or None
            return prev_close, vix
        except Exception:
            return None, None

    def _fetch_yahoo_intraday(self, symbol: str) -> Tuple[float, List[Dict[str, Any]], Optional[float]]:
        """Fetch 5-min intraday bars for VWAP and previous close from Yahoo Finance."""
        sym_meta = SYMBOLS.get(symbol, SYMBOLS["NIFTY"])
        bars: List[Dict[str, Any]] = []
        prev_close: Optional[float] = None
        vwap_val = 0.0
        vwap_source = "unavailable"

        for ticker in (sym_meta.yahoo_ticker, sym_meta.futures_proxy_ticker):
            try:
                url = (
                    f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}"
                    "?interval=5m&range=1d"
                )
                resp = requests.get(
                    url,
                    headers={"User-Agent": DEFAULT_HEADERS["User-Agent"]},
                    timeout=self.timeout,
                )
                resp.raise_for_status()
                result = resp.json()["chart"]["result"][0]
                meta = result.get("meta", {})
                if prev_close is None and ticker == sym_meta.yahoo_ticker:
                    prev_close = float(meta.get("chartPreviousClose") or meta.get("previousClose") or 0.0) or None

                timestamps = result.get("timestamp") or []
                quote = (result.get("indicators", {}).get("quote") or [{}])[0]
                highs = quote.get("high") or []
                lows = quote.get("low") or []
                closes = quote.get("close") or []
                volumes = quote.get("volume") or []

                candidate_bars: List[Dict[str, Any]] = []
                for ts, h, l, c, v in zip(timestamps, highs, lows, closes, volumes):
                    if h is None or l is None or c is None:
                        continue
                    dt_ist = datetime.fromtimestamp(ts, tz=pytz.UTC).astimezone(IST)
                    candidate_bars.append(
                        {
                            "time_ist": dt_ist.strftime("%H:%M"),
                            "high": float(h),
                            "low": float(l),
                            "close": float(c),
                            "volume": int(v or 0),
                        }
                    )

                if candidate_bars:
                    vwap_val, bars, vwap_source = compute_intraday_vwap_from_bars(candidate_bars)
                    if vwap_source == "intraday_vwap":
                        # If proxy ETF was used for volume weighting, rescale VWAP to index spot level
                        if ticker == sym_meta.futures_proxy_ticker and bars and prev_close:
                            break
                        if ticker == sym_meta.yahoo_ticker:
                            break
            except Exception:
                continue

        return vwap_val, bars, prev_close

    def fetch(self, symbol: str) -> RawMarketPayload:
        symbol = symbol.upper()
        chain_json = self._fetch_nse_chain(symbol)
        spot_price, expiry_date, strikes = parse_nse_option_chain_json(chain_json)
        if not strikes or spot_price <= 0:
            raise RuntimeError(f"NSE returned empty option chain for {symbol}")

        nse_prev_close, india_vix = self._fetch_all_indices(symbol)
        vwap_val, vwap_series, yahoo_prev_close = self._fetch_yahoo_intraday(symbol)

        prev_close = nse_prev_close or yahoo_prev_close or spot_price
        if vwap_val <= 0:
            # Fallback to option-chain ATM mid-anchored spot if intraday bars unavailable
            vwap_val = spot_price
            vwap_source = "spot_anchor_fallback"
        else:
            # If proxy ETF scale differs widely from index spot, rebase ratio onto spot
            if vwap_series and abs(vwap_val - spot_price) / max(spot_price, 1.0) > 0.2:
                latest_proxy = vwap_series[-1]["close"]
                ratio = spot_price / max(latest_proxy, 1e-6)
                vwap_val = vwap_val * ratio
                for pt in vwap_series:
                    pt["close"] = round(pt["close"] * ratio, 2)
                    pt["vwap"] = round(pt["vwap"] * ratio, 2)
                vwap_source = "etf_volume_vwap_scaled"
            else:
                vwap_source = "yahoo_intraday"

        return RawMarketPayload(
            symbol=symbol,
            timestamp_dt=datetime.now(IST),
            source=self.name,
            expiry_date=expiry_date,
            spot_price=spot_price,
            prev_close=prev_close,
            vwap=round(vwap_val, 2),
            vwap_source=vwap_source,
            strikes=strikes,
            india_vix=india_vix,
            vwap_series=vwap_series,
        )
