# Projektwissen: Trading-Bot

## Wichtig vom Nutzer
- **Nur Spielgeld (Paper Trading).** Niemals echtes Geld, keine echten Börsen-Orders,
  keine API-Keys für echte Konten einbauen.
- Der Nutzer ist Einsteiger und möchte, dass alles **auf Deutsch und verständlich
  erklärt** wird. Ziel: gemeinsam ausprobieren, wie viel Plus ein Bot machen kann.
- Ehrlich bleiben: Ergebnisse immer gegen Kaufen & Halten vergleichen, Gebühren und
  Overfitting mitdenken (Train/Test).
- Der Nutzer hat GitHub Pro (3.000 Actions-Minuten/Monat für private Repos).
- **Repo ist seit 12.12.2026 öffentlich (public).** Geprüft: keine Schlüssel/Passwörter in der
  ganzen Git-Geschichte, nur noreply-E-Mails. Darum: niemals Schlüssel, E-Mail-Adressen oder
  private Details in Dateien oder Commit-Texte schreiben. Actions-Minuten sind bei öffentlichen
  Repos kostenlos (Minuten-Grenze gilt nur, falls es wieder privat wird).
- Do-it (eigene Todo-App) darf benutzt werden; Erinnerung „Live-Ergebnisse anschauen“
  steht am 12.12.2026 im Projekt Privat.
- **Ergebnisse = nur echte Live-Zahlen** (Wunsch vom 06.12.2026): keine Hochrechnungen/
  Backtests auf der Ergebnisseite, sondern genau, wie viel jeder Bot seit dem Start in Euro
  gewonnen oder verloren hat (nach Gebühren), mit Bitcoin-halten-Vergleich in Euro.
  Backtests nur noch für Forschung/README.

## Technik
- Python 3, Abhängigkeiten: requests, pandas, numpy (pytest für Tests).
- Aktien & Gold (seit 28.12.2026): Xetra-ETFs über Yahoo-Chart-API (`data.is_yahoo`: Symbol mit
  Punkt, z. B. EUNL.DE MSCI World, SXR8.DE S&P 500, EXS1.DE DAX, 4GLD.DE Xetra-Gold), nur 1d,
  Index = Handelstag 0 Uhr UTC (passt zu Krypto-Tageskerzen), laufender Tag wird weggelassen.
  Live: Ziele in state["pending"], ETF-Teil wird nur bei `data.market_open` gehandelt.
  Yahoo gibt bei vielen Abrufen HTTP 429 → Zwischenspeicher + Wartezeit. Stooq ist gesperrt.
  Ergebnis Forschung: Trend-Regeln taugen NICHT für Aktien/Gold (World +13 % statt +518 %
  seit 2011); feste Mischung + Nachjustieren schon (60/30/10 World/Gold/BTC 2018–2026:
  +16,4 %/Jahr, Absturz −26 %). Bots: welt-gold (70/30), welt-gold-btc (60/30/10).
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
- Zeitplan (seit 07.12.2026): **cron-job.org** (Konto des Nutzers) startet den Workflow per
  POST auf `/repos/Rafaelo28/trading-bot/actions/workflows/spielgeld-bots.yml/dispatches`,
  Body `{"ref":"ccr-cfe00684-ah14e5"}`, Crontab `5,35 * * * *` (Europe/Berlin). Header:
  Authorization Bearer (fein eingeschränkter Token „Spielgeld-Bots Zeitgeber“, nur trading-bot,
  Actions: Read and write, laut Nutzer ohne Ablaufdatum – liegt nur bei cron-job.org, nie im
  Chat/Repo), Accept
  application/vnd.github+json, X-GitHub-Api-Version 2022-11-28, Content-Type application/json.
  Erster Testlauf 07.12. 12:39 UTC: 204 + Lauf erfolgreich.
  Workflow holt per `checkout ref: github.ref_name` immer den neuesten Stand (nicht den SHA vom
  Auslöse-Zeitpunkt; 20.12. 20:05 UTC war ein Lauf 30 Min verzögert → Konflikt + Fehler-Mail).
  Bei Konflikt beim Speichern: rebase abbrechen, Warnung, Exit 0 (neuerer Stand gilt).
  GitHub-cron nur Reserve `50 */3 * * *` – GitHub ließ die meisten Termine ausfallen
  (05./06.12.: ~2 von 30). Wird der Branch umbenannt (z. B. main), muss der Body bei
  cron-job.org angepasst werden.
- Ergebnisseite (Claude-Dashboard, Data-Typ): https://claude.ai/artifact/FJBbE5CQmcP8ftLGud8mYZ
  Nur Live-Ergebnisse. Aktualisieren: `git fetch` + merge, dann
  `python scripts/dashboard_daten.py <ordner>` (liest live/, kein Internet) und
  live_bots.json + live_verlauf.json hochladen (upload_asset), datasets/live_bots und
  datasets/live_verlauf per update auf die neue url + updated.at setzen.
  Seite: Kacheln (Summe, bester/schlechtester Bot, Bitcoin gehalten), Tabelle je Bot,
  5 Verlaufs-Diagramme (Erste, Verbesserte, Aktien & Gold, Ausgleich, Vergleich; `data-series`).
  Kacheln/Summe nur Portfolio-Bots (Feld `portfolio` in live_bots).
  Kachel „Bitcoin gehalten“ nimmt den am frühesten gestarteten Bot. Backtests: `scripts/backtest_daten.py`.
