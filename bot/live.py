"""Live-Paper-Trading: echte Live-Kurse, aber nur Spielgeld.

Der Bot merkt sich alles in runs/<name>/:
  state.json   Kontostand, Position, Einstellungen
  trades.csv   jede Order
  equity.csv   Depotwert über die Zeit
Dadurch kann man ihn jederzeit stoppen und später weiterlaufen lassen.
"""
from __future__ import annotations

import csv
import json
import time
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

from . import data
from .broker import PaperBroker
from .strategies import make_strategy

RUNS_DIR = Path(__file__).resolve().parent.parent / "runs"


def _now() -> datetime:
    return datetime.now(timezone.utc)


class LiveBot:
    def __init__(self, name: str):
        self.name = name
        self.dir = RUNS_DIR / name
        self.state_path = self.dir / "state.json"
        self.state = json.loads(self.state_path.read_text())
        self.strategy = make_strategy(self.state["strategy"], self.state["params"])
        self.broker = PaperBroker.from_dict(self.state["broker"])

    # ---------- Anlegen / Laden ----------
    @staticmethod
    def exists(name: str) -> bool:
        return (RUNS_DIR / name / "state.json").exists()

    @classmethod
    def create(cls, name: str, *, symbol: str, interval: str, strategy: str, params: dict,
               cash: float, fee: float, slippage: float, stop_loss: float | None) -> "LiveBot":
        strat = make_strategy(strategy, params)  # prüft die Parameter
        data.interval_minutes(interval)
        if strat.warmup() * 2 > 999:
            raise ValueError("Diese Parameter brauchen zu viele Kerzen für den Live-Modus.")
        price = data.current_price(symbol)  # prüft auch, ob es das Symbol gibt
        d = RUNS_DIR / name
        d.mkdir(parents=True, exist_ok=True)
        state = {
            "name": name, "symbol": symbol.upper(), "interval": interval,
            "strategy": strategy, "params": strat.params, "stop_loss": stop_loss,
            "created": _now().isoformat(), "start_cash": cash, "start_price": price,
            "blocked": False, "last_candle": None, "last_price": price,
            "last_update": _now().isoformat(),
            "broker": PaperBroker(cash, fee, slippage).to_dict(),
        }
        (d / "state.json").write_text(json.dumps(state, indent=2))
        return cls(name)

    def save(self):
        self.state["broker"] = self.broker.to_dict()
        tmp = self.state_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.state, indent=2))
        tmp.replace(self.state_path)

    # ---------- Handeln ----------
    @property
    def symbol(self) -> str:
        return self.state["symbol"]

    @property
    def interval(self) -> str:
        return self.state["interval"]

    def check_stop(self, price: float) -> bool:
        """Stop-Loss mit dem aktuellen Preis prüfen. True = verkauft."""
        sl = self.state.get("stop_loss")
        if not sl or self.broker.qty <= 0:
            return False
        if price <= self.broker.entry_price * (1 - sl):
            n = len(self.broker.trades)
            self.broker.set_exposure(0.0, price, _now(), "Stop-Loss")
            self.state["blocked"] = True
            self._log_new_trades(n)
            return True
        return False

    def step(self) -> dict:
        """Einen Schritt ausführen: Kurs holen, Signal berechnen, ggf. handeln."""
        candles = data.latest_candles(self.symbol, self.interval, max(300, self.strategy.warmup() * 2))
        price = data.current_price(self.symbol)
        n_before = len(self.broker.trades)
        stopped = self.check_stop(price)

        last_closed = candles.index[-1].isoformat()
        new_candle = self.state["last_candle"] != last_closed
        signal = float(self.strategy.target(candles).fillna(0.0).iloc[-1])
        if new_candle and not stopped:
            if self.state["blocked"] and signal <= 0:
                self.state["blocked"] = False
            want = 0.0 if self.state["blocked"] else signal
            self.broker.set_exposure(want, price, _now(), f"Signal {self.strategy.label}")
            self.state["last_candle"] = last_closed

        self._log_new_trades(n_before if not stopped else len(self.broker.trades))
        self.state["last_price"] = price
        self.state["last_update"] = _now().isoformat()
        self._log_equity(price)
        self.save()
        return {
            "time": _now(), "price": price, "signal": signal, "new_candle": new_candle,
            "candle": candles.index[-1], "new_trades": self.broker.trades[n_before:],
            **self.summary(price),
        }

    def summary(self, price: float) -> dict:
        start_cash = self.state["start_cash"]
        eq = self.broker.equity(price)
        hold = start_cash * price / self.state["start_price"]
        return {
            "equity": eq, "return": eq / start_cash - 1,
            "hold_equity": hold, "hold_return": hold / start_cash - 1,
            "cash": self.broker.cash, "qty": self.broker.qty,
            "entry_price": self.broker.entry_price, "fees": self.broker.fees_paid,
            "blocked": self.state["blocked"],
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

    def _log_equity(self, price: float):
        path = self.dir / "equity.csv"
        write_header = not path.exists()
        with path.open("a", newline="") as f:
            w = csv.writer(f)
            if write_header:
                w.writerow(["time", "price", "equity", "qty", "cash"])
            w.writerow([_now().isoformat(), price, round(self.broker.equity(price), 2),
                        self.broker.qty, round(self.broker.cash, 2)])


def seconds_until_next_candle(interval: str, delay: float = 3.0) -> float:
    """Wie lange bis die aktuelle Kerze schließt (+ kleine Pause, damit Binance sie hat)."""
    step = data.interval_ms(interval)
    now = data.now_ms()
    next_close = (now // step + 1) * step
    return (next_close - now) / 1000 + delay


def run_forever(bot: LiveBot, report, poll: float = 30.0):
    """Endlosschleife: zu jedem Kerzenschluss handeln, dazwischen Stop-Loss prüfen.
    `report(dict)` wird nach jedem Schritt aufgerufen (Ausgabe im Terminal)."""
    report(bot.step())
    while True:
        wait = seconds_until_next_candle(bot.interval)
        deadline = time.time() + wait
        while time.time() < deadline:
            time.sleep(min(poll, max(0.0, deadline - time.time())))
            if bot.state.get("stop_loss") and bot.broker.qty > 0 and time.time() < deadline:
                try:
                    price = data.current_price(bot.symbol)
                    n = len(bot.broker.trades)
                    if bot.check_stop(price):
                        bot.save()
                        report({"time": _now(), "price": price, "stop": True,
                                "new_trades": bot.broker.trades[n:], **bot.summary(price)})
                except data.DataError as e:
                    print(f"  ! Kurs nicht abrufbar: {e}")
        try:
            report(bot.step())
        except data.DataError as e:
            print(f"  ! Schritt übersprungen, Daten nicht erreichbar: {e}")
