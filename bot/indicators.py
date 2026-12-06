"""Technische Indikatoren – kleine Formeln, die aus vergangenen Kursen
eine Kennzahl machen. Alle Funktionen schauen nur in die Vergangenheit
(kein Blick in die Zukunft), sonst wäre jeder Backtest geschummelt."""
from __future__ import annotations

import numpy as np
import pandas as pd


def sma(series: pd.Series, n: int) -> pd.Series:
    """Gleitender Durchschnitt der letzten n Werte (Simple Moving Average)."""
    return series.rolling(n, min_periods=n).mean()


def ema(series: pd.Series, n: int) -> pd.Series:
    """Exponentieller Durchschnitt: neuere Werte zählen mehr."""
    return series.ewm(span=n, adjust=False, min_periods=n).mean()


def rsi(close: pd.Series, n: int = 14) -> pd.Series:
    """Relative Strength Index (0–100).
    Unter 30 gilt ein Kurs oft als "überverkauft" (stark gefallen),
    über 70 als "überkauft" (stark gestiegen)."""
    delta = close.diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)
    avg_gain = gain.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    avg_loss = loss.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    out = 100 - 100 / (1 + avg_gain / avg_loss)
    out[(avg_loss == 0) & avg_gain.notna()] = 100.0
    return out


def bollinger(close: pd.Series, n: int = 20, k: float = 2.0):
    """Bollinger-Bänder: Durchschnitt ± k Standardabweichungen."""
    mid = sma(close, n)
    std = close.rolling(n, min_periods=n).std()
    return mid, mid + k * std, mid - k * std


def highest(high: pd.Series, n: int) -> pd.Series:
    """Höchster Wert der n Kerzen VOR der aktuellen."""
    return high.rolling(n, min_periods=n).max().shift(1)


def lowest(low: pd.Series, n: int) -> pd.Series:
    """Tiefster Wert der n Kerzen VOR der aktuellen."""
    return low.rolling(n, min_periods=n).min().shift(1)


def atr(df: pd.DataFrame, n: int = 14) -> pd.Series:
    """Average True Range: wie stark schwankt der Kurs typischerweise pro Kerze."""
    prev_close = df["close"].shift(1)
    tr = pd.concat([
        df["high"] - df["low"],
        (df["high"] - prev_close).abs(),
        (df["low"] - prev_close).abs(),
    ], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()


def volatility(close: pd.Series, n: int = 30) -> pd.Series:
    """Schwankung pro Jahr (annualisierte Volatilität) aus den letzten n Kerzen.
    0.5 heißt: Der Kurs schwankt typischerweise um ±50 % im Jahr.
    Bitcoin liegt meist zwischen 0.4 und 0.8, Aktien-Indizes um 0.15."""
    step_seconds = float(np.median(np.diff(close.index.asi8))) / 1e9 if len(close) > 1 else 86400.0
    per_year = 365 * 86400 / step_seconds
    returns = np.log(close).diff()
    return returns.rolling(n, min_periods=n).std() * np.sqrt(per_year)
