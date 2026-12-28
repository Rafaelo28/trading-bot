"""Forschung Runde 3 (28.12.2026): Verbesserungs-Ideen gegen die laufenden Bots.

Aufruf:  python scripts/forschung_runde3.py
Härtetest 2018–2026 auf 5 Coins (US-Dollar-Paare) plus die letzten ~15 Monate in Euro.
Ergebnis: Keine der Ideen war robust besser als die laufenden "verbesserten Bots"
(trend_mix / trend_korb) – deshalb wurden die Regeln NICHT geändert.
Getestet: Puffer gegen Fehlsignale (4h-Trendfolger, Trend-Abstimmung), Short nur unter
der 200-Tage-Linie, "Kern + Trend" (immer 30–50 % investiert), Kern-Korb.
Außerdem (ohne eigenes Skript, gleiche Methode): Korb mit 10 statt 4/5 Coins (schlechter:
Sharpe 1,07 statt 1,46, Absturz −33 % statt −22 %), zusätzliche Ausbruchs-Stimmen
(schlechter), häufigeres Zurückstutzen der vollen Shorts auf 100 % (kein Unterschied,
der 15-%-Notausstieg dominiert).
"""
import sys
import numpy as np
import pandas as pd

from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from bot import data
from bot.backtest import run_backtest
from bot.indicators import sma, volatility
from bot.strategies import Strategy, TrendMix, make_strategy, BuyAndHold

T0 = pd.Timestamp("2017-01-01", tz="UTC")
COINS = {"BTC": ("BTCUSDT", "2018-03-15"), "ETH": ("ETHUSDT", "2018-03-15"),
         "BNB": ("BNBUSDT", "2018-06-01"), "XRP": ("XRPUSDT", "2019-01-01"),
         "SOL": ("SOLUSDT", "2021-03-15")}


def votes_with_buffer(close, lengths, puffer):
    out = []
    for n in lengths:
        m = sma(close, n)
        v = pd.Series(np.nan, index=close.index)
        v[close > m * (1 + puffer)] = 1.0
        v[close < m * (1 - puffer)] = -1.0
        v[m.isna()] = np.nan
        # in der Pufferzone: letzte Stimme behalten
        first = m.first_valid_index()
        if first is not None:
            seed = np.sign(close[first] - m[first]) or 1.0
            if pd.isna(v[first]):
                v[first] = seed
        out.append(v.ffill())
    return pd.concat(out, axis=1).mean(axis=1, skipna=False)


class MixPuffer(TrendMix):
    key = "mix_puffer"
    defaults = {"short": 0.0, "vol": 0.5, "puffer": 0.02}

    def valid(self):
        return True

    def target(self, df):
        close = df["close"]
        score = votes_with_buffer(close, self.LENGTHS, self.params["puffer"])
        score = score.where(score > 0, score * self.params["short"])
        if self.params["vol"]:
            score = score * (self.params["vol"] / volatility(close, self.VOL_WINDOW)).clip(upper=1.0)
        return score.fillna(0.0)


class KernTrend(TrendMix):
    key = "kern_trend"
    defaults = {"kern": 0.5, "short": 0.0, "vol": 0.5}

    def valid(self):
        return 0 <= self.params["kern"] <= 1

    def target(self, df):
        k = self.params["kern"]
        trend = TrendMix(short=self.params["short"], vol=self.params["vol"]).target(df)
        return (k + (1 - k) * trend).where(trend.index >= df.index[self.warmup() - 1], 0.0)


class KernKorb(KernTrend):
    key = "kern_korb"
    multi = True

    def weights(self, dfs):
        return pd.DataFrame({s: self.target(df) for s, df in dfs.items()}) / len(dfs)


class CrossPuffer(Strategy):
    key = "cross_puffer"
    defaults = {"fast": 20, "slow": 50, "puffer": 0.01}

    def warmup(self):
        return self.params["slow"]

    def target(self, df):
        f, s = sma(df["close"], self.params["fast"]), sma(df["close"], self.params["slow"])
        p = self.params["puffer"]
        st = pd.Series(np.nan, index=df.index)
        st[f > s * (1 + p)] = 1.0
        st[f < s * (1 - p)] = 0.0
        return st.ffill().fillna(0.0)


class LsBaer(Strategy):
    """sma_ls, aber short nur, wenn der Kurs auch unter der 200-Tage-Linie liegt."""
    key = "ls_baer"
    defaults = {"fast": 5, "slow": 50, "regime": 200}

    def warmup(self):
        return self.params["regime"] + 1

    def target(self, df):
        c = df["close"]
        f, s = sma(c, self.params["fast"]), sma(c, self.params["slow"])
        bear = c < sma(c, self.params["regime"])
        t = pd.Series(0.0, index=df.index)
        t[f > s] = 1.0
        t[(f < s) & bear] = -1.0
        return t


def hist(sym, iv):
    return data.load_history(sym, iv, T0)


