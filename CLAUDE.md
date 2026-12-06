# Projektwissen: Trading-Bot

## Wichtig vom Nutzer
- **Nur Spielgeld (Paper Trading).** Niemals echtes Geld, keine echten Börsen-Orders,
  keine API-Keys für echte Konten einbauen.
- Der Nutzer ist Einsteiger und möchte, dass alles **auf Deutsch und verständlich
  erklärt** wird. Ziel: gemeinsam ausprobieren, wie viel Plus ein Bot machen kann.
- Ehrlich bleiben: Ergebnisse immer gegen Kaufen & Halten vergleichen, Gebühren und
  Overfitting mitdenken (Train/Test).
- Der Nutzer hat GitHub Pro (3.000 Actions-Minuten/Monat für private Repos).
- Do-it (eigene Todo-App) darf benutzt werden; Erinnerung „Live-Ergebnisse anschauen“
  steht am 12.12.2026 im Projekt Privat.

## Technik
- Python 3, Abhängigkeiten: requests, pandas, numpy (pytest für Tests).
- Daten: Binance Public Market Data `https://data-api.binance.vision/api/v3`
  (kein Key). `api.binance.com` ist aus der Cloud-Umgebung gesperrt, der
  data-api-Spiegel funktioniert. Ausweich-Quellen: Kraken, Coinbase.
- Standard: `BTCEUR`, 10.000 € Spielgeld, 0,1 % Gebühr, 0,05 % Slippage, 5 %/Jahr Leihgebühr.
- Broker: Positionen je Symbol, long (>0) und short (<0), Zielgewicht -1..1, kein Hebel.
  Signal auf Kerze i -> Ausführung zum Open von i+1. Strategien liefern `weights(dfs)`.
- Vergleichswerte (`benchmarks`) laufen immer OHNE Stop-Loss.
- CLI auf Deutsch: `python -m bot <preise|strategien|backtest|optimieren|live|schritt|status|flotte>`.
- Live-Bots: Ordner aus `BOT_RUNS_DIR` (lokal `runs/`, gitignored; GitHub: `live/`, committed).
- GitHub Actions `.github/workflows/spielgeld-bots.yml`: stündlich `flotte` mit `bots.json`,
  committet `live/` auf den Default-Branch. Vor eigenem Push daher erst fetch + merge.
  Aus der Cloud-Sitzung gehen `gh api repos/Rafaelo28/trading-bot/actions/runs` (Läufe lesen,
  auch `/jobs`) und `-X POST .../actions/workflows/<id>/dispatches -f ref=<branch>` (Lauf starten);
  einzelne Pfade wie `actions/permissions` sind gesperrt. Erster Handlauf 05.12.2026: Erfolg.
- Zeitplan: Nach Einrichtung (05.12. 12:12 UTC) lief der cron zunächst gar nicht; erst nachdem
  der Nutzer die Datei selbst gespeichert hatte (17:22 UTC, cron jetzt :24), kam der erste
  Zeitplan-Lauf um 23:23 UTC. Danach unregelmäßig (z. B. 04:10 UTC, Lücken von mehreren
  Stunden) – GitHub lässt Zeitplan-Läufe unter Last ausfallen. Workflow-Datei möglichst nur
  vom Nutzer ändern lassen. Plan B bei Bedarf: externer Zeitgeber (z. B. cron-job.org) startet
  stündlich per API mit fein eingeschränktem Token; Alternative: cron alle 30 Minuten.
- Ergebnisseite (Claude-Dashboard, Data-Typ): https://claude.ai/artifact/FJBbE5CQmcP8ftLGud8mYZ
  Daten mit `python scripts/dashboard_daten.py <ordner>` erzeugen und die 4 JSON-Dateien
  neu hochladen (live_bots.json ist nur ein Schnappschuss).
- Tests: `python -m pytest -q` (offline). Neue Strategien bekommen den No-Lookahead-Test
  automatisch (läuft über alle Einträge in `STRATEGIES`).

## Stand (05.12.2026)
- 8 Strategien: buy_hold, sma_cross, rsi_dip, breakout, trend_dip, sma_ls, breakout_ls, rotation.
- Live seit 05.12.2026: trend-btc (sma_cross 20/50, 4h), vorsichtig-btc (trend_dip, 4h),
  trend-ls-btc (sma_ls 5/50, 1d, SL 15 %), ausbruch-ls-btc (breakout_ls 55/10, 1d, SL 15 %),
  rotation (30/2/1, 1d, 5 Coins).
- Ehrlicher Test (letzte ~15 Monate, BTC ca. −58 %): sma_ls +52 %, breakout_ls +39 %,
  sma_cross +1 %, trend_dip −4 %, rotation −20 % (Training +1.243 % = Overfitting).
- Ideen für später: Volatilitäts-Steuerung, Aktien über Alpaca-Paper-Konto,
  Ausweich-Datenquelle (Kraken) falls Binance ausfällt.
