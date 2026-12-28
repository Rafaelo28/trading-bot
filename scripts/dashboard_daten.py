"""Daten für die Ergebnisseite (Claude-Dashboard): nur echte Live-Ergebnisse.

Aufruf:  python scripts/dashboard_daten.py <ausgabe-ordner>
Liest den Stand der Live-Bots aus live/ (kein Internet nötig) und schreibt
zwei JSON-Dateien ({rows, meta}):
  live_bots.json     je Bot: Depot, genauer Gewinn/Verlust in Euro nach Gebühren,
                     was einfaches Halten (Bitcoin bzw. MSCI World) mit denselben
                     10.000 € gebracht hätte, Gebühren, Trades, Position, und ob der Bot
                     zum Portfolio zählt oder nur zum Vergleich läuft
  live_verlauf.json  Depotwert jedes Bots bei jedem Lauf seit dem Start,
                     dazu "bitcoin-halten" und "welt-halten" als Vergleich
Keine Hochrechnungen und keine Backtests – die stehen in scripts/backtest_daten.py.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("BOT_RUNS_DIR", "live")

from bot.fmt import base  # noqa: E402
from bot.live import LiveBot  # noqa: E402

MAX_POINTS = 400  # pro Linie, damit die Datei klein bleibt


def thin(df: pd.DataFrame) -> pd.DataFrame:
    if len(df) <= MAX_POINTS:
        return df
    step = -(-len(df) // MAX_POINTS)
    return pd.concat([df.iloc[::step], df.iloc[[-1]]]).drop_duplicates()


def position_text(summary: dict) -> str:
    eq = summary["equity"]
    parts = []
    for side, is_long in (("long", True), ("short", False)):
        pos = {s: p for s, p in summary["positions"].items() if (p["qty"] > 0) == is_long}
        if pos and eq > 0:
            share = sum(abs(p["value"]) for p in pos.values()) / eq
            coins = ", ".join(base(s) for s in pos)
            parts.append(f"{coins} {side} {share * 100:.0f} %")
    return "; ".join(parts) or "Bargeld"


def main(out_dir: Path):
    out_dir.mkdir(parents=True, exist_ok=True)
    code = Path(__file__).read_text()
    cfg = json.loads((ROOT / "bots.json").read_text())

    bots, curves = [], []
    bench_done = set()
    for b in cfg["bots"]:
        if not LiveBot.exists(b["name"]):
            continue
        bot = LiveBot(b["name"])
        s = bot.summary(bot.state["last_prices"])
        start = bot.state["start_cash"]
        bots.append({
            "bot": b["name"], "beschreibung": b["beschreibung"], "gruppe": b.get("gruppe", ""),
            "depot": round(s["equity"], 4),           # 4 Stellen, damit Summen auf den Cent stimmen
            "gewinn": round(s["equity"] - start, 4),
            "gewinn_pct": round(s["return"], 6),
            "bitcoin": round(s["hold_equity"] - start, 4),
            "gebuehren": round(s["fees"], 4),
            "halten_name": base(bot.symbols[0]),
            "portfolio": bool(b.get("portfolio", True)),
            "zaehlt": "ja" if b.get("portfolio", True) else "nur Vergleich",
            "trades": len(bot.broker.trades),
            "position": position_text(s),
            "startgeld": start,
            "gestartet": bot.state["created"][:19] + "Z",
            "stand": bot.state["last_update"][:19] + "Z",
        })
        eq = pd.read_csv(bot.dir / "equity.csv")
        eq = thin(eq)
        curves += [{"zeit": t[:19] + "Z", "bot": b["name"], "depot": round(float(v), 2)}
                   for t, v in zip(eq["time"], eq["equity"])]
        bench = {"BTCEUR": "bitcoin-halten", "EUNL.DE": "welt-halten"}.get(bot.symbols[0])
        if bench and bench not in bench_done:
            curves += [{"zeit": t[:19] + "Z", "bot": bench, "depot": round(float(v), 2)}
                       for t, v in zip(eq["time"], eq["hold"])]
            bench_done.add(bench)

    bots.sort(key=lambda r: (not r["portfolio"], -r["gewinn"]))   # Portfolio zuerst
    stand = max((r["stand"] for r in bots), default="")
    meta = [{"label": "dashboard_daten.py", "value": code, "type": "code", "lang": "python"},
            {"label": "Eingabe", "value": "Ordner live/ des Projekts (Stand der Live-Bots, "
                                          f"letzter Lauf {stand})"},
            {"label": "Annahmen", "value": "10.000 € Spielgeld je Bot, 0,1 % Gebühr, 0,05 % Slippage, "
                                           "5 % Leihgebühr pro Jahr für Shorts. Kurse: Binance Public Market Data."}]
    for fname, rows in (("live_bots", bots), ("live_verlauf", curves)):
        (out_dir / f"{fname}.json").write_text(json.dumps({"rows": rows, "meta": meta}, ensure_ascii=False))
        print(f"{fname}.json: {len(rows)} Zeilen")


if __name__ == "__main__":
    main(Path(sys.argv[1] if len(sys.argv) > 1 else "dashboard_daten"))
