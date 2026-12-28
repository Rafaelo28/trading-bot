"""Tests für die Rechenlogik – laufen ohne Internet:  python -m pytest -q"""
import numpy as np
import pandas as pd
import pytest

from bot.backtest import compare, run_backtest
from bot.broker import PaperBroker
from bot.strategies import STRATEGIES, BuyAndHold, Rotation, make_strategy, parse_params


def candles(prices, freq="1h", start="2024-01-01"):
    idx = pd.date_range(start, periods=len(prices), freq=freq, tz="UTC")
    p = np.asarray(prices, dtype=float)
    return pd.DataFrame({"open": p, "high": p * 1.01, "low": p * 0.99, "close": p, "volume": 1.0}, index=idx)


def random_walk(n=1500, seed=1, freq="1h"):
    rng = np.random.default_rng(seed)
    return candles(100 * np.exp(np.cumsum(rng.normal(0, 0.01, n))), freq=freq)


# ---------- Broker: long ----------
def test_long_round_trip_with_fees():
    b = PaperBroker(1000, fee_rate=0.001, slippage=0.0)
    b.set_exposure("X", 1.0, {"X": 100}, "t1")
    assert b.cash == pytest.approx(0, abs=1e-9)
    assert b.qty("X") == pytest.approx(1000 / (100 * 1.001))
    t = b.close("X", 110, "t2")
    assert t.side == "VERKAUF" and b.qty("X") == 0
    assert t.pnl == pytest.approx(b.cash - 1000)
    assert b.fees_paid == pytest.approx(1000 - 1000 / 1.001 + t.fee)


def test_slippage_makes_round_trip_cost_money():
    b = PaperBroker(1000, fee_rate=0.0, slippage=0.001)
    b.set_exposure("X", 1.0, {"X": 100}, "t1")
    b.set_exposure("X", 0.0, {"X": 100}, "t2")
    assert b.cash < 1000


def test_no_tiny_rebalancing_when_already_positioned():
    b = PaperBroker(1000)
    b.set_exposure("X", 1.0, {"X": 100}, "t1")
    b.set_exposure("X", 1.0, {"X": 103}, "t2")
    assert len(b.trades) == 1


# ---------- Broker: short ----------
def test_short_profits_when_price_falls():
    b = PaperBroker(1000, fee_rate=0.001, slippage=0.0, short_rate=0.0)
    (t,) = b.set_exposure("X", -1.0, {"X": 100}, "t1")
    assert t.side == "LEERVERKAUF" and b.qty("X") == pytest.approx(-10)
    assert b.equity({"X": 80}) == pytest.approx(1000 - 1 + 200)
    t = b.close("X", 80, "t2")
    assert t.side == "EINDECKEN"
    assert t.pnl == pytest.approx(200 - 1 - 0.8)
    assert b.cash == pytest.approx(1000 + t.pnl)


def test_flip_from_long_to_short():
    b = PaperBroker(1000, fee_rate=0.0, slippage=0.0)
    b.set_exposure("X", 1.0, {"X": 100}, "t1")
    trades = b.set_exposure("X", -1.0, {"X": 100}, "t2")
    assert [t.side for t in trades] == ["VERKAUF", "LEERVERKAUF"]
    assert b.qty("X") == pytest.approx(-10)


def test_short_borrow_fee_per_year():
    b = PaperBroker(1000, fee_rate=0.0, slippage=0.0, short_rate=0.05)
    b.set_exposure("X", -1.0, {"X": 100}, "t1")
    b.charge_short_fees({"X": 100}, 365 * 24 * 60)
    assert b.equity({"X": 100}) == pytest.approx(950)


def test_state_roundtrip():
    b = PaperBroker(500)
    b.set_exposure("X", -1.0, {"X": 20}, "2024-01-01T00:00:00+00:00", "x")
    c = PaperBroker.from_dict(b.to_dict())
    assert c.qty("X") == b.qty("X") and c.cash == b.cash and c.trades == b.trades


# ---------- Backtest ----------
def test_buy_and_hold_tracks_price():
    df = candles(np.linspace(100, 200, 100))
    r = run_backtest(df, BuyAndHold(), cash=1000, fee=0.0, slippage=0.0)
    assert r.metrics["final"] == pytest.approx(1000 * 200 / df["open"].iloc[1])