def single(strat_fn, iv="1d", stop=None):
    ms = []
    for coin, (sym, st) in COINS.items():
        r = run_backtest({sym: hist(sym, iv)}, strat_fn(), start=pd.Timestamp(st, tz="UTC"), stop_loss=stop)
        ms.append(r.metrics)
    cagr = [m["cagr"] for m in ms]
    return {"plus": sum(m["return"] > 0 for m in ms), "cagr_med": np.nanmedian(cagr),
            "dd_worst": min(m["max_drawdown"] for m in ms), "sharpe": np.mean([m["sharpe"] for m in ms]),
            "btc_ret": ms[0]["return"], "btc_dd": ms[0]["max_drawdown"]}


def recent(strat_fn, multi=False, iv="1d", stop=None):
    eur = ["BTCEUR", "ETHEUR", "SOLEUR", "XRPEUR", "BNBEUR"]
    d = {s: hist(s, iv) for s in eur} if multi else {"BTCEUR": hist("BTCEUR", iv)}
    st = pd.Timestamp("2025-08-25", tz="UTC")
    return run_backtest(d, strat_fn(), start=st, stop_loss=stop).metrics["return"]


def korb(strat_fn, iv="1d"):
    syms = ["BTCUSDT", "ETHUSDT", "BNBUSDT", "XRPUSDT"]
    d = {s: hist(s, iv) for s in syms}
    m = run_backtest(d, strat_fn(), start=pd.Timestamp("2019-01-01", tz="UTC")).metrics
    return {"cagr": m["cagr"], "dd": m["max_drawdown"], "sharpe": m["sharpe"]}


def fmt(x):
    return f"{x * 100:+.0f}%"


if __name__ == "__main__":
    rows = []
    cands = [
        ("halten", lambda: BuyAndHold(), "1d", None),
        ("LIVE trend-btc sma_cross 20/50 4h", lambda: make_strategy("sma_cross", {"fast": 20, "slow": 50}), "4h", None),
        ("  + Puffer 1 % (4h)", lambda: CrossPuffer(puffer=0.01), "4h", None),
        ("  + Puffer 2 % (4h)", lambda: CrossPuffer(puffer=0.02), "4h", None),
        ("LIVE trend-ls sma_ls 5/50 SL15", lambda: make_strategy("sma_ls", {"fast": 5, "slow": 50}), "1d", 0.15),
        ("  short nur unter 200-Tage-Linie", lambda: LsBaer(), "1d", 0.15),
        ("LIVE trend-mix long 0/0.5", lambda: TrendMix(short=0, vol=0.5), "1d", None),
        ("  + Puffer 2 %", lambda: MixPuffer(short=0, vol=0.5, puffer=0.02), "1d", None),
        ("LIVE trend-mix ½short 0.5/0.5", lambda: TrendMix(short=0.5, vol=0.5), "1d", None),
        ("  + Puffer 2 %", lambda: MixPuffer(short=0.5, vol=0.5, puffer=0.02), "1d", None),
        ("NEU Kern 50 % + Trend long", lambda: KernTrend(kern=0.5, short=0, vol=0.5), "1d", None),
        ("NEU Kern 50 % + Trend ½short", lambda: KernTrend(kern=0.5, short=0.5, vol=0.5), "1d", None),
        ("NEU Kern 30 % + Trend long", lambda: KernTrend(kern=0.3, short=0, vol=0.5), "1d", None),
    ]
    for name, fn, iv, stop in cands:
        r = single(fn, iv, stop)
        rows.append({"bot": name, "plus": f"{r['plus']}/5", "cagr_med": fmt(r["cagr_med"]),
                     "dd_worst": fmt(r["dd_worst"]), "sharpe": f"{r['sharpe']:.2f}",
                     "btc_8j": fmt(r["btc_ret"]), "btc_dd": fmt(r["btc_dd"]),
                     "btc_15mon": fmt(recent(fn, iv=iv, stop=stop))})
    print(pd.DataFrame(rows).set_index("bot").to_string())

    rows = []
    for name, fn in [("Korb halten", lambda: BuyAndHold()),
                     ("LIVE trend-korb long", lambda: make_strategy("trend_korb", {"short": 0, "vol": 0.5})),
                     ("LIVE trend-korb ½short", lambda: make_strategy("trend_korb", {"short": 0.5, "vol": 0.5})),
                     ("NEU Kern-Korb 50 % long", lambda: KernKorb(kern=0.5, short=0, vol=0.5)),
                     ("NEU Kern-Korb 50 % ½short", lambda: KernKorb(kern=0.5, short=0.5, vol=0.5))]:
        k = korb(fn)
        rows.append({"bot": name, "cagr": fmt(k["cagr"]), "dd": fmt(k["dd"]), "sharpe": f"{k['sharpe']:.2f}",
                     "eur_15mon": fmt(recent(fn, multi=True))})
    print("\nKorb (BTC, ETH, BNB, XRP ab 2019; letzte 15 Monate: 5 EUR-Coins)")
    print(pd.DataFrame(rows).set_index("bot").to_string())
