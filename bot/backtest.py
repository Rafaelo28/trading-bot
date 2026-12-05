"""Backtest: Die Strategie auf vergangenen Kursen laufen lassen.

Ablauf pro Kerze (wie in echt):
  1. Kerze schließt -> Strategie entscheidet anhand der Daten BIS JETZT
  2. Die Order wird zum Eröffnungskurs der NÄCHSTEN Kerze ausgeführt
So kann der Bot nie "in die Zukunft schauen".
Funktioniert mit einem Coin oder mehreren gleichzeitig (Rotation).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from .broker import MINUTES_PER_YEAR, PaperBroker, Trade
from .strategies import BuyAndHold, Strategy

DEFAULT_BAND = 0.25


@dataclass
class BacktestResult:
    label: str
    short: str
    start_cash: float
    equity: pd.Series
    trades: list[Trade]
    metrics: dict = field(default_factory=dict)


def align(dfs: dict[str, pd.DataFrame]) -> dict[str, pd.DataFrame]:
    """Nur Zeitpunkte behalten, die es bei allen Coins gibt."""
    idx = None
    for df in dfs.values():
        idx = df.index if idx is None else idx.intersection(df.index)
    return {s: df.loc[idx] for s, df in dfs.items()}


def _as_dict(data, symbol: str) -> dict[str, pd.DataFrame]:
    return data if isinstance(data, dict) else {symbol: data}


def run_backtest(data, strategy: Strategy, *, symbol: str = "COIN", start=None,
                 cash: float = 10_000.0, fee: float = 0.001, slippage: float = 0.0005,
                 stop_loss: float | None = None, short_rate: float = 0.05) -> BacktestResult:
    """Strategie über die Kerzen laufen lassen.

    data:      Kerzen eines Coins (DataFrame) oder {Symbol: Kerzen} für mehrere
    start:     ab welchem Zeitpunkt gezählt wird; alles davor dient nur dem
               "Aufwärmen" der Indikatoren
    stop_loss: z. B. 0.05 = Notausstieg bei 5 % Verlust gegenüber dem Einstieg.
               Danach geht der Bot erst wieder in dieselbe Richtung, wenn die
               Strategie zwischendurch einmal "raus" gesagt hat.
    """
    dfs = align(_as_dict(data, symbol))
    syms = list(dfs)
    idx = dfs[syms[0]].index
    n, k = len(idx), len(syms)
    W = strategy.weights(dfs).reindex(index=idx, columns=syms).fillna(0.0).clip(-1, 1).to_numpy()
    O, H, L, C = (np.column_stack([dfs[s][col].to_numpy() for s in syms])
                  for col in ("open", "high", "low", "close"))
    first = 1 if start is None else max(1, int(idx.searchsorted(pd.Timestamp(start))))
    if first >= n:
        raise ValueError("Zu wenige Kerzen für den Backtest.")
    minutes = float(np.median(np.diff(idx.asi8))) / 60e9 if n > 1 else 0.0
    band = getattr(strategy, "band", DEFAULT_BAND)

    broker = PaperBroker(cash, fee, slippage, short_rate)
    blocked = np.zeros(k)          # Richtung, die nach einem Stop gesperrt ist
    m = n - first + 1
    equity = np.empty(m)
    in_market = np.zeros(m, dtype=bool)
    in_short = np.zeros(m, dtype=bool)
    equity[0] = cash
    bust = False

    for j, i in enumerate(range(first, n), start=1):
        t = idx[i]
        prices = dict(zip(syms, O[i]))
        want = W[i - 1].copy()
        for a in range(k):
            if blocked[a] and want[a] * blocked[a] <= 0:
                blocked[a] = 0
            if blocked[a] or bust:
                want[a] = 0.0
        if k == 1:
            broker.set_exposure(syms[0], want[0], prices, t, "Signal", band)
        else:  # erst verkaufen, dann kaufen (braucht das Bargeld)
            eq = broker.equity(prices)
            for a in sorted(range(k), key=lambda a: want[a] * eq - broker.qty(syms[a]) * O[i, a]):
                broker.set_exposure(syms[a], want[a], prices, t, "Signal", band)

        if stop_loss:
            for a, s in enumerate(syms):
                stop = broker.stop_hit(s, L[i, a], H[i, a], stop_loss)
                if stop is not None:
                    q = broker.qty(s)
                    fill = min(O[i, a], stop) if q > 0 else max(O[i, a], stop)
                    broker.close(s, fill, t, "Stop-Loss")
                    blocked[a] = 1 if q > 0 else -1

        close_prices = dict(zip(syms, C[i]))
        broker.charge_short_fees(close_prices, minutes)
        eq = broker.equity(close_prices)
        if eq <= 0 and not bust:  # pleite: alles schließen, nicht weiterhandeln
            for s in broker.open_symbols():
                broker.close(s, close_prices[s], t, "Pleite")
            bust = True
            eq = broker.equity(close_prices)
        equity[j] = eq
        qs = [broker.qty(s) for s in syms]
        in_market[j] = any(qs)
        in_short[j] = any(q < 0 for q in qs)

    eq_series = pd.Series(equity, index=idx[first - 1:])
    result = BacktestResult(strategy.label, strategy.short, cash, eq_series, broker.trades)
    result.metrics = compute_metrics(eq_series, broker.trades, cash, broker.fees_paid,
                                     in_market[1:], in_short[1:])
    return result


def compute_metrics(eq: pd.Series, trades: list[Trade], start_cash: float, fees_paid: float,
                    in_market: np.ndarray, in_short: np.ndarray | None = None) -> dict:
    final = float(eq.iloc[-1])
    span_minutes = (eq.index[-1] - eq.index[0]).total_seconds() / 60
    years = span_minutes / MINUTES_PER_YEAR
    rets = eq.pct_change().dropna()
    periods_per_year = len(rets) / years if years > 0 else 0
    std = float(rets.std()) if len(rets) > 1 else 0.0
    closes = [t for t in trades if t.pnl is not None]
    wins = [t for t in closes if t.pnl > 0]
    drawdown = eq / eq.cummax() - 1
    return {
        "final": final,
        "return": final / start_cash - 1,
        "cagr": (final / start_cash) ** (1 / years) - 1 if years > 0 and final > 0 else float("nan"),
        "max_drawdown": float(drawdown.min()),
        "sharpe": float(rets.mean()) / std * math.sqrt(periods_per_year) if std > 0 else 0.0,
        "trades": len(trades),
        "round_trips": len(closes),
        "win_rate": len(wins) / len(closes) if closes else float("nan"),
        "fees": fees_paid,
        "in_market": float(in_market.mean()) if len(in_market) else 0.0,
        "in_short": float(in_short.mean()) if in_short is not None and len(in_short) else 0.0,
        "days": span_minutes / 1440,
    }


def benchmarks(dfs: dict[str, pd.DataFrame], **kwargs) -> list[BacktestResult]:
    """Kaufen & Halten des ersten Coins, bei mehreren Coins zusätzlich ein
    gleich verteilter Korb aus allen. Ohne Stop-Loss: reines Halten."""
    kwargs = {k: v for k, v in kwargs.items() if k != "stop_loss"}
    syms = list(dfs)
    out = []
    r = run_backtest({syms[0]: dfs[syms[0]]}, BuyAndHold(), **kwargs)
    if len(syms) > 1:
        r.label = r.short = f"buy_hold {syms[0]}"
    out.append(r)
    if len(syms) > 1:
        r = run_backtest(dfs, BuyAndHold(), **kwargs)
        r.label = r.short = "buy_hold Korb"
        out.append(r)
    return out


def compare(dfs: dict[str, pd.DataFrame], strategies: list[Strategy], **kwargs) -> list[BacktestResult]:
    """Mehrere Strategien auf denselben Daten; Kaufen&Halten kommt immer dazu.
    Ein-Coin-Strategien handeln den ersten Coin aus `dfs`."""
    syms = list(dfs)
    results = benchmarks(dfs, **kwargs)
    for s in strategies:
        if isinstance(s, BuyAndHold):
            continue
        results.append(run_backtest(dfs if s.multi else {syms[0]: dfs[syms[0]]}, s, **kwargs))
    return results


def optimize(dfs: dict[str, pd.DataFrame], strategy_cls: type[Strategy], *, train_frac: float = 0.7,
             score: str = "sharpe", **kwargs) -> dict:
    """Parameter auf dem ersten Teil der Daten (Training) suchen und dann auf dem
    unbekannten Rest (Test) prüfen. Nur das Test-Ergebnis zählt wirklich –
    auf dem Training sieht fast immer irgendeine Einstellung toll aus
    ("Overfitting")."""
    if not strategy_cls.multi:
        first = next(iter(dfs))
        dfs = {first: dfs[first]}
    dfs = align(dfs)
    variants = list(strategy_cls.variants()) or [strategy_cls()]
    warm = max(v.warmup() for v in variants)
    idx = next(iter(dfs.values())).index
    split = int(len(idx) * train_frac)
    if split - warm < 50 or len(idx) - split < 50:
        raise ValueError("Zu wenige Kerzen – bitte mehr Tage laden.")
    train = {s: df.iloc[:split] for s, df in dfs.items()}
    train_start, test_start = idx[warm], idx[split]

    rows = [(v, run_backtest(train, v, start=train_start, **kwargs)) for v in variants]
    rows.sort(key=lambda vr: _score(vr[1].metrics, score), reverse=True)
    best = rows[0][0]
    return {
        "train_period": (train_start, idx[split - 1]),
        "test_period": (test_start, idx[-1]),
        "ranking": rows,
        "train_hold": benchmarks(train, start=train_start, **kwargs)[0],
        "best": best,
        "test_best": run_backtest(dfs, best, start=test_start, **kwargs),
        "test_default": run_backtest(dfs, strategy_cls(), start=test_start, **kwargs),
        "test_hold": benchmarks(dfs, start=test_start, **kwargs),
    }


def _score(m: dict, score: str) -> float:
    v = m.get(score, float("nan"))
    return -1e9 if v is None or (isinstance(v, float) and math.isnan(v)) else v
