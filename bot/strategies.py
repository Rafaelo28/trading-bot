"""Handelsstrategien.

Jede Strategie schaut sich die Kerzen an und sagt für jede Kerze:
  1.0 = "Ich will investiert sein"   0.0 = "Ich will nur Bargeld halten"
Der Bot setzt das dann um. Gehandelt wird nur "long" (kaufen und später
verkaufen), keine Leerverkäufe und kein Hebel – also kein Totalverlust
durch Kredit.
"""
from __future__ import annotations

from itertools import product

import pandas as pd

from .indicators import highest, lowest, rsi, sma


class Strategy:
    key = "base"
    title = ""
    idea = ""
    defaults: dict = {}
    grid: dict = {}  # Parameter-Varianten zum Ausprobieren (optimieren)

    def __init__(self, **params):
        unknown = set(params) - set(self.defaults)
        if unknown:
            raise ValueError(f"{self.key}: unbekannte Parameter {sorted(unknown)}. "
                             f"Erlaubt: {sorted(self.defaults)}")
        self.params = {**self.defaults, **params}
        if not self.valid():
            raise ValueError(f"{self.key}: ungültige Parameter {self.params}")

    def valid(self) -> bool:
        return True

    def warmup(self) -> int:
        """Wie viele Kerzen braucht die Strategie, bevor sie ein Signal geben kann."""
        return 1

    def target(self, df: pd.DataFrame) -> pd.Series:
        raise NotImplementedError

    @property
    def label(self) -> str:
        if not self.params:
            return self.key
        return f"{self.key}(" + ", ".join(f"{k}={v}" for k, v in self.params.items()) + ")"

    @property
    def short(self) -> str:
        """Kurzname für Tabellen, z. B. 'sma_cross 20/50'."""
        if not self.params:
            return self.key
        return f"{self.key} " + "/".join(str(v) for v in self.params.values())

    @classmethod
    def variants(cls):
        """Alle gültigen Parameter-Kombinationen aus dem Grid."""
        keys = list(cls.grid)
        for values in product(*(cls.grid[k] for k in keys)):
            try:
                yield cls(**dict(zip(keys, values)))
            except ValueError:
                continue


def _hold_state(entry: pd.Series, exit_: pd.Series) -> pd.Series:
    """Einstieg merken, bis ein Ausstiegssignal kommt (Ausstieg hat Vorrang)."""
    state = pd.Series(float("nan"), index=entry.index)
    state[entry.fillna(False).astype(bool)] = 1.0
    state[exit_.fillna(False).astype(bool)] = 0.0
    return state.ffill().fillna(0.0)


class BuyAndHold(Strategy):
    key = "buy_hold"
    title = "Kaufen & Halten (Vergleich)"
    idea = ("Am Anfang alles kaufen und nie verkaufen. Das ist der Maßstab: "
            "Ein Bot ist nur dann gut, wenn er das schlägt.")

    def target(self, df):
        return pd.Series(1.0, index=df.index)


class SmaCross(Strategy):
    key = "sma_cross"
    title = "Trendfolger (Durchschnitts-Kreuzung)"
    idea = ("Kaufen, wenn der kurze Durchschnitt über den langen steigt (Aufwärtstrend), "
            "verkaufen, wenn er darunter fällt. Fängt große Trends, zahlt aber in "
            "Seitwärtsphasen viele kleine Fehlsignale.")
    defaults = {"fast": 20, "slow": 50}
    grid = {"fast": [5, 10, 20, 30, 50], "slow": [50, 100, 150, 200]}

    def valid(self):
        return 1 < self.params["fast"] < self.params["slow"]

    def warmup(self):
        return self.params["slow"]

    def target(self, df):
        fast = sma(df["close"], self.params["fast"])
        slow = sma(df["close"], self.params["slow"])
        return (fast > slow).astype(float)