- STATUS.md: Gewinn/Verlust in € + %, Bitcoin gehalten in €, Summe aller Bots. Ein
  Flotten-Lauf holt die Kurse einmal für alle Bots (`live.PRICE_SNAPSHOT`).
- Tests: `python -m pytest -q` (offline). Neue Strategien bekommen den No-Lookahead-Test
  automatisch (läuft über alle Einträge in `STRATEGIES`).

## Stand (06.12.2026)
- **Neustart aller 9 Bots am 06.12.2026 um 15:15 Uhr** (gemeinsam, je 10.000 €, gleiche
  Startkurse). Alter Stand 05./06.12. nur noch in der Git-Historie (vor Commit 7e86bfa).
- 12 Strategien (inkl. Meta `gegenteil` und `mischung`): buy_hold, sma_cross, rsi_dip, breakout, trend_dip, sma_ls, breakout_ls, rotation,
  trend_mix (Trend-Abstimmung 20/50/100/200 + Risiko-Steuerung `vol`, optional `short`-Anteil),
  trend_korb (trend_mix je Coin, Geld zu gleichen Teilen).
- **Portfolio vs. Vergleich (Wunsch 28.12.2026):** trend-btc und vorsichtig-btc laufen nur zum
  Vergleich (`"portfolio": false`, eigene Gruppe), zählen nicht in „Mein Portfolio“. Gegen-Bot
  spiegelt nur Portfolio-Bots.
  01.01.2027: Nutzer will die vollen Short-Bots (trend-ls-btc, ausbruch-ls-btc) trotz −10 %
  im Portfolio behalten – nicht erneut vorschlagen, sie auf „Vergleich“ zu setzen.
- Gruppe „Erste Bots“: trend-ls-btc (sma_ls 5/50, 1d, SL 15 %),
  ausbruch-ls-btc (breakout_ls 55/10, 1d, SL 15 %), rotation (30/2/1, 1d, 5 Coins).
- Gruppe „Ausgleich“ (01.01.2027, Wunsch des Nutzers): `btc-dauerhaft` (buy_hold BTCEUR) als
  Gegengewicht zu den Short-Bots (Portfolio war netto −22 % Krypto short). Name bewusst nicht
  „bitcoin-halten“ (das ist die Vergleichslinie in live_verlauf). Dazu `gegenteil`:
- Gegen-Bot (seit 11.12.2026, Wunsch des Nutzers): `gegenteil` (Meta-Strategie,
  `meta = True`, nur live): Ziel je Coin = −(Summe Positionen aller anderen Bots)/(Summe ihrer
  Depots), ohne Hebel, Band 0,05. Läuft in `flotte` als 2. Durchgang nach den anderen Bots
  (`live.mirror_targets`, `LiveBot.step_to`). Nicht im Backtest/CLI-Auswahl.
- Gruppe „Verbesserte Bots“: trend-mix-btc (0/0.5), trend-mix-ls-btc (0.5/0.5),
  trend-korb (0/0.5, 5 Coins), trend-korb-ls (0.5/0.5, 5 Coins), alle Tageskerzen, ohne Stop-Loss.
- Ehrlicher Test (letzte ~15 Monate, BTC ca. −60 %): sma_ls +60 %, breakout_ls +46 %,
  trend_mix ½ short +24 %, trend_korb ½ short +29 %, trend_korb long +6 %, trend_mix long −6 %,
  rotation −16 %, sma_cross 20/50 −24 %.
- Härtetest 2018–2026 auf 5 USDT-Coins (`scripts/backtest_daten.py`, haertetest.json):
  trend_mix long Sharpe 1,02 / schlimmster Absturz −48 % (alte Bots 0,74–0,77 / −75 bis −95 %),
  trend_korb Sharpe 1,48 / −24 %. Robust gegen andere Längen und Vol-Ziele (30–80 %).
  4h statt 1d bringt nichts. Band 0,25 im Korb besser als 0,05/0,1.
- Robustheits-Check: `python scripts/robustheit.py`; Ergebnisse in README Abschnitt 4.
- Forschung Runde 3 (28.12.2026, `scripts/forschung_runde3.py`): Puffer gegen Fehlsignale,
  Short nur unter 200-Tage-Linie, „Kern + Trend“ (30–50 % immer investiert), Kern-Korb,
  Korb mit 10 Coins, zusätzliche Ausbruchs-Stimmen, Shorts öfter auf 100 % zurückstutzen –
  **nichts davon robust besser** als trend_mix/trend_korb → Regeln nicht geändert. Nicht erneut
  testen. Nicht auf wenige Live-Wochen optimieren (Overfitting).
- Ideen für später: Aktien über Alpaca-Paper-Konto, Ausweich-Datenquelle (Kraken) falls
  Binance ausfällt, Kombi-Bot (Korb + Rotation) – im Test mehr Rendite, aber mehr Absturz.
