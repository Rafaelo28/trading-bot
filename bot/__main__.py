"""Bedienung über die Kommandozeile:  python -m bot <befehl> --hilfe

Befehle:
  preise       aktuelle Live-Kurse anzeigen
  strategien   alle Strategien mit Erklärung
  backtest     Strategien auf vergangenen Kursen testen
  optimieren   Parameter suchen (mit ehrlichem Test auf unbekannten Daten)
  live         Bot mit Live-Kursen und Spielgeld laufen lassen (Strg+C beendet)
  schritt      genau einen Live-Schritt ausführen (für Zeitpläne / Cronjobs)
  status       Kontostand eines Live-Bots anzeigen
"""
from __future__ import annotations

import argparse
import math
import sys

import pandas as pd

from . import data
from .backtest import compare, optimize
from .live import LiveBot, run_forever
from .strategies import STRATEGIES, make_strategy, parse_params

DEFAULT_SYMBOL = "BTCEUR"


# ---------- Formatierung (deutsch) ----------
def _de(x: float, digits: int = 2) -> str:
    return f"{x:,.{digits}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def ccy(symbol: str) -> str:
    for q, sign in (("EUR", "€"), ("USDT", "USDT"), ("USDC", "USDC"), ("BTC", "BTC")):
        if symbol.endswith(q):
            return sign
    return ""


def base(symbol: str) -> str:
    for q in ("EUR", "USDT", "USDC", "FDUSD", "BTC", "ETH"):
        if symbol.endswith(q) and len(symbol) > len(q):
            return symbol[: -len(q)]
    return symbol


def money(x: float, symbol: str) -> str:
    return f"{_de(x)} {ccy(symbol)}".strip()


def price_str(x: float, symbol: str) -> str:
    digits = 2 if x >= 100 else 4 if x >= 1 else 6
    return f"{_de(x, digits)} {ccy(symbol)}".strip()


def pct(x: float) -> str:
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return "–"
    return f"{x * 100:+.1f} %".replace(".", ",")


def local(ts) -> str:
    return pd.Timestamp(ts).tz_convert("Europe/Berlin").strftime("%d.%m.%Y %H:%M")


def table(rows: list[list[str]], header: list[str]) -> str:
    widths = [max(len(str(r[i])) for r in [header, *rows]) for i in range(len(header))]
    line = lambda r: "  ".join(str(c).ljust(w) if i == 0 else str(c).rjust(w)
                               for i, (c, w) in enumerate(zip(r, widths)))
    out = [line(header), "  ".join("-" * w for w in widths)]
    out += [line(r) for r in rows]
    return "\n".join(out)


# ---------- Befehle ----------
def cmd_preise(args):
    symbols = [s.upper() for s in (args.symbole or ["BTCEUR", "ETHEUR", "SOLEUR", "XRPEUR", "BNBEUR"])]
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
        print()


def _costs(args) -> dict:
    return {"cash": args.kapital, "fee": args.gebuehr / 100, "slippage": args.slippage / 100,
            "stop_loss": args.stop_loss / 100 if args.stop_loss else None}


def _load(args, warmup: int) -> tuple[pd.DataFrame, pd.Timestamp]:
    minutes = data.interval_minutes(args.intervall)
    start = pd.Timestamp.now(tz="UTC") - pd.Timedelta(days=args.tage)
    load_from = start - pd.Timedelta(minutes=minutes * (warmup + 5))
    print(f"Lade {args.symbol} ({args.intervall}-Kerzen) ab {local(load_from)} ...", flush=True)
    df = data.load_history(args.symbol, args.intervall, load_from)
    print(f"{len(df):,} Kerzen geladen.\n".replace(",", "."))
    return df, start


def _result_rows(results, symbol):
    rows = []
    for r in results:
        m = r.metrics
        rows.append([r.short, money(m["final"], symbol), pct(m["return"]), pct(m["cagr"]),
                     pct(m["max_drawdown"]), _de(m["sharpe"]), str(m["round_trips"]),
                     pct(m["win_rate"]).lstrip("+"), money(m["fees"], symbol),
                     pct(m["in_market"]).lstrip("+")])
    return rows


RESULT_HEADER = ["Strategie", "Endwert", "Rendite", "pro Jahr", "max. Absturz", "Sharpe",
                 "Trades", "Treffer", "Gebühren", "investiert"]