def test_buy_and_hold_basket_splits_money():
    a, b = candles(np.full(50, 100.0)), candles(np.linspace(100, 300, 50))
    r = run_backtest({"A": a, "B": b}, BuyAndHold(), cash=1000, fee=0.0, slippage=0.0)
    assert r.metrics["final"] == pytest.approx(500 + 500 * 300 / b["open"].iloc[1])


def _all_strategy_inputs():
    single = {"A": random_walk()}
    multi = {"A": random_walk(seed=1), "B": random_walk(seed=2), "C": random_walk(seed=3)}
    return single, multi


@pytest.mark.parametrize("key", list(STRATEGIES))
def test_no_lookahead(key):
    """Das Signal einer Kerze darf sich nicht ändern, wenn später neue Kerzen dazukommen."""
    single, multi = _all_strategy_inputs()
    strat = STRATEGIES[key]()
    dfs = multi if strat.multi else single
    full = strat.weights(dfs)
    for cut in (400, 800, 1200):
        partial = strat.weights({s: df.iloc[:cut] for s, df in dfs.items()})
        pd.testing.assert_frame_equal(full.iloc[:cut], partial, check_names=False)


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


def test_long_short_profits_in_downtrend():
    df = candles(np.linspace(200, 100, 400))
    r = run_backtest(df, make_strategy("sma_ls", {"fast": 5, "slow": 20}), cash=1000,
                     fee=0.001, slippage=0.0005)
    assert r.metrics["final"] > 1300
    assert r.metrics["in_short"] > 0.9


def test_rotation_picks_strongest_coin():
    up = candles(np.linspace(100, 200, 120), freq="1D")
    down = candles(np.linspace(100, 50, 120), freq="1D")
    flat = candles(np.full(120, 100.0), freq="1D")
    w = Rotation(lookback=10, top=1, rebalance=1).weights({"UP": up, "DOWN": down, "FLAT": flat})
    assert (w["UP"].iloc[20:] == 1.0).all()
    assert (w[["DOWN", "FLAT"]].iloc[20:] == 0.0).all().all()


def test_rotation_goes_to_cash_when_all_fall():
    a = candles(np.linspace(100, 50, 60), freq="1D")
    b = candles(np.linspace(100, 70, 60), freq="1D")
    r = run_backtest({"A": a, "B": b}, Rotation(lookback=5, rebalance=1), cash=1000)
    assert r.metrics["final"] == pytest.approx(1000)
    assert not r.trades


def test_compare_adds_benchmarks():
    single, multi = _all_strategy_inputs()
    res = compare(multi, [Rotation(), make_strategy("sma_cross")])
    assert [r.short for r in res][:2] == ["buy_hold A", "buy_hold Korb"]
    assert len(res) == 4


def test_parse_params_and_validation():
    assert parse_params(["fast=10", "slow=30", "x=1,5"]) == {"fast": 10, "slow": 30, "x": 1.5}
    with pytest.raises(ValueError):
        make_strategy("sma_cross", {"fast": 50, "slow": 20})
    with pytest.raises(ValueError):
        make_strategy("sma_cross", {"gibtsnicht": 1})


def test_benchmark_ignores_stop_loss():
    df = candles([100] * 10 + [70, 60, 150])
    (hold,) = compare({"A": df}, [], cash=1000, fee=0.0, slippage=0.0, stop_loss=0.1)
    assert hold.metrics["final"] == pytest.approx(1500)


# ---------- Trend-Abstimmung (trend_mix / trend_korb) ----------
def test_trend_mix_votes_and_short_share():
    up = candles(100 * np.exp(np.linspace(0, 1, 400)), freq="1D")
    down = candles(100 * np.exp(np.linspace(0, -1, 400)), freq="1D")
    assert make_strategy("trend_mix", {"vol": 0}).target(up).iloc[-1] == 1.0
    assert make_strategy("trend_mix", {"vol": 0}).target(down).iloc[-1] == 0.0
    assert make_strategy("trend_mix", {"vol": 0, "short": 0.5}).target(down).iloc[-1] == -0.5


