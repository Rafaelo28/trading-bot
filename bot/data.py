"""Marktdaten holen – kostenlos, live und ohne API-Schlüssel.

Quelle: der öffentliche Marktdaten-Spiegel von Binance (data-api.binance.vision).
Er liefert nur Kursdaten (kein Handel, kein Konto), braucht keine Anmeldung und
hat Historie bis ca. 2017. Kurse sind live, also auf die Sekunde aktuell.

Aktien- und Gold-ETFs (Börse Xetra, in Euro) kommen kostenlos von Yahoo Finance.
Solche Symbole erkennt man am Punkt, z. B. "EUNL.DE" (MSCI World) oder "4GLD.DE"
(Xetra-Gold). Sie gibt es nur als Tageskerzen und nur zu Börsenzeiten handelbar.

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

# ---------- Yahoo Finance (Aktien-/Gold-ETFs) ----------
YAHOO_HOSTS = ("https://query1.finance.yahoo.com", "https://query2.finance.yahoo.com")
_yahoo = requests.Session()
_yahoo.headers["User-Agent"] = "Mozilla/5.0 (compatible; paper-trading-bot/1.0)"
_yahoo_meta: dict[str, tuple[float, dict]] = {}   # Symbol -> (Abrufzeit, Kopfdaten)
_yahoo_hist: dict[str, tuple[float, int, pd.DataFrame]] = {}  # Symbol -> (Abrufzeit, ab, Kerzen)

# Lesbare Namen für die Anzeige
NAMES = {"EUNL.DE": "MSCI World", "SXR8.DE": "S&P 500", "EXS1.DE": "DAX", "4GLD.DE": "Gold"}


def is_yahoo(symbol: str) -> bool:
    """Börsen-Werte von Yahoo haben einen Punkt im Symbol (z. B. EUNL.DE)."""
    return "." in symbol


class DataError(RuntimeError):
    """Marktdaten konnten nicht geladen werden."""


def _yahoo_chart(symbol: str, params: dict, retries: int = 4) -> dict:
    last: Exception | None = None
    for attempt in range(retries):
        host = YAHOO_HOSTS[attempt % len(YAHOO_HOSTS)]
        try:
            r = _yahoo.get(f"{host}/v8/finance/chart/{symbol}", params=params, timeout=20)
            if r.status_code == 404:
                raise DataError(f"Yahoo kennt das Symbol {symbol} nicht.")
            if r.status_code == 429:  # zu viele Abrufe: länger warten
                last = requests.RequestException("HTTP 429 (zu viele Abrufe)")
                time.sleep(5 * 2 ** attempt)
                continue
            if r.status_code in (500, 502, 503, 504):
                raise requests.RequestException(f"HTTP {r.status_code}")
            r.raise_for_status()
            res = r.json()["chart"]["result"]
            if not res:
                raise DataError(f"Keine Daten für {symbol}.")
            _yahoo_meta[symbol] = (time.time(), res[0]["meta"])
            return res[0]
        except DataError:
            raise
        except (requests.RequestException, ValueError, KeyError) as e:
            last = e
            time.sleep(1.5 * (attempt + 1))
    raise DataError(f"Yahoo nicht erreichbar für {symbol}: {last}")


def _yahoo_candles(symbol: str, start: pd.Timestamp | None = None, days: int | None = None) -> pd.DataFrame:
    """Tageskerzen, nur abgeschlossene Tage. Index = Handelstag um 0 Uhr UTC,
    damit sie zu den Krypto-Tageskerzen passen."""
    end = int(time.time()) + 86400
    begin = max(int(pd.Timestamp(start).timestamp()) if start is not None else end - (days or 400) * 86400, 0)
    cached = _yahoo_hist.get(symbol)
    if cached and time.time() - cached[0] < 600 and cached[1] <= begin:   # 10 Minuten wiederverwenden
        df = cached[2]
        return df[df.index >= pd.Timestamp(begin, unit="s", tz="UTC").normalize()]
    res = _yahoo_chart(symbol, {"period1": begin, "period2": end, "interval": "1d",
                                "includePrePost": "false", "events": "div,split"})
    q = res["indicators"]["quote"][0]
    tz = res["meta"].get("exchangeTimezoneName", "UTC")
    days_local = pd.to_datetime(res.get("timestamp", []), unit="s", utc=True).tz_convert(tz).normalize()
    idx = pd.DatetimeIndex(days_local.tz_localize(None)).tz_localize("UTC").as_unit("ns")
    df = pd.DataFrame({k: q[k] for k in ("open", "high", "low", "close", "volume")}, index=idx, dtype=float)
    df = df[~df.index.duplicated(keep="last")].dropna(subset=["open", "high", "low", "close"])
    # Den heutigen Tag nur, wenn die Börse heute schon geschlossen hat
    reg = res["meta"].get("currentTradingPeriod", {}).get("regular", {})
    now = time.time()
    today = pd.Timestamp.now(tz=tz).normalize().tz_localize(None).tz_localize("UTC")
    if len(df) and df.index[-1] >= today and not (reg and reg.get("start", 0) <= now and now >= reg.get("end", 0)):
        df = df.iloc[:-1]
    df = df.sort_index()
    _yahoo_hist[symbol] = (time.time(), begin, df)
    return df


def _yahoo_quote(symbol: str, max_age: float = 60.0) -> dict:
    cached = _yahoo_meta.get(symbol)
    if cached and time.time() - cached[0] < max_age:
        return cached[1]
    return _yahoo_chart(symbol, {"range": "1d", "interval": "1d"})["meta"]


def market_open(symbol: str) -> bool:
    """Kann man gerade handeln? Krypto immer, Börsen-ETFs nur zu Börsenzeiten."""
    if not is_yahoo(symbol):
        return True
    reg = _yahoo_quote(symbol).get("currentTradingPeriod", {}).get("regular", {})
    return bool(reg) and reg["start"] <= time.time() < reg["end"]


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
    if is_yahoo(symbol):
        if interval != "1d":
            raise ValueError(f"{symbol}: Börsen-Werte gibt es nur als Tageskerzen (1d).")
        path = CACHE_DIR / f"{symbol}_1d.csv"
        start = pd.Timestamp(start)
        if use_cache and path.exists() and time.time() - path.stat().st_mtime < 6 * 3600:
            df = pd.read_csv(path, index_col=0)
            df.index = pd.to_datetime(df.index, utc=True).as_unit("ns")
        else:  # immer die ganze Geschichte holen, dann passt der Zwischenspeicher für jeden Start
            df = _yahoo_candles(symbol, start=pd.Timestamp("1990-01-01", tz="UTC"))
            if use_cache:
                CACHE_DIR.mkdir(parents=True, exist_ok=True)
                df.to_csv(path)
        return df[df.index >= start]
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
    if is_yahoo(symbol):
        if interval != "1d":
            raise ValueError(f"{symbol}: Börsen-Werte gibt es nur als Tageskerzen (1d).")
        return _yahoo_candles(symbol.upper(), days=int(count * 1.5) + 30).tail(count)
    rows = _get("/klines", {"symbol": symbol.upper(), "interval": interval, "limit": count + 1})
    raw = _raw_frame(rows)
    raw = raw[raw.close_time < now_ms()]  # laufende Kerze weglassen
    return to_candles(raw.tail(count))


def current_price(symbol: str) -> float:
    """Aktueller Live-Preis (bei Börsen-ETFs außerhalb der Handelszeit der letzte Kurs)."""
    if is_yahoo(symbol):
        return float(_yahoo_quote(symbol.upper())["regularMarketPrice"])
    return float(_get("/ticker/price", {"symbol": symbol.upper()})["price"])


def current_prices(symbols: list[str]) -> dict[str, float]:
    import json
    symbols = [s.upper() for s in symbols]
    out = {s: current_price(s) for s in symbols if is_yahoo(s)}
    crypto = [s for s in symbols if not is_yahoo(s)]
    if crypto:
        data = _get("/ticker/price", {"symbols": json.dumps(crypto, separators=(",", ":"))})
        out.update({d["symbol"]: float(d["price"]) for d in data})
    return out


def ticker_24h(symbol: str) -> dict:
    return _get("/ticker/24hr", {"symbol": symbol.upper()})
