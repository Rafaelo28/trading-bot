"""Tests für Rechenlogik – laufen ohne Internet:  python -m pytest -q"""
import numpy as np
import pandas as pd
import pytest

from bot.backtest import run_backtest
from bot.broker import PaperBroker
from bot.strategies import STRATEGIES, BuyAndHold, make_strategy, parse_params


def candles(prices, freq="1h"):
    idx = pd.date_range("2024-01-01", periods=len(prices), freq=freq, tz="UTC")
    p = np.asarray(prices, dtype=float)
    return pd.DataFrame({"open": p, "high": p * 1.01, "low": p * 0.99, "close": p, "volume": 1.0}, index=idx)


def random_walk(n=1500, seed=1):
    rng = np.random.default_rng(seed)
    return candles(100 * np.exp(np.cumsum(rng.normal(0, 0.01, n))))


# ---------- Broker ----------
def test_buy_and_sell_with_fees():
    b = PaperBroker(1000, fee_rate=0.001, slippage=0.0)
    b.buy(1000, 100, "2024-01-01")
    assert b.cash == 0
    assert b.qty == pytest.approx(999 / 100)
    t = b.sell(b.qty, 110, "2024-01-02")
    assert b.qty == 0
    assert b.cash == pytest.approx(9.99 * 110 * 0.999)
    assert t.pnl == pytest.approx(b.cash - 1000)
    assert b.fees_paid == pytest.approx(1 + 9.99 * 110 * 0.001)


def test_slippage_makes_round_trip_cost_money():
    b = PaperBroker(1000, fee_rate=0.0, slippage=0.001)
    b.set_exposure(1.0, 100, "t1")
    b.set_exposure(0.0, 100, "t2")
    assert b.cash < 1000


def test_set_exposure_tolerance_avoids_tiny_trades():
    b = PaperBroker(1000, fee_rate=0.001, slippage=0.0005)
    b.set_exposure(1.0, 100, "t1")
    assert len(b.trades) == 1
    b.set_exposure(1.0, 100.5, "t2")  # schon investiert -> nichts tun
    assert len(b.trades) == 1


def test_state_roundtrip():
    b = PaperBroker(500)
    b.set_exposure(1.0, 20, "2024-01-01T00:00:00+00:00", "x")
    c = PaperBroker.from_dict(b.to_dict())
    assert c.qty == b.qty and c.cash == b.cash and c.trades == b.trades


# ---------- Backtest ----------
def test_buy_and_hold_tracks_price():
    df = candles(np.linspace(100, 200, 100))
    r = run_backtest(df, BuyAndHold(), cash=1000, fee=0.0, slippage=0.0)
    # Kauf zum Open der 2. Kerze (~101), Wert am Ende bei 200
    assert r.metrics["final"] == pytest.approx(1000 * 200 / df["open"].iloc[1])


@pytest.mark.parametrize("key", list(STRATEGIES))
def test_no_lookahead(key):
    """Das Signal einer Kerze darf sich nicht ändern, wenn später neue Kerzen dazukommen."""
    df = random_walk()
    strat = STRATEGIES[key]()
    full = strat.target(df)
    for cut in (400, 800, 1200):
        partial = strat.target(df.iloc[:cut])
        pd.testing.assert_series_equal(full.iloc[:cut], partial, check_names=False)


def test_stop_loss_limits_loss():
    df = candles([100] * 10 + [95, 80, 60, 50, 40])
    df.iloc[10, df.columns.get_loc("low")] = 85  # Kerze fällt intraday unter den Stop (90)
    r = run_backtest(df, BuyAndHold(), cash=1000, fee=0.0, slippage=0.0, stop_loss=0.1)
    stops = [t for t in r.trades if t.reason == "Stop-Loss"]
    assert len(stops) == 1 and stops[0].price == pytest.approx(90)
    assert r.metrics["final"] == pytest.approx(900)  # danach kein Wiedereinstieg


def test_stop_loss_gap_fills_at_open():
    df = candles([100] * 10 + [70, 60])  # Kurs springt unter den Stop
    r = run_backtest(df, BuyAndHold(), cash=1000, fee=0.0, slippage=0.0, stop_loss=0.1)
    assert r.metrics["final"] == pytest.approx(700)


def test_parse_params_and_validation():
    assert parse_params(["fast=10", "slow=30", "x=1,5"]) == {"fast": 10, "slow": 30, "x": 1.5}
    with pytest.raises(ValueError):
        make_strategy("sma_cross", {"fast": 50, "slow": 20})
    with pytest.raises(ValueError):
        make_strategy("sma_cross", {"gibtsnicht": 1})
