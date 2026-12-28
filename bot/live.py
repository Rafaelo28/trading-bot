"""Live-Paper-Trading: echte Live-Kurse, aber nur Spielgeld.

Der Bot merkt sich alles in <ordner>/<name>/:
  state.json   Kontostand, Positionen, Einstellungen
  trades.csv   jede Order
  equity.csv   Depotwert über die Zeit
Dadurch kann man ihn jederzeit stoppen und später weiterlaufen lassen.
Standard-Ordner ist runs/, änderbar mit der Umgebungsvariable BOT_RUNS_DIR.
"""
from __future__ import annotations

import csv
import json
import os
import time
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

from . import data
from .backtest import DEFAULT_BAND, align
from .broker import PaperBroker
from .strategies import make_strategy

ROOT = Path(__file__).resolve().parent.parent


def runs_dir() -> Path:
    d = Path(os.environ.get("BOT_RUNS_DIR", "runs"))
    return d if d.is_absolute() else ROOT / d


def _now() -> datetime:
    return datetime.now(timezone.utc)


class LiveBot:
    def __init__(self, name: str):
        self.name = name
        self.dir = runs_dir() / name
        self.state_path = self.dir / "state.json"
        self.state = json.loads(self.state_path.read_text())
        self.strategy = make_strategy(self.state["strategy"], self.state["params"])
        self.broker = PaperBroker.from_dict(self.state["broker"])

    # ---------- Anlegen / Laden ----------
    @staticmethod
    def exists(name: str) -> bool:
        return (runs_dir() / name / "state.json").exists()

    @classmethod
    def create(cls, name: str, *, symbols: list[str], interval: str, strategy: str, params: dict,
               cash: float, fee: float, slippage: float, stop_loss: float | None,
               short_rate: float = 0.05) -> "LiveBot":
        strat = make_strategy(strategy, params)  # prüft die Parameter
        symbols = [s.upper() for s in symbols]
        if not strat.multi and len(symbols) != 1:
            raise ValueError(f"{strategy} handelt genau einen Coin.")
        data.interval_minutes(interval)
        if strat.warmup() * 2 > 999:
            raise ValueError("Diese Parameter brauchen zu viele Kerzen für den Live-Modus.")
        prices = _prices(symbols)  # prüft auch, ob es die Symbole gibt
        d = runs_dir() / name
        d.mkdir(parents=True, exist_ok=True)
        state = {
            "name": name, "symbols": symbols, "interval": interval,
            "strategy": strategy, "params": strat.params, "stop_loss": stop_loss,
            "created": _now().isoformat(), "start_cash": cash, "start_prices": prices,
            "blocked": {}, "last_candle": None, "last_prices": prices,
            "last_update": _now().isoformat(),
            "broker": PaperBroker(cash, fee, slippage, short_rate).to_dict(),
        }
        (d / "state.json").write_text(json.dumps(state, indent=2))
        return cls(name)

    def save(self):
        self.state["broker"] = self.broker.to_dict()
        tmp = self.state_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.state, indent=2))
        tmp.replace(self.state_path)

    # ---------- Eigenschaften ----------
    @property
    def symbols(self) -> list[str]:
        return self.state["symbols"]

    @property
    def interval(self) -> str:
        return self.state["interval"]

    @property
    def title(self) -> str:
        coins = ", ".join(self.symbols)
        return f"{self.strategy.label} auf {coins} ({self.interval})"

    # ---------- Handeln ----------
    def check_stops(self, prices: dict[str, float]) -> list[str]:
        """Stop-Loss mit den aktuellen Preisen prüfen. Gibt die verkauften Symbole zurück."""
        sl = self.state.get("stop_loss")
        hit = []
        for s in self.symbols:
            q = self.broker.qty(s)
            if sl and q and self.broker.stop_hit(s, prices[s], prices[s], sl) is not None:
                self.broker.close(s, prices[s], _now(), "Stop-Loss")
                self.state["blocked"][s] = 1 if q > 0 else -1
                hit.append(s)
        return hit

    def _charge_fees(self, prices: dict[str, float]):
        last = datetime.fromisoformat(self.state["last_update"])
        self.broker.charge_short_fees(prices, (_now() - last).total_seconds() / 60)
        self.state["last_update"] = _now().isoformat()

    def step(self) -> dict:
        """Einen Schritt ausführen: Kurse holen, Signal berechnen, ggf. handeln."""
        count = max(300, self.strategy.warmup() * 2)
        candles = align({s: data.latest_candles(s, self.interval, count) for s in self.symbols})
        prices = _prices(self.symbols)
        n_before = len(self.broker.trades)
        self._charge_fees(prices)
        self.check_stops(prices)

        last_closed = next(iter(candles.values())).index[-1]
        new_candle = self.state["last_candle"] != last_closed.isoformat()
        weights = self.strategy.weights(candles).reindex(columns=self.symbols).fillna(0.0).iloc[-1]
        if new_candle:
            want = {}
            for s in self.symbols:
                w = float(weights[s])
                b = self.state["blocked"].get(s, 0)
                if b and w * b <= 0:
                    self.state["blocked"].pop(s)
                want[s] = 0.0 if s in self.state["blocked"] else w
            # Ziele merken; gehandelt wird je Wert, sobald seine Börse offen ist
            self.state["pending"] = want
            self.state["last_candle"] = last_closed.isoformat()
        self._apply_pending(prices)

        self._log_new_trades(n_before)
        self.state["last_prices"] = prices
        self._log_equity(prices)
        self.save()
        return {"time": _now(), "prices": prices, "weights": weights.to_dict(),
                "new_candle": new_candle, "new_trades": self.broker.trades[n_before:],
                **self.summary(prices)}

    def _apply_pending(self, prices: dict[str, float]):
        """Offene Ziele umsetzen – Krypto sofort, Börsen-ETFs nur zu Börsenzeiten.
        Ein Ziel bleibt gemerkt, bis es erreicht ist (z. B. wenn erst ein ETF-Verkauf
        am Morgen das Bargeld für einen Kauf freimacht)."""
        pending = self.state.get("pending") or {}
        open_syms = [s for s in self.symbols if s in pending and data.market_open(s)]
        if not open_syms:
            return
        band = getattr(self.strategy, "band", DEFAULT_BAND)
        eq = self.broker.equity(prices)
        for s in sorted(open_syms, key=lambda s: pending[s] * eq - self.broker.qty(s) * prices[s]):
            self.broker.set_exposure(s, pending[s], prices, _now(), f"Signal {self.strategy.short}", band)
        eq = self.broker.equity(prices)
        for s in open_syms:
            q = self.broker.qty(s)
            gap = abs(pending[s] * eq - q * prices[s])
            if (pending[s] == 0 and q == 0) or gap < max(min(band, 1.0) * eq, 1.0):
                pending.pop(s)
        self.state["pending"] = pending

    def step_to(self, targets: dict[str, float], reason: str, band: float = 0.05) -> dict:
        """Einen Schritt mit vorgegebenen Zielgewichten (z. B. für den Gegen-Bot)."""
        prices = _prices(self.symbols)
        n_before = len(self.broker.trades)
        self._charge_fees(prices)
        eq = self.broker.equity(prices)
        want = {s: float(targets.get(s, 0.0)) for s in self.symbols}
        for s in sorted(self.symbols, key=lambda s: want[s] * eq - self.broker.qty(s) * prices[s]):
            self.broker.set_exposure(s, want[s], prices, _now(), reason, band)
        self._log_new_trades(n_before)
        self.state["last_prices"] = prices
        self._log_equity(prices)
        self.save()
        return {"time": _now(), "prices": prices, "weights": want, "new_candle": False,
                "new_trades": self.broker.trades[n_before:], **self.summary(prices)}

    def summary(self, prices: dict[str, float]) -> dict:
        start_cash = self.state["start_cash"]
        start = self.state["start_prices"]
        eq = self.broker.equity(prices)
        bench = self.symbols[0]
        hold = start_cash * prices[bench] / start[bench]
        basket = start_cash * sum(prices[s] / start[s] for s in self.symbols) / len(self.symbols)
        return {
            "equity": eq, "return": eq / start_cash - 1,
            "hold_equity": hold, "hold_return": hold / start_cash - 1,
            "basket_return": basket / start_cash - 1,
            "cash": self.broker.cash, "fees": self.broker.fees_paid,
            "positions": {s: {"qty": self.broker.qty(s), "avg_price": self.broker.avg_price(s),
                              "value": self.broker.qty(s) * prices[s]}
                          for s in self.broker.open_symbols()},
            "blocked": dict(self.state["blocked"]),
        }

    # ---------- Protokolle ----------
    def _log_new_trades(self, since: int):
        new = self.broker.trades[since:]
        if not new:
            return
        path = self.dir / "trades.csv"
        write_header = not path.exists()
        with path.open("a", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(asdict(new[0])))
            if write_header:
                w.writeheader()
            for t in new:
                w.writerow(asdict(t))

    def _log_equity(self, prices: dict[str, float]):
        s = self.summary(prices)
        path = self.dir / "equity.csv"
        write_header = not path.exists()
        exposure = sum(p["value"] for p in s["positions"].values()) / s["equity"] if s["equity"] > 0 else 0
        with path.open("a", newline="") as f:
            w = csv.writer(f)
            if write_header:
                w.writerow(["time", "equity", "hold", "cash", "exposure", "price"])
            w.writerow([_now().isoformat(timespec="seconds"), round(s["equity"], 2),
                        round(s["hold_equity"], 2), round(s["cash"], 2), round(exposure, 3),
                        prices[self.symbols[0]]])


