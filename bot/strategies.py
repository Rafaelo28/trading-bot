"""Handelsstrategien.

Jede Strategie schaut sich die Kerzen an und sagt für jede Kerze:
   1.0 = "Ich will investiert sein" (long)
   0.0 = "Ich will nur Bargeld halten"
  -1.0 = "Ich wette auf fallende Kurse" (short, nur bei *_ls-Strategien)
Der Bot setzt das dann um. Kein Hebel: Es wird nie mehr als der Depotwert bewegt.
Die Rotation verteilt das Geld auf mehrere Coins (Gewichte pro Coin).
"""
from __future__ import annotations

from itertools import product

import numpy as np
import pandas as pd

from .indicators import highest, lowest, rsi, sma, volatility


class Strategy:
    key = "base"
    title = ""
    idea = ""
    multi = False     # True = handelt mehrere Coins gleichzeitig
    meta = False      # True = rechnet nicht mit Kursen, sondern mit den anderen Live-Bots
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
        """Zielposition je Kerze für EINEN Coin (-1..1)."""
        raise NotImplementedError

    def weights(self, dfs: dict[str, pd.DataFrame]) -> pd.DataFrame:
        """Zielgewicht je Kerze und Coin (Spalten = Symbole)."""
        if len(dfs) != 1:
            raise ValueError(f"{self.key} handelt nur einen Coin.")
        (symbol, df), = dfs.items()
        return self.target(df).to_frame(symbol)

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
            "Ein Bot ist nur dann gut, wenn er das schlägt. Bei mehreren Coins: "
            "gleich viel Geld in jeden Coin.")
    band = float("inf")  # einmal gekauft, wird nie nachjustiert

    def target(self, df):
        return pd.Series(1.0, index=df.index)

    def weights(self, dfs):
        idx = next(iter(dfs.values())).index
        return pd.DataFrame(1.0 / len(dfs), index=idx, columns=list(dfs))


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


class SmaLongShort(SmaCross):
    key = "sma_ls"
    title = "Trendfolger long & short"
    idea = ("Wie sma_cross, aber im Abwärtstrend wird auf fallende Kurse gesetzt "
            "(Leerverkauf), statt nur Bargeld zu halten. Verdient in Crashs, verliert "
            "aber doppelt in Seitwärtsphasen. Kostet Leihgebühr.")

    def target(self, df):
        fast = sma(df["close"], self.params["fast"])
        slow = sma(df["close"], self.params["slow"])
        t = pd.Series(0.0, index=df.index)
        t[fast > slow] = 1.0
        t[fast < slow] = -1.0
        return t


class BreakoutLongShort(Breakout):
    key = "breakout_ls"
    title = "Ausbruch long & short"
    idea = ("Wie breakout, aber auch nach unten: Bricht der Kurs unter das Tief der "
            "letzten N Kerzen, wird auf weiter fallende Kurse gesetzt.")

    def target(self, df):
        e, x = self.params["entry"], self.params["exit"]
        close = df["close"].to_numpy()
        hi, lo = highest(df["high"], e).to_numpy(), lowest(df["low"], e).to_numpy()
        xhi, xlo = highest(df["high"], x).to_numpy(), lowest(df["low"], x).to_numpy()
        out = np.zeros(len(df))
        state = 0
        for i, c in enumerate(close):
            if (state == 1 and c < xlo[i]) or (state == -1 and c > xhi[i]):
                state = 0
            if state == 0:
                if c > hi[i]:
                    state = 1
                elif c < lo[i]:
                    state = -1
            out[i] = state
        return pd.Series(out, index=df.index)


ROTATION_COINS = ["BTCEUR", "ETHEUR", "SOLEUR", "XRPEUR", "BNBEUR"]


