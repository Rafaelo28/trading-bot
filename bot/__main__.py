"""Bedienung über die Kommandozeile:  python -m bot <befehl> --hilfe

Befehle:
  preise       aktuelle Live-Kurse anzeigen
  strategien   alle Strategien mit Erklärung
  backtest     Strategien auf vergangenen Kursen testen
  optimieren   Parameter suchen (mit ehrlichem Test auf unbekannten Daten)
  live         Bot mit Live-Kursen und Spielgeld laufen lassen (Strg+C beendet)
  schritt      genau einen Live-Schritt ausführen (für Zeitpläne / Cronjobs)
  status       Kontostand eines Live-Bots anzeigen
  flotte       alle Bots aus bots.json einen Schritt machen lassen + Bericht
"""
from __future__ import annotations

import argparse
import json
import sys
import traceback
from pathlib import Path

import pandas as pd

from . import data
from .backtest import compare, optimize
from .fmt import base, de, local, money, pct, price_str, table
from .live import ROOT, LiveBot, runs_dir, run_forever
from .strategies import ROTATION_COINS, STRATEGIES, make_strategy, parse_params

DEFAULT_SYMBOL = "BTCEUR"


# ---------- Befehle ----------
def cmd_preise(args):
    symbols = [s.upper() for s in (args.symbole or ROTATION_COINS)]
    print(f"Live-Kurse (Binance), {local(pd.Timestamp.now(tz='UTC'))} Uhr\n")
    rows = []
    for s in symbols:
        t = data.ticker_24h(s)
        rows.append([s, price_str(float(t["lastPrice"]), s), pct(float(t["priceChangePercent"]) / 100),
                     price_str(float(t["lowPrice"]), s), price_str(float(t["highPrice"]), s)])
    print(table(rows, ["Symbol", "Preis", "24h", "24h-Tief", "24h-Hoch"]))


def cmd_strategien(args):
    for cls in STRATEGIES.values():
        print(f"{cls.key}  –  {cls.title}")
        print(f"    {cls.idea}")
        if cls.defaults:
            print("    Standard-Parameter: " + ", ".join(f"{k}={v}" for k, v in cls.defaults.items()))
        if cls.meta:
            print("    Nur live in der Flotte (bots.json), nicht im Backtest.")
        elif cls.multi:
            print(f"    Coins (--coins): {','.join(ROTATION_COINS)} – gedacht für --intervall 1d")
        print()


def _costs(args) -> dict:
    return {"cash": args.kapital, "fee": args.gebuehr / 100, "slippage": args.slippage / 100,
            "stop_loss": args.stop_loss / 100 if args.stop_loss else None,
            "short_rate": args.leihgebuehr / 100}


def _symbols(args, multi: bool) -> list[str]:
    sym = args.symbol.upper()
    if not multi:
        return [sym]
    coins = [c.strip().upper() for c in args.coins.split(",") if c.strip()]
    return [sym] + [c for c in coins if c != sym]


def _load(args, symbols: list[str], warmup: int) -> tuple[dict, pd.Timestamp]:
    minutes = data.interval_minutes(args.intervall)
    start = pd.Timestamp.now(tz="UTC") - pd.Timedelta(days=args.tage)
    load_from = start - pd.Timedelta(minutes=minutes * (warmup + 5))
    print(f"Lade {', '.join(symbols)} ({args.intervall}-Kerzen) ab {local(load_from)} ...", flush=True)
    dfs = {s: data.load_history(s, args.intervall, load_from) for s in symbols}
    n = len(next(iter(dfs.values())))
    print(f"{de(n, 0)} Kerzen pro Coin geladen.\n")
    return dfs, start


RESULT_HEADER = ["Strategie", "Endwert", "Rendite", "pro Jahr", "max. Absturz", "Sharpe",
                 "Trades", "Treffer", "Gebühren", "investiert", "davon short"]


