# Projektwissen: Trading-Bot

## Wichtig vom Nutzer
- **Nur Spielgeld (Paper Trading).** Niemals echtes Geld, keine echten Börsen-Orders,
  keine API-Keys für echte Konten einbauen.
- Der Nutzer ist Einsteiger und möchte, dass alles **auf Deutsch und verständlich
  erklärt** wird. Ziel: gemeinsam ausprobieren, wie viel Plus ein Bot machen kann.
- Ehrlich bleiben: Ergebnisse immer gegen Kaufen & Halten vergleichen, Gebühren und
  Overfitting mitdenken.

## Technik
- Python 3, Abhängigkeiten: requests, pandas, numpy (pytest für Tests).
- Daten: Binance Public Market Data `https://data-api.binance.vision/api/v3`
  (kein Key). `api.binance.com` ist aus der Cloud-Umgebung gesperrt, der
  data-api-Spiegel funktioniert. Ausweich-Quellen: Kraken, Coinbase.
- Standard: `BTCEUR`, 10.000 € Spielgeld, 0,1 % Gebühr, 0,05 % Slippage.
- Long-only, Zielposition 0 oder 1. Signal auf Kerze i -> Ausführung zum Open von i+1.
- CLI und Ausgaben auf Deutsch: `python -m bot <preise|strategien|backtest|optimieren|live|schritt|status>`.
- Live-Bots speichern in `runs/<name>/` (gitignored), Kurs-Cache in `data/cache/`.
- Tests: `python -m pytest -q` (offline). Neue Strategien brauchen den No-Lookahead-Test
  (läuft automatisch über alle Einträge in `STRATEGIES`).

## Stand (05.12.2026)
- 5 Strategien: buy_hold, sma_cross, rsi_dip, breakout, trend_dip.
- BTC −48 % im letzten Jahr. 4 Jahre/4h: Kaufen&Halten +156 % (max. −62 %),
  sma_cross 20/50 +85 % (max. −32 %). Kurze Kerzen verlieren durch Gebühren.
- Ideen für später: Short-Seite (Spielgeld-Futures), mehrere Coins mit Momentum-Rotation,
  Volatilitäts-Steuerung, Aktien über Alpaca-Paper-Konto, GitHub-Actions-Zeitplan.
