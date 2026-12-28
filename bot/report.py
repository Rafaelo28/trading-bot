"""Bericht über alle Live-Bots: STATUS.md (Tabelle) + chart.svg (Depotwert-Verlauf).

Wird nach jedem `python -m bot flotte` neu geschrieben und ist auf GitHub direkt
lesbar (auch in der GitHub-App).
"""
from __future__ import annotations

import math
from datetime import datetime, timezone
from pathlib import Path
from xml.sax.saxutils import escape

import pandas as pd

from .fmt import base, de, local, money, pct, price_str
from .live import LiveBot, runs_dir

# Reihenfolge und Farben aus der geprüften Kategorie-Palette (hell / dunkel)
SERIES_LIGHT = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
SERIES_DARK = ["#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b", "#0aac23", "#9887ef", "#eb6263"]
BENCH_LIGHT, BENCH_DARK = "#8f8f8f", "#7a7a7a"


def _read_equity(path: Path) -> pd.DataFrame:
    if not path.exists():
        return pd.DataFrame(columns=["equity", "hold"])
    df = pd.read_csv(path)
    df.index = pd.to_datetime(df["time"], utc=True, format="ISO8601")
    return df[["equity", "hold"]].astype(float)


def _nice_ticks(lo: float, hi: float, n: int = 5) -> list[float]:
    if hi <= lo:
        hi = lo + 1
    raw = (hi - lo) / n
    mag = 10 ** math.floor(math.log10(raw))
    step = next(m * mag for m in (1, 2, 2.5, 5, 10) if m * mag >= raw)
    start = math.floor(lo / step) * step
    ticks, v = [], start
    while v <= hi + step * 0.5:
        ticks.append(round(v, 6))
        v += step
    return ticks


def _thin(df: pd.DataFrame, max_points: int = 600) -> pd.DataFrame:
    if len(df) <= max_points:
        return df
    k = math.ceil(len(df) / max_points)
    return pd.concat([df.iloc[::k], df.iloc[[-1]]]).loc[lambda d: ~d.index.duplicated()]


