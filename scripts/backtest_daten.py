"""Rückblick-Tests (Backtests) aller Bots als JSON-Dateien.

Nicht mehr auf der Ergebnisseite: Dort stehen seit 06.12.2026 nur echte
Live-Ergebnisse (scripts/dashboard_daten.py). Dieses Skript bleibt für die
Forschung und die Tabellen im README.

Aufruf:  python scripts/backtest_daten.py <ausgabe-ordner>
Schreibt fünf JSON-Dateien ({rows, meta}):
  backtest_kurven.json   Depotwert pro Tag, letzte 4 Jahre, je Bot + Bitcoin halten
  backtest_tabelle.json  Kennzahlen je Bot für 4 Jahre und das letzte Jahr
  train_test.json        Parameter-Suche: Training vs. unbekannter Test-Zeitraum,
                         dazu die Einstellung des Live-Bots im selben Test-Zeitraum
  haertetest.json        jeder Bot seit 2018 auf 5 Coins einzeln (USDT-Paare, weil
                         die Euro-Paare erst 2020 beginnen); Korb-Bots auf 4 Coins
  live_bots.json         aktueller Stand der Live-Bots (aus live/)
Nur Spielgeld; Kurse von Binance Public Market Data.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("BOT_RUNS_DIR", "live")

from bot import data  # noqa: E402
from bot.backtest import benchmarks, optimize, run_backtest  # noqa: E402
from bot.live import LiveBot  # noqa: E402
from bot.strategies import STRATEGIES, make_strategy  # noqa: E402

DAYS_LONG, DAYS_SHORT = 4 * 365, 365
CASH = 10_000.0

# Härtetest: lange Geschichte in US-Dollar-Paaren (Startdatum je Coin = erste Kurse
# plus genug Vorlauf für die 200-Tage-Linie)
HAERTE_COINS = {"BTC": ("BTCUSDT", "2018-03-15"), "ETH": ("ETHUSDT", "2018-03-15"),
                "BNB": ("BNBUSDT", "2018-06-01"), "XRP": ("XRPUSDT", "2019-01-01"),
                "SOL": ("SOLUSDT", "2021-03-15")}
HAERTE_KORB = (["BTCUSDT", "ETHUSDT", "BNBUSDT", "XRPUSDT"], "2019-01-01")


def load(symbols: list[str], interval: str, days: int, warmup: int) -> dict:
    minutes = data.interval_minutes(interval)
    start = pd.Timestamp.now(tz="UTC") - pd.Timedelta(days=days) - pd.Timedelta(minutes=minutes * (warmup + 5))
    return {s: data.load_history(s, interval, start) for s in symbols}


def r2(x: float) -> float:
    return round(float(x), 4)


def haertetest(cfg: dict) -> list[dict]:
    """Jeder Bot mit seiner Live-Einstellung über viele Jahre und Coins."""
    t0 = pd.Timestamp("2017-01-01", tz="UTC")
    hist = {}

    def candles(sym, iv):
        if (sym, iv) not in hist:
            hist[sym, iv] = data.load_history(sym, iv, t0)
        return hist[sym, iv]

    def row(name, desc, tested, results):
        ms = [r.metrics for r in results]
        cagr = [m["cagr"] for m in ms]
        return {"bot": name, "beschreibung": desc, "getestet": tested,
                "im_plus": f"{sum(m['return'] > 0 for m in ms)} von {len(ms)}" if len(ms) > 1 else "–",
                "rendite_jahr": r2(np.nanmedian(cagr)), "absturz": r2(min(m["max_drawdown"] for m in ms)),
                "sharpe": round(float(np.mean([m["sharpe"] for m in ms])), 2)}

    from bot.strategies import BuyAndHold
    coins = list(HAERTE_COINS.values())
    rows = [row("coin-halten", "Coin kaufen & halten", "5 Coins einzeln",
                [run_backtest({s: candles(s, "1d")}, BuyAndHold(), start=pd.Timestamp(st, tz="UTC"), cash=CASH)
                 for s, st in coins])]
    korb_syms, korb_start = HAERTE_KORB
    korb_st = pd.Timestamp(korb_start, tz="UTC")
    rows_korb = [row("korb-halten", "Korb kaufen & halten", "Korb aus 4 Coins",
                     [run_backtest({s: candles(s, "1d") for s in korb_syms}, BuyAndHold(), start=korb_st, cash=CASH)])]
    for b in cfg["bots"]:
        strat = make_strategy(b["strategie"], b.get("param", {}))
        stop = b.get("stop_loss")
        kw = {"cash": CASH, "stop_loss": stop / 100 if stop else None}
        if strat.multi:
            dfs = {s: candles(s, b["intervall"]) for s in korb_syms}
            rows_korb.append(row(b["name"], b["beschreibung"], "Korb aus 4 Coins",
                                 [run_backtest(dfs, strat, start=korb_st, **kw)]))
        else:
            res = [run_backtest({s: candles(s, b["intervall"])}, strat, start=pd.Timestamp(st, tz="UTC"), **kw)
                   for s, st in coins]
            rows.append(row(b["name"], b["beschreibung"], "5 Coins einzeln", res))
    return rows + rows_korb


def main(out_dir: Path):
    out_dir.mkdir(parents=True, exist_ok=True)
    code = Path(__file__).read_text()
    cfg = json.loads((ROOT / "bots.json").read_text())
    now = pd.Timestamp.now(tz="UTC")
    start_long = now - pd.Timedelta(days=DAYS_LONG)
    start_short = now - pd.Timedelta(days=DAYS_SHORT)

    curves, table, tt = [], [], []

    # Vergleich: Bitcoin kaufen und halten (Tageskerzen)
    btc = load(["BTCEUR"], "1d", DAYS_LONG, 5)
    hold_long = benchmarks(btc, start=start_long, cash=CASH)[0]
    hold_short = benchmarks(btc, start=start_short, cash=CASH)[0]
    runs = [("bitcoin-halten", "Bitcoin kaufen & halten", "–", hold_long, hold_short)]

    for b in cfg["bots"]:
        strat = make_strategy(b["strategie"], b.get("param", {}))
        stop = b.get("stop_loss")
        kw = {"cash": CASH, "stop_loss": stop / 100 if stop else None}
        dfs = load(b["symbole"], b["intervall"], DAYS_LONG, strat.warmup())
        long_ = run_backtest(dfs, strat, start=start_long, **kw)
        short_ = run_backtest(dfs, strat, start=start_short, **kw)
        runs.append((b["name"], b["beschreibung"], strat.short, long_, short_))

        # ehrlicher Test: Parameter nur auf den ersten 70 % suchen, dann auf dem Rest prüfen
        cls = STRATEGIES[b["strategie"]]
        warm = max(v.warmup() for v in cls.variants())
        opt_data = load(b["symbole"], b["intervall"], DAYS_LONG, warm)
        opt = optimize(opt_data, cls, score="sharpe", **kw)
        own = run_backtest(opt_data if strat.multi else {b["symbole"][0]: opt_data[b["symbole"][0]]},
                           strat, start=opt["test_period"][0], **kw)
        tt.append({
            "bot": b["name"], "beschreibung": b["beschreibung"],
            "sieger": opt["best"].short,
            "rendite_training": r2(opt["ranking"][0][1].metrics["return"]),
            "rendite_test": r2(opt["test_best"].metrics["return"]),
            "rendite_test_bot": r2(own.metrics["return"]),
            "einstellung_bot": strat.short,
            "bitcoin_test": r2(opt["test_hold"][0].metrics["return"]),
            "test_von": opt["test_period"][0].strftime("%Y-%m-%d"),
            "test_bis": opt["test_period"][1].strftime("%Y-%m-%d"),
        })

    for name, desc, label, long_, short_ in runs:
        daily = long_.equity.resample("1D").last().dropna()
        curves += [{"datum": t.strftime("%Y-%m-%d"), "bot": name, "depot": round(float(v), 2)}
                   for t, v in daily.items()]
        ml, ms = long_.metrics, short_.metrics
        table.append({
            "bot": name, "beschreibung": desc, "einstellung": label,
            "endwert_4j": round(ml["final"], 2), "rendite_4j": r2(ml["return"]),
            "absturz_4j": r2(ml["max_drawdown"]), "trades_4j": ml["round_trips"],
            "rendite_1j": r2(ms["return"]), "absturz_1j": r2(ms["max_drawdown"]),
        })

    live = []
    for b in cfg["bots"]:
        if not LiveBot.exists(b["name"]):
            continue
        bot = LiveBot(b["name"])
        s = bot.summary(bot.state["last_prices"])
        pos = ", ".join(f"{sym.removesuffix('EUR')} {'long' if p['qty'] > 0 else 'short'}"
                        for sym, p in s["positions"].items()) or "Bargeld"
        live.append({
            "bot": b["name"], "beschreibung": b["beschreibung"], "depot": round(s["equity"], 2),
            "seit_start": r2(s["return"]), "bitcoin_gehalten": r2(s["hold_return"]),
            "position": pos, "gestartet": bot.state["created"][:16] + "Z",
            "stand": bot.state["last_update"][:16] + "Z",
        })

    meta = [{"label": "dashboard_daten.py", "value": code, "type": "code", "lang": "python"},
            {"label": "Kurse", "value": "Binance Public Market Data (data-api.binance.vision), "
                                        f"Kerzen bis {now.strftime('%Y-%m-%d %H:%M')} UTC"},
            {"label": "Annahmen", "value": "10.000 € Spielgeld, 0,1 % Gebühr, 0,05 % Slippage, "
                                           "5 % Leihgebühr pro Jahr für Shorts"}]
    haerte = haertetest(cfg)
    for fname, rows in (("backtest_kurven", curves), ("backtest_tabelle", table),
                        ("train_test", tt), ("haertetest", haerte), ("live_bots", live)):
        (out_dir / f"{fname}.json").write_text(json.dumps({"rows": rows, "meta": meta}, ensure_ascii=False))
        print(f"{fname}.json: {len(rows)} Zeilen")


if __name__ == "__main__":
    main(Path(sys.argv[1] if len(sys.argv) > 1 else "dashboard_daten"))
