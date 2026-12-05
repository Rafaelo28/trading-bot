"""Marktdaten holen – kostenlos, live und ohne API-Schlüssel.

Quelle: der öffentliche Marktdaten-Spiegel von Binance (data-api.binance.vision).
Er liefert nur Kursdaten (kein Handel, kein Konto), braucht keine Anmeldung und
hat Historie bis ca. 2017. Kurse sind live, also auf die Sekunde aktuell.

Eine "Kerze" (Candle) fasst einen Zeitraum zusammen, z. B. eine Stunde:
  open  = erster Preis   high = höchster Preis
  low   = tiefster Preis close = letzter Preis    volume = gehandelte Menge
"""
from __future__ import annotations

import time
from pathlib import Path

import pandas as pd
import requests

BASE_URL = "https://data-api.binance.vision/api/v3"
CACHE_DIR = Path(__file__).resolve().parent.parent / "data" / "cache"

# Erlaubte Kerzen-Längen in Minuten
INTERVALS = {
    "1m": 1, "3m": 3, "5m": 5, "15m": 15, "30m": 30,
    "1h": 60, "2h": 120, "4h": 240, "6h": 360, "8h": 480, "12h": 720, "1d": 1440,
}

RAW_COLUMNS = ["open_time", "open", "high", "low", "close", "volume", "close_time"]

_session = requests.Session()
_session.headers["User-Agent"] = "paper-trading-bot/1.0"


class DataError(RuntimeError):
    """Marktdaten konnten nicht geladen werden."""


def interval_minutes(interval: str) -> int:
    if interval not in INTERVALS:
        raise ValueError(f"Unbekanntes Intervall '{interval}'. Erlaubt: {', '.join(INTERVALS)}")
    return INTERVALS[interval]


def interval_ms(interval: str) -> int:
    return interval_minutes(interval) * 60_000


def now_ms() -> int:
    return int(time.time() * 1000)


def _get(path: str, params: dict, retries: int = 4):
    """GET-Anfrage mit Wiederholung bei Netzwerkfehlern oder Überlastung."""
    last_error: Exception | None = None
    for attempt in range(retries):
        try:
            r = _session.get(f"{BASE_URL}{path}", params=params, timeout=15)
        except requests.RequestException as e:
            last_error = e
        else:
            if r.status_code == 200:
                return r.json()
            if r.status_code in (418, 429) or r.status_code >= 500:
                last_error = DataError(f"HTTP {r.status_code}")
            else:
                # z. B. falsches Symbol: Wiederholen bringt nichts
                try:
                    msg = r.json().get("msg", r.text)
                except ValueError:
                    msg = r.text
                raise DataError(f"Binance meldet: {msg} (HTTP {r.status_code})")
        if attempt < retries - 1:
            time.sleep(2 ** attempt)
    raise DataError(f"Marktdaten nicht erreichbar: {last_error}")


def _raw_frame(rows: list) -> pd.DataFrame:
    if not rows:
        return pd.DataFrame(columns=RAW_COLUMNS)
    df = pd.DataFrame([r[:7] for r in rows], columns=RAW_COLUMNS)
    df[["open_time", "close_time"]] = df[["open_time", "close_time"]].astype("int64")
    df[["open", "high", "low", "close", "volume"]] = df[["open", "high", "low", "close", "volume"]].astype(float)
    return df


def to_candles(raw: pd.DataFrame) -> pd.DataFrame:
    """Rohdaten -> Kerzen-Tabelle mit Zeitindex (UTC)."""
    df = raw[["open", "high", "low", "close", "volume"]].copy()
    df.index = pd.to_datetime(raw["open_time"].to_numpy(), unit="ms", utc=True).as_unit("ns")
    df.index.name = "time"
    return df


def fetch_raw(symbol: str, interval: str, start_ms: int, end_ms: int | None = None) -> pd.DataFrame:
    """Alle Kerzen ab start_ms holen (seitenweise, je 1000 Stück)."""
    step = interval_ms(interval)
    rows: list = []
    cursor = start_ms
    while True:
        params = {"symbol": symbol, "interval": interval, "startTime": cursor, "limit": 1000}
        if end_ms is not None:
            params["endTime"] = end_ms
        batch = _get("/klines", params)
        if not batch:
            break
        rows.extend(batch)
        cursor = batch[-1][0] + step
        if len(batch) < 1000 or (end_ms is not None and cursor > end_ms):
            break
    return _raw_frame(rows)


def load_history(symbol: str, interval: str, start: pd.Timestamp, use_cache: bool = True) -> pd.DataFrame:
    """Abgeschlossene Kerzen von `start` bis jetzt. Wird lokal zwischengespeichert,
    damit beim nächsten Mal nur die neuen Kerzen geladen werden müssen."""
    symbol = symbol.upper()
    step = interval_ms(interval)
    start_ms = int(pd.Timestamp(start).timestamp() * 1000)
    path = CACHE_DIR / f"{symbol}_{interval}.csv"

    frames = []
    cached = pd.read_csv(path) if (use_cache and path.exists()) else None
    if cached is not None and len(cached):
        first, last = int(cached.open_time.min()), int(cached.open_time.max())
        if start_ms < first:
            frames.append(fetch_raw(symbol, interval, start_ms, first - 1))
        frames.append(cached)
        frames.append(fetch_raw(symbol, interval, last + step))
    else:
        frames.append(fetch_raw(symbol, interval, start_ms))

    frames = [f for f in frames if len(f)]
    if not frames:
        raise DataError(f"Keine Kerzen für {symbol} ({interval}) gefunden.")
    raw = pd.concat(frames, ignore_index=True)
    raw = raw.drop_duplicates("open_time", keep="last").sort_values("open_time")
    raw = raw[raw.close_time < now_ms()]  # nur abgeschlossene Kerzen

    if use_cache:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        raw.to_csv(path, index=False)
    return to_candles(raw[raw.open_time >= start_ms])


def latest_candles(symbol: str, interval: str, count: int = 500) -> pd.DataFrame:
    """Die letzten `count` abgeschlossenen Kerzen (max. 999)."""
    count = max(2, min(int(count), 999))
    rows = _get("/klines", {"symbol": symbol.upper(), "interval": interval, "limit": count + 1})
    raw = _raw_frame(rows)
    raw = raw[raw.close_time < now_ms()]  # laufende Kerze weglassen
    return to_candles(raw.tail(count))


def current_price(symbol: str) -> float:
    """Aktueller Live-Preis."""
    return float(_get("/ticker/price", {"symbol": symbol.upper()})["price"])


def current_prices(symbols: list[str]) -> dict[str, float]:
    import json
    data = _get("/ticker/price", {"symbols": json.dumps([s.upper() for s in symbols], separators=(",", ":"))})
    return {d["symbol"]: float(d["price"]) for d in data}


def ticker_24h(symbol: str) -> dict:
    return _get("/ticker/24hr", {"symbol": symbol.upper()})
