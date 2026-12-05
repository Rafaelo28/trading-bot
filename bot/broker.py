"""Der Spielgeld-Broker (Paper Trading).

Simuliert ein Depot: Bargeld + eine Menge Coins. Jede Order kostet
Gebühren (Binance: 0,1 %) und Slippage (man bekommt nie exakt den
angezeigten Preis). Beides ist wichtig – viele Strategien sehen ohne
Gebühren toll aus und verlieren mit Gebühren Geld.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass

import pandas as pd

MIN_ORDER = 1.0  # kleinere Orders lohnen sich nicht


@dataclass
class Trade:
    time: str
    side: str            # "KAUF" oder "VERKAUF"
    price: float         # tatsächlicher Ausführungspreis (inkl. Slippage)
    qty: float           # Menge Coins
    value: float         # qty * price
    fee: float
    pnl: float | None    # Gewinn/Verlust (nur bei Verkauf, nach Gebühren)
    reason: str


class PaperBroker:
    def __init__(self, cash: float = 10_000.0, fee_rate: float = 0.001, slippage: float = 0.0005):
        self.cash = float(cash)
        self.fee_rate = float(fee_rate)
        self.slippage = float(slippage)
        self.qty = 0.0
        self.cost_basis = 0.0   # was die aktuelle Position gekostet hat (inkl. Gebühren)
        self.fees_paid = 0.0
        self.trades: list[Trade] = []

    # ---------- Zustand ----------
    def equity(self, price: float) -> float:
        """Gesamtwert des Depots zum Preis `price`."""
        return self.cash + self.qty * price

    @property
    def entry_price(self) -> float | None:
        """Durchschnittlicher Einstiegspreis pro Coin (inkl. Gebühren)."""
        return self.cost_basis / self.qty if self.qty > 0 else None

    def exposure(self, price: float) -> float:
        eq = self.equity(price)
        return self.qty * price / eq if eq > 0 else 0.0

    # ---------- Orders ----------
    def buy(self, amount: float, price: float, time, reason: str = "") -> Trade | None:
        """Für `amount` (Bargeld, inkl. Gebühr) Coins kaufen."""
        amount = min(float(amount), self.cash)
        if amount < MIN_ORDER:
            return None
        fill = price * (1 + self.slippage)
        fee = amount * self.fee_rate
        qty = (amount - fee) / fill
        self.cash -= amount
        self.qty += qty
        self.cost_basis += amount
        self.fees_paid += fee
        trade = Trade(_iso(time), "KAUF", fill, qty, qty * fill, fee, None, reason)
        self.trades.append(trade)
        return trade

    def sell(self, qty: float, price: float, time, reason: str = "") -> Trade | None:
        """`qty` Coins verkaufen."""
        qty = min(float(qty), self.qty)
        if qty <= 0 or qty * price < MIN_ORDER and qty < self.qty:
            return None
        fill = price * (1 - self.slippage)
        gross = qty * fill
        fee = gross * self.fee_rate
        basis = self.cost_basis * (qty / self.qty)
        pnl = gross - fee - basis
        self.cash += gross - fee
        self.qty -= qty
        self.cost_basis -= basis
        self.fees_paid += fee
        if self.qty <= 1e-12:
            self.qty, self.cost_basis = 0.0, 0.0
        trade = Trade(_iso(time), "VERKAUF", fill, qty, gross, fee, pnl, reason)
        self.trades.append(trade)
        return trade

    def set_exposure(self, target: float, price: float, time, reason: str = "",
                     tolerance: float = 0.02) -> Trade | None:
        """Depot so umschichten, dass `target` (0..1) des Werts in Coins steckt.
        Kleine Abweichungen (< tolerance) werden ignoriert, um Gebühren zu sparen."""
        target = min(max(float(target), 0.0), 1.0)
        eq = self.equity(price)
        if eq <= 0:
            return None
        if target == 0.0:
            return self.sell(self.qty, price, time, reason) if self.qty > 0 else None
        diff = target * eq - self.qty * price
        if abs(diff) < tolerance * eq:
            return None
        if diff > 0:
            return self.buy(diff, price, time, reason)
        return self.sell(-diff / price, price, time, reason)

    # ---------- Speichern / Laden ----------
    def to_dict(self) -> dict:
        return {
            "cash": self.cash, "qty": self.qty, "cost_basis": self.cost_basis,
            "fees_paid": self.fees_paid, "fee_rate": self.fee_rate, "slippage": self.slippage,
            "trades": [asdict(t) for t in self.trades],
        }

    @classmethod
    def from_dict(cls, d: dict) -> "PaperBroker":
        b = cls(d["cash"], d["fee_rate"], d["slippage"])
        b.qty, b.cost_basis, b.fees_paid = d["qty"], d["cost_basis"], d["fees_paid"]
        b.trades = [Trade(**t) for t in d.get("trades", [])]
        return b


def _iso(t) -> str:
    if isinstance(t, str):
        return t
    return pd.Timestamp(t).isoformat()