def test_trend_mix_shrinks_position_when_volatile():
    rng = np.random.default_rng(3)
    wild = candles(100 * np.exp(np.cumsum(0.004 + rng.normal(0, 0.06, 500))), freq="1D")
    w = make_strategy("trend_mix", {"vol": 0.5}).target(wild)
    w_raw = make_strategy("trend_mix", {"vol": 0}).target(wild)
    assert (w.abs() <= w_raw.abs() + 1e-12).all()
    assert (w[w_raw > 0] < w_raw[w_raw > 0]).all()  # ~115 % Schwankung/Jahr -> kleiner


def test_trend_korb_splits_money():
    dfs = {s: random_walk(seed=i, freq="1D") for i, s in enumerate("ABCDE")}
    w = make_strategy("trend_korb", {"short": 0.5}).weights(dfs)
    assert (w.abs() <= 0.2 + 1e-12).all().all()
    assert (w.abs().sum(axis=1) <= 1 + 1e-12).all()


@pytest.mark.parametrize("key", ["trend_mix", "trend_korb", "sma_ls", "breakout_ls", "rotation"])
def test_live_window_gives_same_signal(key):
    """Der Live-Bot sieht nur die letzten Kerzen – das Signal muss trotzdem
    dasselbe sein wie im Backtest mit der ganzen Geschichte."""
    strat = make_strategy(key)
    _, multi = _all_strategy_inputs()
    dfs = multi if strat.multi else {"A": multi["A"]}
    count = max(300, strat.warmup() * 2)
    full = strat.weights(dfs).iloc[-1]
    tail = strat.weights({s: df.iloc[-count:] for s, df in dfs.items()}).iloc[-1]
    pd.testing.assert_series_equal(full, tail, check_names=False)


def test_fleet_price_snapshot_is_shared(monkeypatch):
    from bot import live
    monkeypatch.setattr(live, "PRICE_SNAPSHOT", {"BTCEUR": 40000.0, "ETHEUR": 1300.0})
    monkeypatch.setattr(live.data, "current_price", lambda s: pytest.fail("kein Einzelabruf erwartet"))
    assert live._prices(["BTCEUR"]) == {"BTCEUR": 40000.0}
    assert live._prices(["ETHEUR", "BTCEUR"]) == {"ETHEUR": 1300.0, "BTCEUR": 40000.0}


# ---------- Gegen-Bot ----------
class _FakeBot:
    def __init__(self, symbols, broker):
        self.symbols, self.broker = symbols, broker


def test_mirror_takes_opposite_of_fleet(monkeypatch):
    from bot import live
    prices = {"BTCEUR": 100.0, "ETHEUR": 10.0}
    monkeypatch.setattr(live, "PRICE_SNAPSHOT", dict(prices))
    short = PaperBroker(1000, fee_rate=0.0, slippage=0.0)
    short.set_exposure("BTCEUR", -1.0, prices, "t")
    cash = PaperBroker(1000)
    fleet = [_FakeBot(["BTCEUR"], short), _FakeBot(["BTCEUR"], cash)]
    t = live.mirror_targets(fleet, ["BTCEUR", "ETHEUR"])
    assert t["BTCEUR"] == pytest.approx(0.5) and t["ETHEUR"] == 0.0


def test_mirror_never_uses_leverage(monkeypatch):
    from bot import live
    prices = {"BTCEUR": 100.0, "ETHEUR": 10.0}
    monkeypatch.setattr(live, "PRICE_SNAPSHOT", dict(prices))
    a = PaperBroker(1000, fee_rate=0.0, slippage=0.0)
    a.set_exposure("BTCEUR", 1.0, prices, "t")
    b = PaperBroker(1000, fee_rate=0.0, slippage=0.0)
    b.set_exposure("ETHEUR", -1.0, prices, "t")
    t = live.mirror_targets([_FakeBot(["BTCEUR"], a), _FakeBot(["ETHEUR"], b)], ["BTCEUR", "ETHEUR"])
    assert t == pytest.approx({"BTCEUR": -0.5, "ETHEUR": 0.5})
    assert sum(abs(v) for v in t.values()) <= 1 + 1e-12