def _result_rows(results, symbol):
    rows = []
    for r in results:
        m = r.metrics
        rows.append([r.short, money(m["final"], symbol), pct(m["return"]), pct(m["cagr"]),
                     pct(m["max_drawdown"]), de(m["sharpe"]), str(m["round_trips"]),
                     pct(m["win_rate"], False), money(m["fees"], symbol),
                     pct(m["in_market"], False), pct(m["in_short"], False)])
    return rows


def cmd_backtest(args):
    params = parse_params(args.param)
    if args.strategie == "alle":
        if params:
            sys.exit("--param geht nur mit einer einzelnen Strategie.")
        strategies = [cls() for cls in STRATEGIES.values() if not cls.meta]
    else:
        strategies = [make_strategy(args.strategie, params)]
    symbols = _symbols(args, any(s.multi for s in strategies))
    dfs, start = _load(args, symbols, max(s.warmup() for s in strategies))
    results = compare(dfs, strategies, start=start, **_costs(args))

    sym = symbols[0]
    eq = results[0].equity
    print(f"Zeitraum: {local(eq.index[0])} bis {local(eq.index[-1])} "
          f"({de(results[0].metrics['days'], 0)} Tage), Startkapital {money(args.kapital, sym)}")
    print(f"Gebühr {de(args.gebuehr)} % pro Order, Slippage {de(args.slippage)} %, "
          f"Leihgebühr für Shorts {de(args.leihgebuehr, 1)} % pro Jahr"
          + (f", Stop-Loss {de(args.stop_loss, 1)} %" if args.stop_loss else "") + "\n")
    print(table(_result_rows(results, sym), RESULT_HEADER))

    hold = results[0].metrics["return"]
    others = [r for r in results if not r.short.startswith("buy_hold")]
    if others:
        best = max(others, key=lambda r: r.metrics["return"])
        diff = best.metrics["return"] - hold
        verdict = "schlägt" if diff > 0 else "liegt hinter"
        print(f"\nBeste Strategie: {best.short} – {verdict} Kaufen&Halten {sym} "
              f"um {de(abs(diff) * 100, 1)} Prozentpunkte.")
    if args.trades and len(others) == 1:
        _print_trades(others[0].trades, limit=args.trades)


def cmd_optimieren(args):
    cls = STRATEGIES[args.strategie]
    symbols = _symbols(args, cls.multi)
    warm = max((v.warmup() for v in cls.variants()), default=cls().warmup())
    dfs, _ = _load(args, symbols, warm)
    n = sum(1 for _ in cls.variants())
    print(f"Teste {n} Varianten von {cls.key} auf {int(args.training * 100)} % der Daten ...\n")
    res = optimize(dfs, cls, train_frac=args.training, score=args.ziel, **_costs(args))

    sym = symbols[0]
    tr0, tr1 = res["train_period"]
    te0, te1 = res["test_period"]
    print(f"TRAINING ({local(tr0)} – {local(tr1)}), Top 10 nach {args.ziel}:")
    print(f"  Kaufen&Halten {sym} im Training: {pct(res['train_hold'].metrics['return'])}\n")
    top = res["ranking"][:10]
    print(table(_result_rows([r for _, r in top], sym), RESULT_HEADER))

    print(f"\nTEST auf unbekannten Daten ({local(te0)} – {local(te1)}):\n")
    rows = _result_rows([*res["test_hold"], res["test_best"], res["test_default"]], sym)
    rows[-2][0] += "  <- Sieger aus Training"
    rows[-1][0] += "  <- Standard"
    print(table(rows, RESULT_HEADER))
    best_train = top[0][1].metrics["return"]
    best_test = res["test_best"].metrics["return"]
    print(f"\nDer Trainings-Sieger machte im Training {pct(best_train)}, im Test {pct(best_test)}.")
    print("Nur das Test-Ergebnis ist aussagekräftig – das Training ist 'auswendig gelernt'.")