def cmd_backtest(args):
    args.symbol = args.symbol.upper()
    params = parse_params(args.param)
    if args.strategie == "alle":
        if params:
            sys.exit("--param geht nur mit einer einzelnen Strategie.")
        strategies = [cls() for cls in STRATEGIES.values()]
    else:
        strategies = [make_strategy(args.strategie, params)]
    df, start = _load(args, max(s.warmup() for s in strategies))
    results = compare(df, strategies, start=start, **_costs(args))

    eq = results[0].equity
    print(f"Zeitraum: {local(eq.index[0])} bis {local(eq.index[-1])} "
          f"({_de(results[0].metrics['days'], 0)} Tage), Startkapital {money(args.kapital, args.symbol)}")
    print(f"Gebühr {_de(args.gebuehr, 2)} % pro Order, Slippage {_de(args.slippage, 2)} %"
          + (f", Stop-Loss {_de(args.stop_loss, 1)} %" if args.stop_loss else "") + "\n")
    print(table(_result_rows(results, args.symbol), RESULT_HEADER))

    hold = results[0].metrics["return"]
    best = max(results[1:], key=lambda r: r.metrics["return"], default=None)
    if best:
        diff = best.metrics["return"] - hold
        verdict = "schlägt" if diff > 0 else "liegt hinter"
        points = _de(abs(diff) * 100, 1)
        print(f"\nBeste Strategie: {best.short} – {verdict} Kaufen&Halten um {points} Prozentpunkte.")
    if args.trades and len(results) == 2:
        _print_trades(results[1].trades, args.symbol, limit=args.trades)


def cmd_optimieren(args):
    args.symbol = args.symbol.upper()
    cls = STRATEGIES[args.strategie]
    warm = max((v.warmup() for v in cls.variants()), default=cls().warmup())
    df, _ = _load(args, warm)
    n = sum(1 for _ in cls.variants())
    print(f"Teste {n} Varianten von {cls.key} auf {int(args.training * 100)} % der Daten ...\n")
    res = optimize(df, cls, train_frac=args.training, score=args.ziel, **_costs(args))

    tr0, tr1 = res["train_period"]
    te0, te1 = res["test_period"]
    print(f"TRAINING ({local(tr0)} – {local(tr1)}), Top 10 nach {args.ziel}:")
    print(f"  Kaufen&Halten im Training: {pct(res['train_hold'].metrics['return'])}\n")
    top = res["ranking"][:10]
    print(table(_result_rows([r for _, r in top], args.symbol), RESULT_HEADER))

    print(f"\nTEST auf unbekannten Daten ({local(te0)} – {local(te1)}):\n")
    rows = _result_rows([res["test_hold"], res["test_best"], res["test_default"]], args.symbol)
    rows[1][0] += "  <- Sieger aus Training"
    rows[2][0] += "  <- Standard"
    print(table(rows, RESULT_HEADER))
    best_train = top[0][1].metrics["return"]
    best_test = res["test_best"].metrics["return"]
    print(f"\nDer Trainings-Sieger machte im Training {pct(best_train)}, im Test {pct(best_test)}.")
    print("Nur das Test-Ergebnis ist aussagekräftig – das Training ist 'auswendig gelernt'.")


def _print_trades(trades, symbol, limit=20):
    if not trades:
        print("\nNoch keine Trades.")
        return
    print(f"\nLetzte {min(limit, len(trades))} von {len(trades)} Trades:")
    rows = []
    for t in trades[-limit:]:
        rows.append([local(t.time), t.side, price_str(t.price, symbol), _de(t.qty, 6),
                     money(t.value, symbol), money(t.fee, symbol),
                     "" if t.pnl is None else money(t.pnl, symbol), t.reason])
    print(table(rows, ["Zeit", "Art", "Preis", "Menge", "Wert", "Gebühr", "Gewinn", "Grund"]))


def _live_bot(args) -> LiveBot:
    if LiveBot.exists(args.name):
        bot = LiveBot(args.name)
        print(f"Setze Bot '{args.name}' fort: {bot.strategy.label} auf {bot.symbol} ({bot.interval})")
        return bot
    bot = LiveBot.create(args.name, symbol=args.symbol, interval=args.intervall,
                         strategy=args.strategie, params=parse_params(args.param),
                         **{k: v for k, v in _costs(args).items()})
    print(f"Neuer Bot '{args.name}': {bot.strategy.label} auf {bot.symbol} ({bot.interval}), "
          f"Startkapital {money(args.kapital, bot.symbol)}")
    return bot


