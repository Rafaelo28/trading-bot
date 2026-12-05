"""Backtest: Die Strategie auf vergangenen Kursen laufen lassen.

Ablauf pro Kerze (wie in echt):
  1. Kerze schließt -> Strategie entscheidet anhand der Daten BIS JETZT
  2. Die Order wird zum Eröffnungskurs der NÄCHSTEN Kerze ausgeführt
So kann der Bot nie "in die Zukunft schauen".
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from .broker import PaperBroker, Trade
from .strategies import BuyAndHold, Strategy

MINUTES_PER_YEAR = 365 * 24 * 60  # Krypto wird rund um die Uhr gehandelt


@dataclass
class BacktestResult:
    label: str
    short: str
    start_cash: float
    equity: pd.Series
    trades: list[Trade]
    metrics: dict = field(default_factory=dict)


def run_backtest(df: pd.DataFrame, strategy: Strategy, *, start=None, cash: float = 10_000.0,
                 fee: float = 0.001, slippage: float = 0.0005,
                 stop_loss: float | None = None) -> BacktestResult:
    """Strategie über die Kerzen in `df` laufen lassen.

    start:     ab welcher Kerze (Zeitpunkt) gezählt wird; alles davor dient nur
               dem "Aufwärmen" der Indikatoren.
    stop_loss: z. B. 0.05 = Notverkauf, wenn der Kurs 5 % unter den Einstieg fällt.
               Danach wird erst wieder gekauft, wenn die Strategie zwischendurch
               einmal "raus" gesagt hat.
    """
    targets = strategy.target(df).fillna(0.0).clip(0.0, 1.0).to_numpy()
    first = 1 if start is None else max(1, int(df.index.searchsorted(pd.Timestamp(start))))
    if first >= len(df):
        raise ValueError("Zu wenige Kerzen für den Backtest.")

    o, h, l, c = (df[k].to_numpy() for k in ("open", "high", "low", "close"))
    idx = df.index
    broker = PaperBroker(cash, fee, slippage)
    blocked = False
    equity = np.empty(len(df) - first + 1)
    in_market = np.zeros(len(df) - first + 1, dtype=bool)
    equity[0] = cash

    for j, i in enumerate(range(first, len(df)), start=1):
        signal = targets[i - 1]                   # Entscheidung der letzten Kerze
        if blocked and signal <= 0:
            blocked = False
        want = 0.0 if blocked else signal
        broker.set_exposure(want, o[i], idx[i], "Signal")

        if stop_loss and broker.qty > 0:
            stop_price = broker.entry_price * (1 - stop_loss)
            if l[i] <= stop_price:
                broker.set_exposure(0.0, min(o[i], stop_price), idx[i], "Stop-Loss")
                blocked = True

        in_market[j] = broker.qty > 0
        equity[j] = broker.equity(c[i])

    eq = pd.Series(equity, index=idx[first - 1:])
    result = BacktestResult(strategy.label, strategy.short, cash, eq, broker.trades)
    result.metrics = compute_metrics(eq, broker.trades, cash, broker.fees_paid, in_market[1:])
    return result


def compute_metrics(eq: pd.Series, trades: list[Trade], start_cash: float,
                    fees_paid: float, in_market: np.ndarray) -> dict:
    final = float(eq.iloc[-1])
    span_minutes = (eq.index[-1] - eq.index[0]).total_seconds() / 60
    years = span_minutes / MINUTES_PER_YEAR
    rets = eq.pct_change().dropna()
    periods_per_year = len(rets) / years if years > 0 else 0
    std = float(rets.std()) if len(rets) > 1 else 0.0
    sells = [t for t in trades if t.side == "VERKAUF" and t.pnl is not None]
    wins = [t for t in sells if t.pnl > 0]
    drawdown = eq / eq.cummax() - 1
    return {
        "final": final,
        "return": final / start_cash - 1,
        "cagr": (final / start_cash) ** (1 / years) - 1 if years > 0 and final > 0 else float("nan"),
        "max_drawdown": float(drawdown.min()),
        "sharpe": float(rets.mean()) / std * math.sqrt(periods_per_year) if std > 0 else 0.0,
        "trades": len(trades),
        "round_trips": len(sells),
        "win_rate": len(wins) / len(sells) if sells else float("nan"),
        "fees": fees_paid,
        "in_market": float(in_market.mean()) if len(in_market) else 0.0,
        "days": span_minutes / 1440,
    }


def compare(df: pd.DataFrame, strategies: list[Strategy], **kwargs) -> list[BacktestResult]:
    """Mehrere Strategien auf denselben Daten; Kaufen&Halten kommt immer dazu."""
    if not any(isinstance(s, BuyAndHold) for s in strategies):
        strategies = [BuyAndHold(), *strategies]
    return [run_backtest(df, s, **kwargs) for s in strategies]


def optimize(df: pd.DataFrame, strategy_cls: type[Strategy], *, train_frac: float = 0.7,
             score: str = "sharpe", **kwargs) -> dict:
    """Parameter auf dem ersten Teil der Daten (Training) suchen und dann auf dem
    unbekannten Rest (Test) prüfen. Nur das Test-Ergebnis zählt wirklich –
    auf dem Training sieht fast immer irgendeine Einstellung toll aus
    ("Overfitting")."""
    variants = list(strategy_cls.variants())
    if not variants:
        variants = [strategy_cls()]
    warm = max(v.warmup() for v in variants)
    split = int(len(df) * train_frac)
    if split - warm < 50 or len(df) - split < 50:
        raise ValueError("Zu wenige Kerzen – bitte mehr Tage laden.")
    train = df.iloc[:split]
    train_start = df.index[warm]
    test_start = df.index[split]

    rows = []
    for v in variants:
        r = run_backtest(train, v, start=train_start, **kwargs)
        rows.append((v, r))
    rows.sort(key=lambda vr: _score(vr[1].metrics, score), reverse=True)

    best = rows[0][0]
    default = strategy_cls()
    test_best = run_backtest(df, best, start=test_start, **kwargs)
    test_default = run_backtest(df, default, start=test_start, **kwargs)
    test_hold = run_backtest(df, BuyAndHold(), start=test_start, **kwargs)
    train_hold = run_backtest(train, BuyAndHold(), start=train_start, **kwargs)
    return {
        "train_period": (train_start, df.index[split - 1]),
        "test_period": (test_start, df.index[-1]),
        "ranking": rows,
        "train_hold": train_hold,
        "best": best,
        "test_best": test_best,
        "test_default": test_default,
        "test_hold": test_hold,
    }


def _score(m: dict, score: str) -> float:
    v = m.get(score, float("nan"))
    return -1e9 if v is None or (isinstance(v, float) and math.isnan(v)) else v