def _print_trades(trades, limit=20):
    if not trades:
        print("\nNoch keine Trades.")
        return
    print(f"\nLetzte {min(limit, len(trades))} von {len(trades)} Trades:")
    rows = []
    for t in trades[-limit:]:
        rows.append([local(t.time), base(t.symbol), t.side, price_str(t.price, t.symbol), de(t.qty, 6),
                     money(t.value, t.symbol), money(t.fee, t.symbol),
                     "" if t.pnl is None else money(t.pnl, t.symbol), t.reason])
    print(table(rows, ["Zeit", "Coin", "Art", "Preis", "Menge", "Wert", "Gebühr", "Gewinn", "Grund"]))


def positions_text(s: dict) -> str:
    if not s["positions"]:
        return "Bargeld"
    parts = []
    for sym, p in s["positions"].items():
        side = "long" if p["qty"] > 0 else "short"
        parts.append(f"{base(sym)} {side} {pct(abs(p['value']) / s['equity'], False)}")
    return ", ".join(parts)


def _live_bot(args) -> LiveBot:
    if LiveBot.exists(args.name):
        bot = LiveBot(args.name)
        print(f"Setze Bot '{args.name}' fort: {bot.title}")
        return bot
    strat = make_strategy(args.strategie, parse_params(args.param))
    costs = _costs(args)
    bot = LiveBot.create(args.name, symbols=_symbols(args, strat.multi), interval=args.intervall,
                         strategy=args.strategie, params=strat.params,
                         cash=costs["cash"], fee=costs["fee"], slippage=costs["slippage"],
                         stop_loss=costs["stop_loss"], short_rate=costs["short_rate"])
    print(f"Neuer Bot '{args.name}': {bot.title}, Startkapital {money(args.kapital, bot.symbols[0])}")
    return bot


def _report(bot: LiveBot):
    sym = bot.symbols[0]

    def report(s: dict):
        t = local(s["time"])
        for tr in s.get("new_trades", []):
            extra = "" if tr.pnl is None else f", Ergebnis {money(tr.pnl, tr.symbol)}"
            print(f"  >>> {tr.side} {de(tr.qty, 6)} {base(tr.symbol)} zu {price_str(tr.price, tr.symbol)} "
                  f"(Gebühr {money(tr.fee, tr.symbol)}{extra}) – {tr.reason}")
        if s.get("stop"):
            print(f"[{t}] STOP-LOSS ausgelöst")
        kurs = f"Kurs {price_str(s['prices'][sym], sym)} | " if len(bot.symbols) == 1 else ""
        print(f"[{t}] {bot.name}: {kurs}{positions_text(s)} | "
              f"Depot {money(s['equity'], sym)} ({pct(s['return'])}) | "
              f"Kaufen&Halten {base(sym)} {pct(s['hold_return'])}", flush=True)
    return report


def cmd_live(args):
    bot = _live_bot(args)
    print("Läuft mit Live-Kursen und Spielgeld. Beenden mit Strg+C (Stand bleibt gespeichert).\n")
    try:
        run_forever(bot, _report(bot), poll=args.pruefen)
    except KeyboardInterrupt:
        print("\nGestoppt. Weiter geht's mit demselben Befehl.")
        _status(bot)


def cmd_schritt(args):
    bot = _live_bot(args)
    _report(bot)(bot.step())


def cmd_status(args):
    if not LiveBot.exists(args.name):
        sys.exit(f"Kein Bot namens '{args.name}' in {runs_dir()} gefunden.")
    _status(LiveBot(args.name))


