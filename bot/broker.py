"""Der Spielgeld-Broker (Paper Trading).

Simuliert ein Depot: Bargeld + Positionen in einem oder mehreren Coins.
- Long  (Menge > 0): Coins gekauft, man gewinnt, wenn der Kurs steigt.
- Short (Menge < 0): Coins geliehen und verkauft ("Leerverkauf"), man gewinnt,
  wenn der Kurs FÄLLT. Dafür zahlt man eine Leihgebühr pro Jahr.

Jede Order kostet Gebühren (Binance: 0,1 %) und Slippage (man bekommt nie
exakt den angezeigten Preis). Viele Strategien sehen ohne Kosten toll aus und
verlieren mit Kosten Geld.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass

import pandas as pd

MIN_ORDER = 1.0                 # kleinere Orders lohnen sich nicht
MINUTES_PER_YEAR = 365 * 24 * 60

SIDE_NAMES = {  # (kaufen?, eröffnen?) -> Name
    (True, True): "KAUF", (False, False): "VERKAUF",
    (False, True): "LEERVERKAUF", (True, False): "EINDECKEN",
}


@dataclass
class Trade:
    time: str
    symbol: str
    side: str            # KAUF, VERKAUF, LEERVERKAUF, EINDECKEN
    price: float         # Ausführungspreis (inkl. Slippage)
    qty: float           # Menge Coins (immer positiv)
    value: float         # qty * price
    fee: float
    pnl: float | None    # Gewinn/Verlust beim Schließen (nach allen Kosten)
    reason: str


@dataclass
class Position:
    qty: float = 0.0        # > 0 long, < 0 short
    avg_price: float = 0.0  # durchschnittlicher Einstiegspreis
    open_fees: float = 0.0  # bisher bezahlte Kosten dieser Position


class PaperBroker:
    def __init__(self, cash: float = 10_000.0, fee_rate: float = 0.001,
                 slippage: float = 0.0005, short_rate: float = 0.05):
        self.cash = float(cash)
        self.fee_rate = float(fee_rate)
        self.slippage = float(slippage)
        self.short_rate = float(short_rate)   # Leihgebühr pro Jahr für Shorts
        self.positions: dict[str, Position] = {}
        self.fees_paid = 0.0
        self.trades: list[Trade] = []

    # ---------- Zustand ----------
    def qty(self, symbol: str) -> float:
        p = self.positions.get(symbol)
        return p.qty if p else 0.0

    def avg_price(self, symbol: str) -> float | None:
        p = self.positions.get(symbol)
        return p.avg_price if p and p.qty else None

    def open_symbols(self) -> list[str]:
        return [s for s, p in self.positions.items() if p.qty]

    def equity(self, prices: dict[str, float]) -> float:
        """Gesamtwert: Bargeld + Wert aller Positionen (Shorts zählen negativ)."""
        return self.cash + sum(p.qty * prices[s] for s, p in self.positions.items() if p.qty)

    def exposure(self, symbol: str, prices: dict[str, float]) -> float:
        eq = self.equity(prices)
        return self.qty(symbol) * prices[symbol] / eq if eq > 0 else 0.0

    # ---------- Orders ----------
    def order(self, symbol: str, delta: float, price: float, time, reason: str = "") -> Trade | None:
        """`delta` Coins kaufen (> 0) oder verkaufen (< 0). Darf die Position
        nicht über null hinweg drehen – dafür set_exposure benutzen."""
        pos = self.positions.setdefault(symbol, Position())
        if delta == 0 or (pos.qty and pos.qty * (pos.qty + delta) < -1e-12):
            return None
        buy = delta > 0
        q = abs(delta)
        fill = price * (1 + self.slippage) if buy else price * (1 - self.slippage)
        notional = q * fill
        fee = notional * self.fee_rate
        self.cash += -notional - fee if buy else notional - fee
        self.fees_paid += fee

        opening = pos.qty == 0 or (pos.qty > 0) == buy
        pnl = None
        if opening:
            new_qty = pos.qty + delta
            pos.avg_price = (abs(pos.qty) * pos.avg_price + q * fill) / abs(new_qty)
            pos.open_fees += fee
            pos.qty = new_qty
        else:
            frac = min(q / abs(pos.qty), 1.0)
            direction = 1 if pos.qty > 0 else -1
            pnl = direction * (fill - pos.avg_price) * q - fee - pos.open_fees * frac
            pos.open_fees *= 1 - frac
            pos.qty += delta
            if abs(pos.qty) < 1e-12:
                self.positions[symbol] = Position()
        trade = Trade(_iso(time), symbol, SIDE_NAMES[(buy, opening)], fill, q, notional, fee, pnl, reason)
        self.trades.append(trade)
        return trade

    def close(self, symbol: str, price: float, time, reason: str = "") -> Trade | None:
        q = self.qty(symbol)
        return self.order(symbol, -q, price, time, reason) if q else None

    def set_exposure(self, symbol: str, target: float, prices: dict[str, float], time,
                     reason: str = "", band: float = 0.25) -> list[Trade]:
        """Position so anpassen, dass `target` (-1..1) des Depotwerts in `symbol` steckt.
        1 = voll long, -1 = voll short, 0 = raus. Liegt man schon in der richtigen
        Richtung, wird erst ab `band` (25 %) Abweichung nachjustiert – spart Gebühren."""
        target = min(max(float(target), -1.0), 1.0)
        price = prices[symbol]
        trades: list[Trade] = []
        q = self.qty(symbol)
        if q and (target == 0 or (q > 0) != (target > 0)):
            trades.append(self.close(symbol, price, time, reason))
            q = 0.0
        if target == 0:
            return trades
        eq = self.equity(prices)
        if eq <= 0:
            return trades
        diff = target * eq - q * price
        if q and abs(diff) < band * eq:
            return trades
        delta = diff / price
        if delta > 0 and q >= 0:  # Long kaufen geht nur mit vorhandenem Bargeld
            delta = min(delta, max(self.cash, 0.0) / (price * (1 + self.slippage) * (1 + self.fee_rate)))
        if abs(delta) * price < MIN_ORDER:
            return trades
        trades.append(self.order(symbol, delta, price, time, reason))
        return trades

    def charge_short_fees(self, prices: dict[str, float], minutes: float):
        """Leihgebühr für Short-Positionen für `minutes` Minuten abziehen."""
        if self.short_rate <= 0 or minutes <= 0:
            return
        for s, p in self.positions.items():
            if p.qty < 0:
                fee = -p.qty * prices[s] * self.short_rate * minutes / MINUTES_PER_YEAR
                self.cash -= fee
                self.fees_paid += fee
                p.open_fees += fee

    def stop_hit(self, symbol: str, price_low: float, price_high: float, stop: float) -> float | None:
        """Stop-Kurs, falls der Stop-Loss in [low, high] ausgelöst wurde, sonst None."""
        p = self.positions.get(symbol)
        if not p or not p.qty or not stop:
            return None
        if p.qty > 0 and price_low <= p.avg_price * (1 - stop):
            return p.avg_price * (1 - stop)
        if p.qty < 0 and price_high >= p.avg_price * (1 + stop):
            return p.avg_price * (1 + stop)
        return None

    # ---------- Speichern / Laden ----------
    def to_dict(self) -> dict:
        return {
            "cash": self.cash, "fee_rate": self.fee_rate, "slippage": self.slippage,
            "short_rate": self.short_rate, "fees_paid": self.fees_paid,
            "positions": {s: asdict(p) for s, p in self.positions.items() if p.qty},
            "trades": [asdict(t) for t in self.trades],
        }

    @classmethod
    def from_dict(cls, d: dict) -> "PaperBroker":
        b = cls(d["cash"], d["fee_rate"], d["slippage"], d.get("short_rate", 0.05))
        b.fees_paid = d["fees_paid"]
        b.positions = {s: Position(**p) for s, p in d.get("positions", {}).items()}
        b.trades = [Trade(**t) for t in d.get("trades", [])]
        return b


def _iso(t) -> str:
    if isinstance(t, str):
        return t
    return pd.Timestamp(t).isoformat()
