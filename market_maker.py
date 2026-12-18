"""Illustrative JSE market data and liquidity / market-making calculations.

All data in this module is deterministic mock data for demonstration purposes.
It is not live exchange data and should not be used to make trading decisions.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import re
from typing import Any, Mapping

import numpy as np
import pandas as pd
import requests
import streamlit as st
from bs4 import BeautifulSoup


DEFAULT_POSITION_JMD = 10_000_000
MAX_DAILY_PARTICIPATION = 0.20
SIMULATED_DAILY_PARTICIPATION = 0.05
INSTITUTIONAL_FEE_RATE = 0.0035


# Prices, capitalization, and trading volumes are plausible demo values only.
# Monetary values (including market_cap) are denominated in Jamaican dollars.
_STOCKS = [
    {
        "ticker": "NCBFG",
        "company_name": "NCB Financial Group Limited",
        "last_price": 42.50,
        "bid_price": 42.30,
        "ask_price": 42.70,
        "daily_volume": 1_250_000,
        "market_cap": 112_000_000_000,
    },
    {
        "ticker": "SJ",
        "company_name": "Sterling Investments Limited",
        "last_price": 3.65,
        "bid_price": 3.60,
        "ask_price": 3.70,
        "daily_volume": 420_000,
        "market_cap": 4_100_000_000,
    },
    {
        "ticker": "GK",
        "company_name": "GraceKennedy Limited",
        "last_price": 73.00,
        "bid_price": 72.60,
        "ask_price": 73.40,
        "daily_volume": 185_000,
        "market_cap": 71_000_000_000,
    },
    {
        "ticker": "WISYNCO",
        "company_name": "Wisynco Group Limited",
        "last_price": 21.80,
        "bid_price": 21.60,
        "ask_price": 22.00,
        "daily_volume": 310_000,
        "market_cap": 48_000_000_000,
    },
    {
        "ticker": "PJAM",
        "company_name": "PanJam Investment Limited",
        "last_price": 48.20,
        "bid_price": 47.80,
        "ask_price": 48.60,
        "daily_volume": 95_000,
        "market_cap": 32_000_000_000,
    },
    {
        "ticker": "BIL",
        "company_name": "Barita Investments Limited",
        "last_price": 78.50,
        "bid_price": 77.80,
        "ask_price": 79.20,
        "daily_volume": 62_000,
        "market_cap": 30_000_000_000,
    },
    {
        "ticker": "JMMBGL",
        "company_name": "JMMB Group Limited",
        "last_price": 25.40,
        "bid_price": 25.20,
        "ask_price": 25.60,
        "daily_volume": 510_000,
        "market_cap": 31_000_000_000,
    },
    {
        "ticker": "KW",
        "company_name": "Kingston Wharves Limited",
        "last_price": 33.60,
        "bid_price": 33.30,
        "ask_price": 33.90,
        "daily_volume": 145_000,
        "market_cap": 38_000_000_000,
    },
    {
        "ticker": "SEP",
        "company_name": "Seprod Limited",
        "last_price": 75.00,
        "bid_price": 74.50,
        "ask_price": 75.50,
        "daily_volume": 82_000,
        "market_cap": 44_000_000_000,
    },
    {
        "ticker": "WIG",
        "company_name": "Wigton Energy Limited",
        "last_price": 0.95,
        "bid_price": 0.94,
        "ask_price": 0.96,
        "daily_volume": 2_800_000,
        "market_cap": 16_000_000_000,
    },
]

JSE_QUOTES_URL = "https://www.jamstockex.com/trading/trade-quotes/"
_COMPANY_NAMES = {stock["ticker"]: stock["company_name"] for stock in _STOCKS}


def _jse_market_is_open(now: datetime | None = None) -> bool:
    """Return whether the current Jamaica time falls in the weekday session."""
    jamaica_timezone = timezone(timedelta(hours=-5))
    local_now = now or datetime.now(jamaica_timezone)
    if local_now.tzinfo is None:
        local_now = local_now.replace(tzinfo=jamaica_timezone)
    else:
        local_now = local_now.astimezone(jamaica_timezone)
    return local_now.weekday() < 5 and (9, 0) <= (local_now.hour, local_now.minute) < (13, 0)


def _normalize_header(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", value.casefold()).strip()


def _find_column(headers: list[str], aliases: tuple[str, ...]) -> int | None:
    normalized = [_normalize_header(header) for header in headers]
    normalized_aliases = [_normalize_header(alias) for alias in aliases]
    for alias in normalized_aliases:
        if alias in normalized:
            return normalized.index(alias)
    for index, header in enumerate(normalized):
        if any(alias in header for alias in normalized_aliases):
            return index
    return None


def _parse_market_number(value: str) -> float | None:
    """Convert formatted JSE values to numbers; blanks and dash markers are missing."""
    text = value.strip()
    if not text or text in {"-", "–", "—", "−"}:
        return None
    cleaned = re.sub(r"[^0-9.\-]", "", text.replace(",", ""))
    if not cleaned or cleaned in {"-", ".", "-."}:
        return None
    try:
        return float(cleaned)
    except ValueError:
        return None


def _parse_jse_market_tables(html: str) -> pd.DataFrame:
    """Extract quote rows from tables containing the expected market columns."""
    soup = BeautifulSoup(html, "lxml")
    rows_by_ticker: dict[str, dict[str, Any]] = {}
    required_aliases = {
        "ticker": ("symbol", "ticker", "stock symbol", "security"),
        "last_price": ("last traded price", "last price", "last traded", "last"),
        "bid_price": ("bid price", "bid"),
        "ask_price": ("ask price", "ask", "offer price", "offer"),
        "daily_volume": ("daily volume", "volume traded", "traded volume", "volume"),
    }

    for table in soup.find_all("table"):
        table_rows = table.find_all("tr")
        header_row = next(
            (row for row in table_rows if row.find_all("th")),
            table_rows[0] if table_rows else None,
        )
        if header_row is None:
            continue
        header_cells = header_row.find_all(["th", "td"], recursive=False)
        headers = [cell.get_text(" ", strip=True) for cell in header_cells]
        columns = {
            field: _find_column(headers, aliases)
            for field, aliases in required_aliases.items()
        }
        if any(index is None for index in columns.values()):
            continue

        for row in table_rows:
            if row is header_row:
                continue
            cells = row.find_all("td", recursive=False)
            if not cells or max(columns.values()) >= len(cells):
                continue
            values = [cell.get_text(" ", strip=True) for cell in cells]
            ticker = re.sub(r"\s+", "", values[columns["ticker"]]).upper()
            last_price = _parse_market_number(values[columns["last_price"]])
            volume = _parse_market_number(values[columns["daily_volume"]])
            if not ticker or last_price is None or last_price <= 0:
                continue

            bid = _parse_market_number(values[columns["bid_price"]])
            ask = _parse_market_number(values[columns["ask_price"]])
            if bid is None or ask is None or bid <= 0 or ask < bid:
                bid = ask = None
            rows_by_ticker[ticker] = {
                "ticker": ticker,
                "company_name": _COMPANY_NAMES.get(ticker, ticker),
                "last_price": last_price,
                "bid_price": bid if bid is not None else np.nan,
                "ask_price": ask if ask is not None else np.nan,
                "daily_volume": max(0, int(volume or 0)),
                "market_cap": np.nan,
            }

    if not rows_by_ticker:
        raise ValueError("No compatible JSE market summary table was found.")

    stocks = pd.DataFrame(rows_by_ticker.values())
    # Keep a manageable, active universe across Main and Junior Market tables.
    stocks = stocks.sort_values("daily_volume", ascending=False).head(25)
    stocks = stocks.reset_index(drop=True)
    if stocks["daily_volume"].sum() <= 0:
        raise ValueError("The market summary contains no active daily trading volume.")
    return stocks


def get_stock_data() -> pd.DataFrame:
    """Return a fresh DataFrame with the ten mock daily stock snapshots."""
    return pd.DataFrame(_STOCKS).copy()


@st.cache_data(ttl=3600, show_spinner=False)
def _fetch_jse_data_for_session(
    market_is_open: bool,
) -> tuple[pd.DataFrame, str]:
    """Cached fetch keyed by session state so live values expire at market close."""
    if not market_is_open:
        fallback = get_stock_data()
        fallback.attrs["fallback_reason"] = "Outside the configured JSE trading session."
        return fallback, "SIMULATED FALLBACK DATA"

    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
        ),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
    }
    try:
        response = requests.get(JSE_QUOTES_URL, headers=headers, timeout=15)
        response.raise_for_status()
        stocks = _parse_jse_market_tables(response.text)
        return stocks, "LIVE JSE DATA"
    except (
        requests.RequestException,
        ValueError,
        TypeError,
        KeyError,
        IndexError,
    ) as error:
        fallback = get_stock_data()
        fallback.attrs["fallback_reason"] = str(error) or "The JSE market data could not be parsed."
        return fallback, "SIMULATED FALLBACK DATA"


def fetch_live_jse_data() -> tuple[pd.DataFrame, str]:
    """Fetch up to 25 active listings or return sample data with an explicit status.

    The source is checked only during the weekday 9:00 a.m.–1:00 p.m. Jamaica
    session. A missing bid or ask remains unavailable (NaN), rather than being
    presented as a real quote.
    """
    return _fetch_jse_data_for_session(_jse_market_is_open())


def clear_jse_market_data_cache() -> None:
    """Clear the cached JSE fetch when the user requests a manual refresh."""
    _fetch_jse_data_for_session.clear()


def get_intraday_samples() -> pd.DataFrame:
    """Build deterministic, illustrative intraday prices for each mock stock."""
    observations = 13
    session_start = datetime(2026, 12, 17, 9, 0)
    elapsed_minutes = np.linspace(0, 360, observations, dtype=int)
    rows: list[dict[str, Any]] = []

    for stock_index, stock in enumerate(_STOCKS):
        baseline = (stock["bid_price"] + stock["ask_price"]) / 2
        # A local seeded generator keeps each ticker's sample repeatable.
        rng = np.random.default_rng(seed=stock_index + 1701)
        returns = rng.normal(loc=0.0, scale=0.0015, size=observations)
        price_path = baseline * (1 + returns).cumprod()
        price_path[0] = baseline

        for minute, price in zip(elapsed_minutes, price_path):
            rows.append(
                {
                    "ticker": stock["ticker"],
                    "time": session_start + timedelta(minutes=int(minute)),
                    "price_jmd": round(float(price), 4),
                }
            )

    return pd.DataFrame(rows)


def _value(stock: Mapping[str, Any] | pd.Series, key: str) -> float:
    """Read a numeric stock field and reject missing or invalid values."""
    try:
        value = float(stock[key])
    except (KeyError, TypeError, ValueError) as error:
        raise ValueError(f"Stock data must contain a numeric {key!r} field.") from error
    if not np.isfinite(value):
        raise ValueError(f"Stock field {key!r} must be finite.")
    return value


def calculate_liquidity_metrics(
    stock: Mapping[str, Any] | pd.Series,
    position_jmd: float = DEFAULT_POSITION_JMD,
    participation_rate: float = MAX_DAILY_PARTICIPATION,
) -> dict[str, float | str]:
    """Calculate quoted spread, traded value, exit time, and a liquidity grade.

    Grades use both quoted spread and daily traded value: A (tight/high value),
    B (good), C (moderate), D (thin), and F (very wide or low traded value).
    """
    try:
        bid = float(stock["bid_price"])
        ask = float(stock["ask_price"])
    except (KeyError, TypeError, ValueError) as error:
        raise ValueError("Stock data must contain numeric bid_price and ask_price fields.") from error
    last_price = _value(stock, "last_price")
    daily_volume = _value(stock, "daily_volume")
    if not np.isfinite(bid) or not np.isfinite(ask):
        bid = ask = float("nan")
    if last_price <= 0 or daily_volume < 0:
        raise ValueError("Last price must be positive and daily volume cannot be negative.")
    quotes_available = np.isfinite(bid) and np.isfinite(ask) and bid > 0 and ask > 0
    if quotes_available and ask < bid:
        raise ValueError("ask_price cannot be less than bid_price.")
    if not np.isfinite(position_jmd) or position_jmd <= 0:
        raise ValueError("position_jmd must be greater than zero.")
    if not np.isfinite(participation_rate) or not 0 < participation_rate <= 1:
        raise ValueError("participation_rate must be greater than zero and at most one.")

    spread_pct = ((ask - bid) / ask) * 100 if quotes_available else float("nan")
    daily_dollar_volume = last_price * daily_volume
    executable_daily_value = daily_dollar_volume * participation_rate
    days_to_exit = (
        position_jmd / executable_daily_value
        if executable_daily_value > 0
        else float("inf")
    )

    if not quotes_available:
        grade = "F"
    elif spread_pct <= 0.50 and daily_dollar_volume >= 20_000_000:
        grade = "A"
    elif spread_pct <= 1.00 and daily_dollar_volume >= 10_000_000:
        grade = "B"
    elif spread_pct <= 2.00 and daily_dollar_volume >= 5_000_000:
        grade = "C"
    elif spread_pct <= 4.00 and daily_dollar_volume >= 1_000_000:
        grade = "D"
    else:
        grade = "F"

    return {
        "bid_ask_spread_pct": spread_pct,
        "daily_dollar_volume": daily_dollar_volume,
        "days_to_exit": days_to_exit,
        "liquidity_grade": grade,
    }


def build_liquidity_scorecard(
    position_jmd: float = DEFAULT_POSITION_JMD,
    participation_rate: float = MAX_DAILY_PARTICIPATION,
    *,
    stocks: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """Return supplied or sample daily snapshots with calculated metrics."""
    stocks = get_stock_data() if stocks is None else stocks.copy()
    metrics = [
        calculate_liquidity_metrics(
            stock,
            position_jmd=position_jmd,
            participation_rate=participation_rate,
        )
        for _, stock in stocks.iterrows()
    ]
    return pd.concat([stocks, pd.DataFrame(metrics)], axis=1)


def simulate_market_maker_quotes(
    mid_price: float,
    current_inventory: float,
    target_spread_pct: float,
    risk_aversion: float = 0.75,
    inventory_limit: float = 50_000,
    daily_volume: float = 0,
    daily_participation: float = SIMULATED_DAILY_PARTICIPATION,
    fee_rate: float = INSTITUTIONAL_FEE_RATE,
) -> dict[str, float]:
    """Estimate inventory-skewed quotes and fee-adjusted spread capture.

    The reservation price moves against the inventory position. Its shift is
    capped at half the target spread so the bid and ask remain ordered.
    """
    inputs = {
        "mid_price": mid_price,
        "current_inventory": current_inventory,
        "target_spread_pct": target_spread_pct,
        "risk_aversion": risk_aversion,
        "inventory_limit": inventory_limit,
        "daily_volume": daily_volume,
        "daily_participation": daily_participation,
        "fee_rate": fee_rate,
    }
    if any(not np.isfinite(value) for value in inputs.values()):
        raise ValueError("Simulation inputs must all be finite numbers.")
    if mid_price <= 0 or target_spread_pct <= 0 or inventory_limit <= 0:
        raise ValueError("Price, target spread, and inventory limit must be positive.")
    if risk_aversion < 0 or daily_volume < 0:
        raise ValueError("Risk aversion and daily volume cannot be negative.")
    if not 0 <= daily_participation <= 1:
        raise ValueError("daily_participation must be between zero and one.")
    if not 0 <= fee_rate < 1:
        raise ValueError("fee_rate must be at least zero and less than one.")

    target_width = mid_price * target_spread_pct / 100
    half_spread = target_width / 2
    inventory_ratio = float(np.clip(current_inventory / inventory_limit, -1, 1))
    raw_skew = -risk_aversion * inventory_ratio * half_spread
    inventory_skew = float(np.clip(raw_skew, -half_spread, half_spread))
    reservation_price = mid_price + inventory_skew
    bid_quote = reservation_price - half_spread
    ask_quote = reservation_price + half_spread

    round_trip_fee_per_share = fee_rate * (bid_quote + ask_quote)
    net_capture_per_share = target_width - round_trip_fee_per_share
    estimated_net_profit = 1_000 * net_capture_per_share
    projected_daily_shares = daily_volume * daily_participation

    return {
        "bid_quote": bid_quote,
        "ask_quote": ask_quote,
        "inventory_skew_jmd": inventory_skew,
        "estimated_net_profit_jmd": estimated_net_profit,
        "projected_daily_shares": projected_daily_shares,
        "projected_daily_gross_capture_jmd": projected_daily_shares * target_width,
        "projected_daily_net_capture_jmd": projected_daily_shares
        * net_capture_per_share,
    }