def _status(bot: LiveBot):
    from .live import _prices
    sym = bot.symbols[0]
    prices = _prices(bot.symbols)
    s = bot.summary(prices)
    st = bot.state
    print(f"\nBot '{bot.name}': {bot.title}")
    print(f"  gestartet      {local(st['created'])}")
    print(f"  Depotwert      {money(s['equity'], sym)}  ({pct(s['return'])})")
    print(f"  Kaufen&Halten  {money(s['hold_equity'], sym)}  ({pct(s['hold_return'])}, {base(sym)})")
    if len(bot.symbols) > 1:
        print(f"  Korb aller Coins          ({pct(s['basket_return'])})")
    print(f"  Bargeld        {money(s['cash'], sym)}")
    for p_sym, p in s["positions"].items():
        side = "long" if p["qty"] > 0 else "short"
        print(f"  Position       {de(abs(p['qty']), 6)} {base(p_sym)} {side}, "
              f"Einstieg {price_str(p['avg_price'], p_sym)}, jetzt {price_str(prices[p_sym], p_sym)}")
    print(f"  Gebühren       {money(s['fees'], sym)}")
    _print_trades(bot.broker.trades, limit=10)


def cmd_flotte(args):
    """Alle Bots aus der Konfigurationsdatei einen Schritt ausführen lassen."""
    from .report import write_fleet_report
    cfg = json.loads(Path(args.datei).read_text())
    cash = float(cfg.get("kapital", 10_000))
    names, failed = [], 0
    from . import live as live_mod
    all_symbols = sorted({s.upper() for b in cfg["bots"] for s in b["symbole"]})
    try:  # einmal für alle Bots: gleiche Kurse für alle in diesem Lauf
        live_mod.PRICE_SNAPSHOT.clear()
        live_mod.PRICE_SNAPSHOT.update(data.current_prices(all_symbols))
    except Exception as e:  # dann holt sich jeder Bot seine Kurse selbst
        print(f"! Gemeinsame Kurse nicht abrufbar: {e}")

    def load_or_create(b):
        name = b["name"]
        if LiveBot.exists(name):
            return LiveBot(name)
        stop = b.get("stop_loss")
        bot = LiveBot.create(name, symbols=b["symbole"], interval=b["intervall"],
                             strategy=b["strategie"], params=b.get("param", {}), cash=cash,
                             fee=0.001, slippage=0.0005, stop_loss=stop / 100 if stop else None,
                             short_rate=0.05)
        print(f"Neuer Bot '{name}': {bot.title}")
        return bot

    # 1. Durchgang: alle normalen Bots. 2. Durchgang: Bots, die auf die anderen schauen.
    normal = [b for b in cfg["bots"] if not STRATEGIES[b["strategie"]].meta]
    meta = [b for b in cfg["bots"] if STRATEGIES[b["strategie"]].meta]
    for b in normal + meta:
        name = b["name"]
        try:
            bot = load_or_create(b)
            if bot.strategy.meta:  # frisch von der Platte: der Stand nach diesem Lauf
                others = [LiveBot(o["name"]) for o in normal
                          if LiveBot.exists(o["name"]) and o.get("portfolio", True)]
                targets = live_mod.mirror_targets(others, bot.symbols)
                result = bot.step_to(targets, "Gegenteil der anderen Bots")
            else:
                result = bot.step()
            _report(bot)(result)
            names.append(name)
        except Exception as e:  # ein kaputter Bot soll die anderen nicht aufhalten
            failed += 1
            print(f"! Bot '{name}' fehlgeschlagen: {e}")
            traceback.print_exc()
            if LiveBot.exists(name):
                names.append(name)
    path = write_fleet_report([b for b in cfg["bots"] if b["name"] in names])
    print(f"\nBericht: {path}")
    if failed == len(cfg["bots"]):
        sys.exit("Alle Bots sind fehlgeschlagen.")