def equity_chart_svg(series: list[tuple[str, pd.Series]], bench: tuple[str, pd.Series] | None,
                     width: int = 800, height: int = 400) -> str:
    """Liniendiagramm: Depotwert jedes Bots über die Zeit, Bitcoin-halten in Grau."""
    all_series = [(n, s) for n, s in series if len(s)] + ([bench] if bench is not None and len(bench[1]) else [])
    if sum(len(s) for _, s in all_series) < 2 or max(len(s) for _, s in all_series) < 2:
        return ""
    char_w = 7.0
    pad_l, pad_r = 64, 24
    # Legende umbrechen
    items = [(n, i) for i, (n, _) in enumerate(series)] + ([(bench[0], -1)] if bench else [])
    rows, row, x = [], [], 0.0
    for name, i in items:
        w = 22 + len(name) * char_w + 18
        if row and x + w > width - pad_l - pad_r:
            rows.append(row)
            row, x = [], 0.0
        row.append((name, i, x))
        x += w
    rows.append(row)
    pad_t = 20 + 20 * len(rows) + 12
    pad_b = 34
    plot_w, plot_h = width - pad_l - pad_r, height - pad_t - pad_b

    t0 = min(s.index[0] for _, s in all_series)
    t1 = max(s.index[-1] for _, s in all_series)
    span = max((t1 - t0).total_seconds(), 1.0)
    lo = min(float(s.min()) for _, s in all_series)
    hi = max(float(s.max()) for _, s in all_series)
    ticks = _nice_ticks(lo, hi)
    y_lo, y_hi = ticks[0], ticks[-1]

    def X(t):
        return pad_l + (t - t0).total_seconds() / span * plot_w

    def Y(v):
        return pad_t + (1 - (v - y_lo) / (y_hi - y_lo)) * plot_h

    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" '
           f'height="{height}" font-family="system-ui, -apple-system, \'Segoe UI\', sans-serif" '
           f'role="img" aria-label="Depotwert der Spielgeld-Bots über die Zeit">']
    css = [".bg{fill:#ffffff}.grid{stroke:#e7e7e7}.axis{stroke:#c2c2c2}.t{fill:#666666;font-size:12px}"
           ".ring{stroke:#ffffff}" + f".b{{stroke:{BENCH_LIGHT}}}.bf{{fill:{BENCH_LIGHT}}}"]
    dark = [".bg{fill:#191919}.grid{stroke:#303030}.axis{stroke:#474747}.t{fill:#9c9c9c}.ring{stroke:#191919}"
            + f".b{{stroke:{BENCH_DARK}}}.bf{{fill:{BENCH_DARK}}}"]
    for i in range(len(series)):
        j = i % len(SERIES_LIGHT)
        css.append(f".s{i}{{stroke:{SERIES_LIGHT[j]}}}.f{i}{{fill:{SERIES_LIGHT[j]}}}")
        dark.append(f".s{i}{{stroke:{SERIES_DARK[j]}}}.f{i}{{fill:{SERIES_DARK[j]}}}")
    out.append("<style>" + "".join(css) + "@media (prefers-color-scheme: dark){" + "".join(dark) + "}</style>")
    out.append(f'<rect class="bg" x="0" y="0" width="{width}" height="{height}" rx="8"/>')

    # Legende (Linien-Schlüssel + Name in Textfarbe)
    for r, row in enumerate(rows):
        ly = 22 + r * 20
        for name, i, lx in row:
            cls = "b" if i < 0 else f"s{i}"
            x0 = pad_l + lx
            out.append(f'<line class="{cls}" x1="{x0:.1f}" y1="{ly - 4}" x2="{x0 + 16:.1f}" y2="{ly - 4}" '
                       f'stroke-width="2" stroke-linecap="round"/>')
            out.append(f'<text class="t" x="{x0 + 22:.1f}" y="{ly}">{escape(name)}</text>')

    # Raster und Achsen
    for v in ticks:
        y = Y(v)
        cls = "axis" if v == y_lo else "grid"
        out.append(f'<line class="{cls}" x1="{pad_l}" y1="{y:.1f}" x2="{width - pad_r}" y2="{y:.1f}" stroke-width="1"/>')
        out.append(f'<text class="t" x="{pad_l - 8}" y="{y + 4:.1f}" text-anchor="end" '
                   f'style="font-variant-numeric:tabular-nums">{de(v, 0)} €</text>')
    n_x = 5
    fmt = "%d.%m. %H:%M" if span < 3 * 86400 else "%d.%m."
    for k in range(n_x + 1):
        t = t0 + pd.Timedelta(seconds=span * k / n_x)
        anchor = "start" if k == 0 else "end" if k == n_x else "middle"
        label = t.tz_convert("Europe/Berlin").strftime(fmt)
        out.append(f'<text class="t" x="{X(t):.1f}" y="{height - 12}" text-anchor="{anchor}">{label}</text>')

    # Linien: zuerst Vergleich (grau, hinten), dann die Bots
    def poly(s: pd.Series, cls: str):
        pts = " ".join(f"{X(t):.1f},{Y(v):.1f}" for t, v in s.items())
        out.append(f'<polyline class="{cls}" fill="none" stroke-width="2" stroke-linejoin="round" '
                   f'stroke-linecap="round" points="{pts}"/>')

    if bench is not None and len(bench[1]) > 1:
        poly(bench[1], "b")
    for i, (_, s) in enumerate(series):
        if len(s) > 1:
            poly(s, f"s{i}")
    for i, (_, s) in enumerate(series):  # Endpunkte mit Ring
        if len(s):
            out.append(f'<circle class="f{i} ring" cx="{X(s.index[-1]):.1f}" cy="{Y(s.iloc[-1]):.1f}" '
                       f'r="4" stroke-width="2"/>')
    out.append("</svg>")
    return "\n".join(out)


def _positions(summary: dict) -> str:
    """z. B. 'BTC short 35 %' oder 'ETH, SOL long 30 %' (Anteil am Depot)."""
    eq = summary["equity"]
    parts = []
    for side, sign in (("long", 1), ("short", -1)):
        pos = {s: p for s, p in summary["positions"].items() if (p["qty"] > 0) == (sign > 0)}
        if pos and eq > 0:
            share = sum(abs(p["value"]) for p in pos.values()) / eq
            parts.append(f"{', '.join(base(s) for s in pos)} {side} {de(share * 100, 0)} %")
    return "; ".join(parts) or "Bargeld"


def _gain(amount: float, ratio: float) -> str:
    """z. B. '+123,45 € (+1,2 %)' – genauer Gewinn oder Verlust."""
    return f"{'+' if amount >= 0.005 else ''}{money(amount)} ({pct(ratio)})"


