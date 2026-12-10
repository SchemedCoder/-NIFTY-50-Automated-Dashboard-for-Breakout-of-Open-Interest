"""Base fetcher contract and shared market payload dataclass."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional

from src.models import OptionStrikeData


@dataclass
class RawMarketPayload:
    """Normalized market & option-chain payload before strategy evaluation."""

    symbol: str
    timestamp_dt: datetime
    source: str
    expiry_date: str
    spot_price: float
    prev_close: float
    vwap: float
    vwap_source: str
    strikes: List[OptionStrikeData]
    india_vix: Optional[float] = None
    vwap_series: List[Dict[str, Any]] = field(default_factory=list)


class BaseFetcher(ABC):
    """Abstract base class for live and simulated market data fetchers."""

    name: str = "base"

    @abstractmethod
    def fetch(self, symbol: str) -> RawMarketPayload:
        """Fetch the latest market payload for the requested symbol."""
        raise NotImplementedError