# ---------- Argumente ----------
def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python -m bot", description="Paper-Trading-Bot (nur Spielgeld)",
                                add_help=False)
    p.add_argument("-h", "--hilfe", action="help", help="Hilfe anzeigen")
    sub = p.add_subparsers(dest="cmd", required=True)

    def common(sp, strategie_default="sma_cross", allow_all=False):
        sp.add_argument("-h", "--hilfe", action="help", help="Hilfe anzeigen")
        sp.add_argument("--symbol", default=DEFAULT_SYMBOL, help="Handelspaar, z. B. BTCEUR, ETHEUR, SOLEUR")
        sp.add_argument("--coins", default=",".join(ROTATION_COINS),
                        help="Coins für die Rotation, mit Komma getrennt")
        sp.add_argument("--intervall", default="1h", choices=list(data.INTERVALS), help="Kerzenlänge")
        choices = [k for k, c in STRATEGIES.items() if not c.meta] + (["alle"] if allow_all else [])
        sp.add_argument("--strategie", default=strategie_default, choices=choices)
        sp.add_argument("--param", action="append", metavar="NAME=WERT",
                        help="Strategie-Parameter, z. B. --param fast=10 --param slow=30")
        sp.add_argument("--kapital", type=float, default=10_000, help="Startkapital (Spielgeld)")
        sp.add_argument("--gebuehr", type=float, default=0.1, help="Gebühr pro Order in %% (Binance: 0,1)")
        sp.add_argument("--slippage", type=float, default=0.05, help="Preisabweichung pro Order in %%")
        sp.add_argument("--leihgebuehr", type=float, default=5.0, help="Kosten für Shorts in %% pro Jahr")
        sp.add_argument("--stop-loss", type=float, default=None, help="Notausstieg bei X %% Verlust")

    sp = sub.add_parser("preise", add_help=False, help="Live-Kurse anzeigen")
    sp.add_argument("-h", "--hilfe", action="help")
    sp.add_argument("symbole", nargs="*")
    sp.set_defaults(func=cmd_preise)

    sp = sub.add_parser("strategien", add_help=False, help="Strategien erklären")
    sp.add_argument("-h", "--hilfe", action="help")
    sp.set_defaults(func=cmd_strategien)

    sp = sub.add_parser("backtest", add_help=False, help="Strategien auf alten Kursen testen")
    common(sp, "alle", allow_all=True)
    sp.add_argument("--tage", type=int, default=365, help="wie viele Tage zurück")
    sp.add_argument("--trades", type=int, default=0, help="die letzten N Trades anzeigen")
    sp.set_defaults(func=cmd_backtest)

    sp = sub.add_parser("optimieren", add_help=False, help="Parameter suchen + ehrlich testen")
    common(sp)
    sp.add_argument("--tage", type=int, default=730)
    sp.add_argument("--training", type=float, default=0.7, help="Anteil Trainingsdaten (0..1)")
    sp.add_argument("--ziel", default="sharpe", choices=["sharpe", "return", "cagr"],
                    help="wonach die beste Variante ausgewählt wird")
    sp.set_defaults(func=cmd_optimieren)

    for name, func, h in (("live", cmd_live, "Bot live mit Spielgeld laufen lassen"),
                          ("schritt", cmd_schritt, "einen einzelnen Live-Schritt ausführen")):
        sp = sub.add_parser(name, add_help=False, help=h)
        common(sp)
        sp.add_argument("--name", default="meinbot", help="Name des Bots (Ordner unter runs/)")
        if name == "live":
            sp.add_argument("--pruefen", type=float, default=30, help="Stop-Loss-Prüfung alle N Sekunden")
        sp.set_defaults(func=func)

    sp = sub.add_parser("status", add_help=False, help="Kontostand eines Live-Bots")
    sp.add_argument("-h", "--hilfe", action="help")
    sp.add_argument("--name", default="meinbot")
    sp.set_defaults(func=cmd_status)

    sp = sub.add_parser("flotte", add_help=False, help="alle Bots aus bots.json einen Schritt machen lassen")
    sp.add_argument("-h", "--hilfe", action="help")
    sp.add_argument("--datei", default=str(ROOT / "bots.json"), help="Konfigurationsdatei")
    sp.set_defaults(func=cmd_flotte)
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        args.func(args)
    except (data.DataError, ValueError) as e:
        sys.exit(f"Fehler: {e}")


if __name__ == "__main__":
    main()