class Rotation(Strategy):
    key = "rotation"
    title = "Coin-Rotation (Momentum)"
    idea = ("Schaut auf mehrere Coins und hält die, die in den letzten N Kerzen am "
            "stärksten gestiegen sind – aber nur, wenn sie überhaupt gestiegen sind. "
            "Fallen alle, bleibt der Bot in Bargeld. Umgeschichtet wird nur alle "
            "`rebalance` Kerzen, um Gebühren zu sparen.")
    multi = True
    defaults = {"lookback": 30, "top": 1, "rebalance": 7}
    grid = {"lookback": [14, 30, 60, 90], "top": [1, 2, 3], "rebalance": [1, 7]}

    def valid(self):
        p = self.params
        return p["lookback"] > 1 and p["top"] >= 1 and p["rebalance"] >= 1

    def warmup(self):
        return self.params["lookback"] + 1

    def weights(self, dfs):
        p = self.params
        closes = pd.DataFrame({s: df["close"] for s, df in dfs.items()})
        mom = closes / closes.shift(p["lookback"]) - 1
        rank = mom.rank(axis=1, ascending=False, method="first")
        w = ((rank <= p["top"]) & (mom > 0)).astype(float) / p["top"]
        if p["rebalance"] > 1 and len(closes) > 1:
            # Umschichten nur an festen Kerzen (nach Uhrzeit), damit Backtest und
            # Live-Bot dieselben Tage benutzen
            step = int(np.median(np.diff(closes.index.asi8)))
            on_day = (closes.index.asi8 // step) % p["rebalance"] == 0
            w.loc[~on_day] = np.nan
            w = w.ffill().fillna(0.0)
        return w


class TrendMix(Strategy):
    key = "trend_mix"
    title = "Trend-Abstimmung mit Risiko-Steuerung"
    idea = ("Vier Trend-Messer stimmen ab: Liegt der Kurs über seinem Durchschnitt der "
            "letzten 20, 50, 100 und 200 Kerzen? Jede Ja-Stimme = ein Viertel investiert. "
            "Statt auf EINE Einstellung zu wetten, entscheidet die Mehrheit – das ist viel "
            "robuster. Dazu Risiko-Steuerung: Schwankt der Kurs gerade wild (mehr als `vol` "
            "pro Jahr), wird die Position kleiner. Mit `short` > 0 wird bei Nein-Stimmen mit "
            "diesem Anteil auf fallende Kurse gesetzt (0.5 = halbe Größe).")
    defaults = {"short": 0.0, "vol": 0.5}
    grid = {"short": [0.0, 0.25, 0.5, 1.0], "vol": [0.0, 0.3, 0.5, 0.8]}
    LENGTHS = (20, 50, 100, 200)
    VOL_WINDOW = 30

    def valid(self):
        return 0 <= self.params["short"] <= 1 and self.params["vol"] >= 0

    def warmup(self):
        return max(self.LENGTHS) + 1

    def target(self, df):
        close = df["close"]
        votes = pd.concat([np.sign(close - sma(close, n)) for n in self.LENGTHS], axis=1)
        score = votes.mean(axis=1, skipna=False)          # -1 .. 1
        score = score.where(score > 0, score * self.params["short"])
        if self.params["vol"]:
            scale = (self.params["vol"] / volatility(close, self.VOL_WINDOW)).clip(upper=1.0)
            score = score * scale
        return score.fillna(0.0)


class TrendKorb(TrendMix):
    key = "trend_korb"
    title = "Trend-Abstimmung im Coin-Korb"
    idea = ("Die Trend-Abstimmung (trend_mix) für mehrere Coins gleichzeitig: Jeder Coin "
            "bekommt ein festes Stück vom Geld (bei 5 Coins je ein Fünftel) und wird für "
            "sich nach Trend und Schwankung gesteuert. Weil die Coins nicht immer "
            "gleichzeitig fallen, schwankt das Depot weniger als bei einem einzelnen Coin.")
    multi = True

    def weights(self, dfs):
        w = pd.DataFrame({s: self.target(df) for s, df in dfs.items()})
        return w / len(dfs)


class Mischung(Strategy):
    key = "mischung"
    title = "Feste Mischung, regelmäßig nachjustiert"
    idea = ("Hält jeden Wert mit einem festen Anteil, z. B. 60 % Aktien-Welt, 30 % Gold und "
            "10 % Bitcoin. Läuft ein Wert dem anderen davon, wird nachjustiert, sobald ein "
            "Anteil um mehr als 5 Prozentpunkte abweicht: Was gestiegen ist, wird etwas "
            "verkauft, was gefallen ist, nachgekauft. Keine Kursprognose, sondern Streuung: "
            "Aktien, Gold und Krypto fallen selten alle gleichzeitig. Ohne Angabe von "
            "`anteile` bekommt jeder Wert gleich viel.")
    multi = True
    band = 0.05
    defaults = {"anteile": None}

    def valid(self):
        a = self.params["anteile"]
        return a is None or (all(x >= 0 for x in a) and sum(a) <= 1.0 + 1e-9)

    def weights(self, dfs):
        idx = next(iter(dfs.values())).index
        a = self.params["anteile"]
        if a is None:
            a = [1.0 / len(dfs)] * len(dfs)
        if len(a) != len(dfs):
            raise ValueError(f"mischung: {len(a)} Anteile für {len(dfs)} Werte angegeben.")
        return pd.DataFrame({sym: float(x) for sym, x in zip(dfs, a)}, index=idx)

    @property
    def short(self):
        a = self.params["anteile"]
        return "mischung " + ("gleich" if a is None else "/".join(f"{x * 100:.0f}" for x in a))


class Gegenteil(Strategy):
    key = "gegenteil"
    title = "Gegen-Bot: das Gegenteil aller anderen Bots"
    idea = ("Schaut nach jedem Lauf, wie alle anderen Live-Bots zusammen positioniert sind, "
            "und setzt genau andersherum. Setzen sie zusammen 28 % ihres Geldes auf fallendes "
            "Bitcoin, setzt er 28 % seines Geldes auf steigendes Bitcoin. Halten alle Bargeld, "
            "hält er auch Bargeld. Er gewinnt also ungefähr das, was die anderen im Schnitt "
            "verlieren (und umgekehrt), minus seine eigenen Gebühren. Läuft nur live in der "
            "Flotte (python -m bot flotte), nicht im Backtest.")
    multi = True
    meta = True

    def weights(self, dfs):
        # Im Backtest gibt es keine anderen Bots: dann einfach Bargeld.
        idx = next(iter(dfs.values())).index
        return pd.DataFrame(0.0, index=idx, columns=list(dfs))


STRATEGIES: dict[str, type[Strategy]] = {
    cls.key: cls for cls in (BuyAndHold, SmaCross, RsiDip, Breakout, TrendDip,
                             SmaLongShort, BreakoutLongShort, Rotation, TrendMix, TrendKorb,
                             Mischung, Gegenteil)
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