def fleet_exposure(bots: list["LiveBot"], symbols: list[str]) -> dict[str, float]:
    """Gesamtposition aller Bots je Coin, als Anteil am Gesamtdepot aller Bots.
    -0.28 heißt: Alle zusammen setzen 28 % ihres Geldes auf fallende Kurse."""
    total_eq, net = 0.0, {s: 0.0 for s in symbols}
    for bot in bots:
        prices = _prices(bot.symbols)
        total_eq += bot.broker.equity(prices)
        for s in bot.symbols:
            if s in net:
                net[s] += bot.broker.qty(s) * prices[s]
    if total_eq <= 0:
        return {s: 0.0 for s in symbols}
    return {s: v / total_eq for s, v in net.items()}


def mirror_targets(bots: list["LiveBot"], symbols: list[str]) -> dict[str, float]:
    """Das Gegenteil der Flotte, ohne Hebel (zusammen höchstens 100 % des Depots)."""
    t = {s: max(-1.0, min(1.0, -v)) for s, v in fleet_exposure(bots, symbols).items()}
    gross = sum(abs(v) for v in t.values())
    return {s: v / gross for s, v in t.items()} if gross > 1 else t


# Gemeinsame Momentaufnahme der Kurse für einen Flotten-Lauf: Alle Bots rechnen
# dann mit exakt denselben Preisen, z. B. für den Vergleich "Bitcoin gehalten".
PRICE_SNAPSHOT: dict[str, float] = {}


