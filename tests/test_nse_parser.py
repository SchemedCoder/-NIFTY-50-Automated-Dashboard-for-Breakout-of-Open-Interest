"""Tests for NSE option chain JSON parsing and intraday VWAP computation."""

from src.fetchers.nse_fetcher import compute_intraday_vwap_from_bars, parse_nse_option_chain_json


def test_parse_nse_option_chain_filters_nearest_expiry():
    payload = {
        "records": {
            "expiryDates": ["10-Dec-2026", "17-Dec-2026"],
            "underlyingValue": 24265.5,
            "data": [
                {
                    "strikePrice": 24250,
                    "expiryDate": "10-Dec-2026",
                    "CE": {"openInterest": 150000, "changeinOpenInterest": 25000, "lastPrice": 135.5, "impliedVolatility": 13.1},
                    "PE": {"openInterest": 220000, "changeinOpenInterest": 60000, "lastPrice": 120.2, "impliedVolatility": 13.8},
                },
                {
                    "strikePrice": 24250,
                    "expiryDate": "17-Dec-2026",
                    "CE": {"openInterest": 999999, "changeinOpenInterest": 99999, "lastPrice": 250.0},
                    "PE": {"openInterest": 999999, "changeinOpenInterest": 99999, "lastPrice": 240.0},
                },
            ],
        }
    }
    spot, expiry, strikes = parse_nse_option_chain_json(payload)
    assert spot == 24265.5
    assert expiry == "10-Dec-2026"
    assert len(strikes) == 1
    assert strikes[0].ce_oi == 150000
    assert strikes[0].pe_chg_oi == 60000


def test_compute_intraday_vwap_with_volume_and_zero_volume_fallback():
    bars_vol = [
        {"time_ist": "09:15", "high": 105, "low": 95, "close": 100, "volume": 100},
        {"time_ist": "09:20", "high": 115, "low": 105, "close": 110, "volume": 300},
    ]
    vwap, series, mode = compute_intraday_vwap_from_bars(bars_vol)
    assert mode == "intraday_vwap"
    assert len(series) == 2
    assert vwap == 107.5  # (100*100 + 110*300) / 400

    bars_novol = [
        {"time_ist": "09:15", "high": 100, "low": 100, "close": 100, "volume": 0},
        {"time_ist": "09:20", "high": 110, "low": 110, "close": 110, "volume": 0},
    ]
    twap, _, twap_mode = compute_intraday_vwap_from_bars(bars_novol)
    assert twap_mode == "intraday_twap_proxy"
    assert twap == 105.0