def test_mirror_bot_steps_to_targets(monkeypatch, tmp_path):
    from bot import live
    monkeypatch.setenv("BOT_RUNS_DIR", str(tmp_path))
    monkeypatch.setattr(live, "PRICE_SNAPSHOT", {"BTCEUR": 100.0, "ETHEUR": 10.0})
    bot = live.LiveBot.create("gegen", symbols=["BTCEUR", "ETHEUR"], interval="1d", strategy="gegenteil",
                              params={}, cash=1000, fee=0.0, slippage=0.0, stop_loss=None)
    s = bot.step_to({"BTCEUR": 0.3}, "Test")
    assert s["positions"]["BTCEUR"]["value"] == pytest.approx(300)
    assert "ETHEUR" not in s["positions"]
    assert live.LiveBot("gegen").broker.qty("BTCEUR") == pytest.approx(3)


# ---------- Aktien & Gold: feste Mischung, Börsenzeiten, Yahoo-Daten ----------
def test_mischung_rebalances_back_to_target():
    a = candles(np.full(300, 100.0), freq="1D")
    b = candles(np.linspace(100, 200, 300), freq="1D")      # B verdoppelt sich
    r = run_backtest({"A": a, "B": b}, make_strategy("mischung", {"anteile": [0.5, 0.5]}),
                     cash=1000, fee=0.0, slippage=0.0)
    assert r.metrics["trades"] > 2                           # es wurde nachjustiert
    sells_b = [t for t in r.trades if t.symbol == "B" and t.side == "VERKAUF"]
    assert sells_b                                            # Gewinner wird teils verkauft
    with pytest.raises(ValueError):
        make_strategy("mischung", {"anteile": [0.8, 0.8]})  # mehr als 100 %


def test_etf_waits_for_market_hours(monkeypatch, tmp_path):
    from bot import live
    monkeypatch.setenv("BOT_RUNS_DIR", str(tmp_path))
    prices = {"BTCEUR": 100.0, "EUNL.DE": 50.0}
    monkeypatch.setattr(live, "PRICE_SNAPSHOT", dict(prices))
    df = candles(np.full(400, 100.0), freq="1D")
    monkeypatch.setattr(live.data, "latest_candles", lambda s, iv, n: df)
    is_open = {"v": False}
    monkeypatch.setattr(live.data, "market_open", lambda s: s == "BTCEUR" or is_open["v"])
    bot = live.LiveBot.create("mix", symbols=["EUNL.DE", "BTCEUR"], interval="1d", strategy="mischung",
                              params={"anteile": [0.6, 0.4]}, cash=1000, fee=0.0, slippage=0.0, stop_loss=None)
    bot.step()                                   # Börse zu: nur Bitcoin wird gekauft
    assert bot.broker.qty("BTCEUR") > 0 and bot.broker.qty("EUNL.DE") == 0
    assert "EUNL.DE" in bot.state["pending"]
    is_open["v"] = True
    bot.step()                                   # Börse auf: jetzt der ETF
    assert bot.broker.qty("EUNL.DE") * 50 == pytest.approx(600, rel=0.01)
    assert not bot.state["pending"]


def test_yahoo_candles_parse_and_drop_running_day(monkeypatch):
    from bot import data
    import time as _time
    now = _time.time()
    days = [now - 3 * 86400, now - 2 * 86400, now - 86400, now]
    fake = {"meta": {"exchangeTimezoneName": "Europe/Berlin",
                     "currentTradingPeriod": {"regular": {"start": now - 3600, "end": now + 3600}}},
            "timestamp": [int(t) for t in days],
            "indicators": {"quote": [{"open": [1, 2, 3, 4], "high": [1, 2, 3, 4], "low": [1, 2, 3, 4],
                                      "close": [1, 2, None, 4], "volume": [0, 0, 0, 0]}]}}
    monkeypatch.setattr(data, "_yahoo_chart", lambda s, p: fake)
    monkeypatch.setattr(data, "_yahoo_hist", {})
    df = data._yahoo_candles("TEST.DE", days=10)
    assert list(df["close"]) == [1.0, 2.0]       # Lücke raus, heutiger (laufender) Tag raus
    assert all(t.hour == 0 for t in df.index)    # Handelstag um 0 Uhr UTC