def _group_section(cfgs: list[dict], out_dir: Path, chart_name: str, trades: list,
                   totals: dict) -> list[str]:
    """Tabelle + Diagramm für eine Gruppe von Bots."""
    rows, series = [], []
    bench = None
    for cfg in cfgs:
        name = cfg["name"]
        if not LiveBot.exists(name):
            continue
        bot = LiveBot(name)
        prices = bot.state["last_prices"]
        s = bot.summary(prices)
        eq = _read_equity(bot.dir / "equity.csv")
        series.append((name, _thin(eq["equity"])))
        if bench is None and len(eq):
            bench = (f"{base(bot.symbols[0])} halten", _thin(eq["hold"]))
        start = bot.state["start_cash"]
        rows.append([f"**{name}**", cfg.get("beschreibung", bot.strategy.title),
                     money(s["equity"]), _gain(s["equity"] - start, s["return"]),
                     f"{_gain(s['hold_equity'] - start, s['hold_return'])} {base(bot.symbols[0])}",
                     _positions(s), str(len(bot.broker.trades))])
        if cfg.get("portfolio", True):  # Vergleichs-Bots zählen nicht zum Portfolio
            totals["n"] += 1
            totals["start"] += start
            totals["equity"] += s["equity"]
            totals["fees"] += s["fees"]
            totals["since"] = min(totals["since"] or bot.state["created"], bot.state["created"])
        for t in bot.broker.trades:
            trades.append((t.time, name, t))
    if not rows:
        return []
    svg = equity_chart_svg(series, bench)
    md = []
    if svg:
        (out_dir / chart_name).write_text(svg)
        md += [f"![Depotwert der Bots über die Zeit]({chart_name})", ""]
    else:
        md += ["_Der Verlauf erscheint, sobald ein paar Stunden Daten gesammelt sind._", ""]
    md += ["| Bot | Strategie | Depot | Gewinn / Verlust | Einfach halten | Position | Trades |",
           "|---|---|---:|---:|---:|---|---:|"]
    md += ["| " + " | ".join(r) + " |" for r in rows]
    return md + [""]


def write_fleet_report(bot_cfgs: list[dict]) -> Path:
    """STATUS.md + Diagramme für alle Bots schreiben. Bots mit demselben Feld
    "gruppe" in bots.json bekommen eine gemeinsame Tabelle und ein Diagramm."""
    out_dir = runs_dir()
    out_dir.mkdir(parents=True, exist_ok=True)
    groups: dict[str, list[dict]] = {}
    for cfg in bot_cfgs:
        groups.setdefault(cfg.get("gruppe", ""), []).append(cfg)

    now = datetime.now(timezone.utc)
    md = ["# 🤖 Spielgeld-Bots – Live-Stand", "",
          f"Stand: **{local(now)} Uhr** · wird etwa stündlich automatisch aktualisiert · "
          "alles nur **Spielgeld** (Start je 10.000 €)", ""]
    trades: list = []
    totals = {"n": 0, "start": 0.0, "equity": 0.0, "fees": 0.0, "since": None}
    sections = []
    for k, (title, cfgs) in enumerate(groups.items()):
        chart_name = "chart.svg" if k == 0 else f"chart-{k + 1}.svg"
        section = _group_section(cfgs, out_dir, chart_name, trades, totals)
        if section and title:
            sections += [f"## {title}", ""]
        sections += section
    if totals["start"]:
        gain = totals["equity"] - totals["start"]
        since = local(pd.Timestamp(totals["since"]).to_pydatetime())
        md += [f"**Mein Portfolio ({totals['n']} Bots) seit {since} Uhr: "
               f"{_gain(gain, gain / totals['start'])}** "
               f"· Startgeld {money(totals['start'])}, jetzt {money(totals['equity'])}, "
               f"davon schon {money(totals['fees'])} Gebühren bezahlt. "
               "Die Bots unter „Nur zum Vergleich“ zählen nicht mit.", ""]
    md += sections
    md += ["**Gewinn / Verlust:** genau so viel hat der Bot seit seinem Start verdient oder verloren, "
           "nach allen Gebühren. Keine Hochrechnung, nur echte Live-Kurse. "
           "**Einfach halten:** was dieselben 10.000 € gebracht hätten, wenn man zum selben "
           "Zeitpunkt einfach den ersten Wert des Bots gekauft und liegen gelassen hätte "
           "(bei Krypto-Bots Bitcoin, bei den Aktien-Bots den MSCI World). "
           "Ein Bot ist nur gut, wenn er das schlägt. "
           "**Aktien & Gold** werden nur zu Börsenzeiten (Xetra, Mo–Fr 9–17:30 Uhr) gehandelt.", ""]
    trades.sort(key=lambda x: x[0], reverse=True)
    md += ["## Letzte Trades", ""]
    if trades:
        md += ["| Zeit | Bot | Art | Coin | Preis | Ergebnis |", "|---|---|---|---|---:|---:|"]
        for time, name, t in trades[:15]:
            res = "" if t.pnl is None else money(t.pnl)
            md.append(f"| {local(time)} | {name} | {t.side} | {base(t.symbol)} | "
                      f"{price_str(t.price, t.symbol)} | {res} |")
    else:
        md.append("_Noch keine Trades._")
    md += ["", "LEERVERKAUF = Wette auf fallende Kurse, EINDECKEN = diese Wette beenden.", ""]
    path = out_dir / "STATUS.md"
    path.write_text("\n".join(md))
    return path
