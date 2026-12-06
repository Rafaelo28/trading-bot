"""Robustheits-Check für die Trend-Abstimmung (trend_mix).

Aufruf:  python scripts/robustheit.py
Prüft, ob das gute Ergebnis nur an EINER glücklichen Einstellung hängt: andere
Trend-Längen, andere Ziel-Schwankung, anderer Short-Anteil – jeweils auf 5 Coins
seit 2018 (US-Dollar-Paare, weil die Euro-Paare erst 2020 beginnen).
Ausgabe: Sharpe-Wert / größter Absturz je Coin. Ist das Bild über alle Zeilen
ähnlich, ist die Regel robust; springen die Werte wild, ist sie Glückssache.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from bot import data  # noqa: E402
from bot.backtest import run_backtest  # noqa: E402
from bot.strategies import TrendMix  # noqa: E402

COINS = {"BTC": ("BTCUSDT", "2018-03-15"), "ETH": ("ETHUSDT", "2018-03-15"),
         "BNB": ("BNBUSDT", "2018-06-01"), "XRP": ("XRPUSDT", "2019-01-01"),
         "SOL": ("SOLUSDT", "2021-03-15")}


def table(title: str, variants, dfs) -> None:
    rows = []
    for name, strat in variants:
        row = {"Variante": name}
        for coin, (sym, start) in COINS.items():
            m = run_backtest({sym: dfs[sym]}, strat, start=pd.Timestamp(start, tz="UTC")).metrics
            row[coin] = f"{m['sharpe']:.2f} / {m['max_drawdown'] * 100:.0f} %"
        rows.append(row)
    print(f"\n### {title}  (Sharpe / größter Absturz)")
    print(pd.DataFrame(rows).set_index("Variante").to_string())


def main():
    t0 = pd.Timestamp("2017-01-01", tz="UTC")
    dfs = {sym: data.load_history(sym, "1d", t0) for sym, _ in COINS.values()}

    def lengths(short):
        for L in [(20, 50, 100, 200), (10, 20, 50, 100, 200), (25, 50, 100, 150, 250),
                  (30, 60, 120, 240), (15, 40, 80, 160), (50, 100, 200)]:
            cls = type("TrendMixVariante", (TrendMix,), {"LENGTHS": L})
            yield str(L), cls(short=short, vol=0.5)

    for short in (0.0, 0.5):
        table(f"Trend-Längen, short={short}, vol=0.5", lengths(short), dfs)
        table(f"Ziel-Schwankung, short={short}",
              ((f"vol {v}", TrendMix(short=short, vol=v)) for v in (0.0, 0.3, 0.4, 0.5, 0.6, 0.8)), dfs)
    table("Short-Anteil, vol=0.5",
          ((f"short {s}", TrendMix(short=s, vol=0.5)) for s in (0.0, 0.25, 0.5, 0.75, 1.0)), dfs)


if __name__ == "__main__":
    main()