class RsiDip(Strategy):
    key = "rsi_dip"
    title = "Schnäppchenjäger (RSI)"
    idea = ("Kaufen, wenn der Kurs stark gefallen ist (RSI unter Kaufgrenze), "
            "verkaufen, wenn er sich erholt hat (RSI über Verkaufsgrenze). "
            "Gut in Seitwärtsmärkten, gefährlich in einem Crash.")
    defaults = {"period": 14, "buy_below": 30, "sell_above": 60}
    grid = {"period": [7, 14, 21], "buy_below": [20, 25, 30, 35], "sell_above": [50, 60, 70]}

    def valid(self):
        p = self.params
        return p["period"] > 1 and 0 < p["buy_below"] < p["sell_above"] < 100

    def warmup(self):
        return self.params["period"] * 5

    def target(self, df):
        r = rsi(df["close"], self.params["period"])
        return _hold_state(r < self.params["buy_below"], r > self.params["sell_above"])


class Breakout(Strategy):
    key = "breakout"
    title = "Ausbruch (Donchian)"
    idea = ("Kaufen, wenn der Kurs über das Hoch der letzten N Kerzen ausbricht, "
            "verkaufen, wenn er unter das Tief der letzten M Kerzen fällt. "
            "Klassische Trendfolge-Regel (\"Turtle Trading\").")
    defaults = {"entry": 20, "exit": 10}
    grid = {"entry": [10, 20, 40, 55, 100], "exit": [5, 10, 20, 40]}

    def valid(self):
        return self.params["entry"] > 1 and self.params["exit"] > 1

    def warmup(self):
        return max(self.params["entry"], self.params["exit"]) + 1

    def target(self, df):
        up = df["close"] > highest(df["high"], self.params["entry"])
        down = df["close"] < lowest(df["low"], self.params["exit"])
        return _hold_state(up, down)


class TrendDip(Strategy):
    key = "trend_dip"
    title = "Rücksetzer im Aufwärtstrend"
    idea = ("Nur kaufen, wenn der große Trend nach oben zeigt (Kurs über dem langen "
            "Durchschnitt) UND der Kurs gerade kurz gefallen ist. Verkaufen nach der "
            "Erholung oder wenn der Trend bricht. Kombiniert die beiden Ideen oben.")
    defaults = {"trend": 200, "period": 14, "buy_below": 35, "sell_above": 65}
    grid = {"trend": [100, 200], "period": [7, 14], "buy_below": [30, 35, 40], "sell_above": [60, 70]}

    def valid(self):
        p = self.params
        return p["trend"] > 1 and p["period"] > 1 and 0 < p["buy_below"] < p["sell_above"] < 100

    def warmup(self):
        return max(self.params["trend"], self.params["period"] * 5)

    def target(self, df):
        close = df["close"]
        uptrend = close > sma(close, self.params["trend"])
        r = rsi(close, self.params["period"])
        entry = uptrend & (r < self.params["buy_below"])
        exit_ = (r > self.params["sell_above"]) | ~uptrend
        return _hold_state(entry, exit_)


STRATEGIES: dict[str, type[Strategy]] = {
    cls.key: cls for cls in (BuyAndHold, SmaCross, RsiDip, Breakout, TrendDip)
}


def parse_params(pairs: list[str] | None) -> dict:
    """["fast=10", "slow=30"] -> {"fast": 10, "slow": 30}"""
    params = {}
    for pair in pairs or []:
        if "=" not in pair:
            raise ValueError(f"Parameter bitte als name=wert angeben, nicht '{pair}'")
        k, v = pair.split("=", 1)
        v = v.strip().replace(",", ".")
        params[k.strip()] = int(v) if v.lstrip("-").isdigit() else float(v)
    return params


def make_strategy(key: str, params: dict | None = None) -> Strategy:
    if key not in STRATEGIES:
        raise ValueError(f"Unbekannte Strategie '{key}'. Verfügbar: {', '.join(STRATEGIES)}")
    return STRATEGIES[key](**(params or {}))
