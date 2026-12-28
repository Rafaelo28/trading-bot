"""Zahlen und Zeiten auf Deutsch formatieren."""
from __future__ import annotations

import math

import pandas as pd


def de(x: float, digits: int = 2) -> str:
    return f"{x:,.{digits}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def ccy(symbol: str) -> str:
    if "." in symbol:          # Börsen-ETF an der Xetra (in Euro)
        return "€"
    for q, sign in (("EUR", "€"), ("USDT", "USDT"), ("USDC", "USDC"), ("BTC", "BTC")):
        if symbol.endswith(q):
            return sign
    return ""


NAMES = {"EUNL.DE": "MSCI World", "SXR8.DE": "S&P 500", "EXS1.DE": "DAX", "4GLD.DE": "Gold"}


def base(symbol: str) -> str:
    if symbol in NAMES:
        return NAMES[symbol]
    for q in ("EUR", "USDT", "USDC", "FDUSD", "BTC", "ETH"):
        if symbol.endswith(q) and len(symbol) > len(q):
            return symbol[: -len(q)]
    return symbol


def money(x: float, symbol: str = "EUR") -> str:
    return f"{de(x)} {ccy(symbol)}".strip()


def price_str(x: float, symbol: str) -> str:
    digits = 2 if x >= 100 else 4 if x >= 1 else 6
    return f"{de(x, digits)} {ccy(symbol)}".strip()


def pct(x: float | None, sign: bool = True) -> str:
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return "–"
    s = f"{x * 100:+.1f} %" if sign else f"{x * 100:.1f} %"
    return s.replace(".", ",")


def local(ts) -> str:
    return pd.Timestamp(ts).tz_convert("Europe/Berlin").strftime("%d.%m.%Y %H:%M")


def table(rows: list[list[str]], header: list[str]) -> str:
    widths = [max(len(str(r[i])) for r in [header, *rows]) for i in range(len(header))]

    def line(r):
        return "  ".join(str(c).ljust(w) if i == 0 else str(c).rjust(w)
                         for i, (c, w) in enumerate(zip(r, widths)))
    out = [line(header), "  ".join("-" * w for w in widths)]
    out += [line(r) for r in rows]
    return "\n".join(out)