def _prices(symbols: list[str]) -> dict[str, float]:
    if PRICE_SNAPSHOT and all(s in PRICE_SNAPSHOT for s in symbols):
        return {s: PRICE_SNAPSHOT[s] for s in symbols}
    if len(symbols) == 1:
        return {symbols[0]: data.current_price(symbols[0])}
    return data.current_prices(symbols)


def seconds_until_next_candle(interval: str, delay: float = 3.0) -> float:
    """Wie lange bis die aktuelle Kerze schließt (+ kleine Pause, damit Binance sie hat)."""
    step = data.interval_ms(interval)
    now = data.now_ms()
    return ((now // step + 1) * step - now) / 1000 + delay


def run_forever(bot: LiveBot, report, poll: float = 30.0):
    """Endlosschleife: zu jedem Kerzenschluss handeln, dazwischen Stop-Loss prüfen.
    `report(dict)` wird nach jedem Schritt aufgerufen (Ausgabe im Terminal)."""
    report(bot.step())
    while True:
        deadline = time.time() + seconds_until_next_candle(bot.interval)
        while time.time() < deadline:
            time.sleep(min(poll, max(0.0, deadline - time.time())))
            if bot.state.get("stop_loss") and bot.broker.open_symbols() and time.time() < deadline:
                try:
                    prices = _prices(bot.symbols)
                    n = len(bot.broker.trades)
                    bot._charge_fees(prices)
                    if bot.check_stops(prices):
                        bot._log_new_trades(n)
                        bot.save()
                        report({"time": _now(), "prices": prices, "stop": True,
                                "new_trades": bot.broker.trades[n:], **bot.summary(prices)})
                except data.DataError as e:
                    print(f"  ! Kurs nicht abrufbar: {e}")
        try:
            report(bot.step())
        except data.DataError as e:
            print(f"  ! Schritt übersprungen, Daten nicht erreichbar: {e}")