def _report(bot: LiveBot):
    sym = bot.symbol

    def report(s: dict):
        t = local(s["time"])
        for tr in s.get("new_trades", []):
            extra = "" if tr.pnl is None else f", Ergebnis {money(tr.pnl, sym)}"
            print(f"  >>> {tr.side} {_de(tr.qty, 6)} {base(sym)} zu {price_str(tr.price, sym)} "
                  f"(Gebühr {money(tr.fee, sym)}{extra}) – {tr.reason}")
        if s.get("stop"):
            print(f"[{t}] STOP-LOSS ausgelöst bei {price_str(s['price'], sym)}")
        pos = "investiert" if s["qty"] > 0 else "Bargeld"
        sig = "" if "signal" not in s else f" | Signal {'KAUFEN' if s['signal'] > 0 else 'RAUS'}"
        print(f"[{t}] Kurs {price_str(s['price'], sym)}{sig} | {pos} | "
              f"Depot {money(s['equity'], sym)} ({pct(s['return'])}) | "
              f"Kaufen&Halten {pct(s['hold_return'])}", flush=True)
    return report


def cmd_live(args):
    args.symbol = args.symbol.upper()
    bot = _live_bot(args)
    print("Läuft mit Live-Kursen und Spielgeld. Beenden mit Strg+C (Stand bleibt gespeichert).\n")
    try:
        run_forever(bot, _report(bot), poll=args.pruefen)
    except KeyboardInterrupt:
        print("\nGestoppt. Weiter geht's mit demselben Befehl.")
        _status(bot)


def cmd_schritt(args):
    args.symbol = args.symbol.upper()
    bot = _live_bot(args)
    _report(bot)(bot.step())


def cmd_status(args):
    if not LiveBot.exists(args.name):
        sys.exit(f"Kein Bot namens '{args.name}' gefunden.")
    _status(LiveBot(args.name))


def _status(bot: LiveBot):
    sym = bot.symbol
    price = data.current_price(sym)
    s = bot.summary(price)
    st = bot.state
    print(f"\nBot '{bot.name}': {bot.strategy.label} auf {sym} ({bot.interval})")
    print(f"  gestartet      {local(st['created'])} zu {price_str(st['start_price'], sym)}")
    print(f"  Kurs jetzt     {price_str(price, sym)}")
    print(f"  Depotwert      {money(s['equity'], sym)}  ({pct(s['return'])})")
    print(f"  Kaufen&Halten  {money(s['hold_equity'], sym)}  ({pct(s['hold_return'])})")
    print(f"  Bargeld        {money(s['cash'], sym)}")
    if s["qty"] > 0:
        print(f"  Position       {_de(s['qty'], 6)} {base(sym)}, Einstieg {price_str(s['entry_price'], sym)}")
    print(f"  Gebühren       {money(s['fees'], sym)}")
    _print_trades(bot.broker.trades, sym, limit=10)


# ---------- Argumente ----------
def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python -m bot", description="Paper-Trading-Bot (nur Spielgeld)",
                                add_help=False)
    p.add_argument("-h", "--hilfe", action="help", help="Hilfe anzeigen")
    sub = p.add_subparsers(dest="cmd", required=True)

    def common(sp, strategie_default="sma_cross", allow_all=False):
        sp.add_argument("-h", "--hilfe", action="help", help="Hilfe anzeigen")
        sp.add_argument("--symbol", default=DEFAULT_SYMBOL, help="Handelspaar, z. B. BTCEUR, ETHEUR, SOLEUR")
        sp.add_argument("--intervall", default="1h", choices=list(data.INTERVALS), help="Kerzenlänge")
        choices = list(STRATEGIES) + (["alle"] if allow_all else [])
        sp.add_argument("--strategie", default=strategie_default, choices=choices)
        sp.add_argument("--param", action="append", metavar="NAME=WERT",
                        help="Strategie-Parameter, z. B. --param fast=10 --param slow=30")
        sp.add_argument("--kapital", type=float, default=10_000, help="Startkapital (Spielgeld)")
        sp.add_argument("--gebuehr", type=float, default=0.1, help="Gebühr pro Order in %% (Binance: 0,1)")
        sp.add_argument("--slippage", type=float, default=0.05, help="Preisabweichung pro Order in %%")
        sp.add_argument("--stop-loss", type=float, default=None, help="Notverkauf bei X %% Verlust")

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
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        args.func(args)
    except (data.DataError, ValueError) as e:
        sys.exit(f"Fehler: {e}")


if __name__ == "__main__":
    main()
