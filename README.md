# Trading-Bot mit Spielgeld

Bots, die mit **echten Live-Kursen** handeln, aber **nur mit Spielgeld**
(„Paper Trading“). Es wird nie echtes Geld bewegt, es gibt kein Börsenkonto und
keine Anmeldung.

**Aktueller Live-Stand: [live/STATUS.md](live/STATUS.md)**. Ein GitHub-Zeitplan
lässt neun Bots etwa stündlich rechnen und aktualisiert diese Seite.

---

## 1. Woher kommen die Live-Daten? (kostenlos)

| Quelle | Was | Schlüssel nötig? | Bemerkung |
|---|---|---|---|
| **Binance Public Data** (`data-api.binance.vision`) | Krypto, live, Historie ab 2017 | **nein** | **wird hier benutzt** |
| Kraken / Coinbase API | Krypto, live | nein | gute Ausweich-Quellen |
| CoinGecko | Krypto-Preise | nein | eher für Übersichten, wenige Abrufe |
| **Yahoo Finance** (Chart-Schnittstelle) | Aktien, ETFs, Indizes | **nein** | **wird für Aktien & Gold benutzt** (Xetra-ETFs in Euro); inoffiziell, bremst bei zu vielen Abrufen |
| Alpaca | US-Aktien + **kostenloses Paper-Trading-Depot** | ja (kostenloses Konto) | ideal, falls wir später Aktien wollen |
| Finnhub / Alpha Vantage / Twelve Data | Aktien | ja (kostenlos) | strenge Abruf-Limits |

**Warum Krypto zum Start?** Der Markt läuft rund um die Uhr, die Daten sind
sekundengenau live, ohne Anmeldung, und es gibt viele Jahre Historie zum Testen.

---

## 2. Wie funktioniert so ein Bot? (die Grundbegriffe)

**Kerze (Candle):** Fasst einen Zeitraum zusammen, z. B. 4 Stunden oder einen Tag:
Eröffnungs-, Höchst-, Tiefst- und Schlusskurs. Der Bot schaut nach jeder
abgeschlossenen Kerze einmal hin und entscheidet.

**Indikator:** Eine Formel aus vergangenen Kursen, z. B. der *Durchschnitt der
letzten 50 Kerzen* oder der *RSI* (zeigt, ob ein Kurs gerade stark gefallen oder
gestiegen ist).

**Strategie:** Die Regel, wann gekauft und verkauft wird. Ein Bot kann drei Dinge wollen:
- **long** = Coins kaufen, gewinnt wenn der Kurs steigt
- **Bargeld** = nichts tun
- **short** (Leerverkauf) = Coins leihen und verkaufen, gewinnt wenn der Kurs **fällt**.
  Dafür fällt eine Leihgebühr an (hier 5 % pro Jahr).

Kein Hebel: Es wird nie mehr als der eigene Depotwert eingesetzt.

**Backtest:** Die Strategie auf alten Kursen laufen lassen: „Was wäre passiert, wenn der
Bot schon seit 2022 gelaufen wäre?“ Der Bot darf dabei nie in die Zukunft schauen. Er
entscheidet am Ende einer Kerze und handelt erst zu Beginn der nächsten (dafür gibt es
extra Tests).

**Gebühren & Slippage:** Jede Order kostet 0,1 % Gebühr (wie bei Binance) und etwa
0,05 % Slippage (man bekommt nie exakt den angezeigten Preis). Einmal kaufen und wieder
verkaufen kostet also rund **0,3 %**. Bei 100 Trades im Jahr sind das fast 30 % Verlust
allein durch Kosten. **Viel handeln ist der häufigste Grund, warum Bots Geld verlieren.**

**Kennzahlen im Ergebnis:**
- **Rendite:** Gewinn/Verlust in Prozent über den ganzen Zeitraum
- **pro Jahr:** dasselbe auf ein Jahr umgerechnet
- **max. Absturz (Drawdown):** der größte Verlust vom letzten Höchststand. −60 % heißt:
  Zwischendurch war mehr als die Hälfte weg.
- **Sharpe:** Rendite im Verhältnis zum Risiko. Über 1 ist gut, unter 0 schlecht.
- **Trades:** wie oft eine Position eröffnet *und* wieder geschlossen wurde
- **Treffer:** Anteil der Trades mit Gewinn
- **investiert / davon short:** wie viel der Zeit der Bot im Markt bzw. short war

**Overfitting:** Wenn man lange genug an den Einstellungen dreht, sieht *irgendeine*
Variante im Backtest toll aus. Sie hat dann aber nur die Vergangenheit auswendig gelernt.
Deshalb trennt der Befehl `optimieren` die Daten: Er sucht auf 70 % der Daten
(Training) und prüft auf den restlichen 30 %, die er nie gesehen hat (Test).
**Nur das Test-Ergebnis zählt.**

---

## 3. Die Strategien

| Name | Idee |
|---|---|
| `buy_hold` | Einmal kaufen, nie verkaufen. **Der Maßstab, den ein Bot schlagen muss.** |
| `sma_cross` | Trendfolger: kaufen, wenn der kurze Durchschnitt über den langen steigt |
| `rsi_dip` | Schnäppchenjäger: kaufen nach starkem Fall, verkaufen nach Erholung |
| `breakout` | Ausbruch: kaufen, wenn der Kurs ein neues Hoch macht („Turtle Trading“) |
| `trend_dip` | Rücksetzer kaufen, aber nur im Aufwärtstrend |
| `sma_ls` | Trendfolger **long & short**: im Abwärtstrend wird auf fallende Kurse gesetzt |
| `breakout_ls` | Ausbruch **long & short**: neues Tief = Wette auf weiter fallende Kurse |
| `rotation` | **Coin-Rotation**: hält die stärksten von 5 Coins (BTC, ETH, SOL, XRP, BNB), sonst Bargeld |
| `trend_mix` | **Trend-Abstimmung mit Risiko-Steuerung** (siehe unten). `short` = Anteil für Leerverkauf (0 bis 1), `vol` = Ziel-Schwankung pro Jahr (0.5 = 50 %, 0 = aus) |
| `trend_korb` | `trend_mix` für mehrere Coins gleichzeitig, jeder Coin bekommt ein gleich großes Stück vom Geld |
| `mischung` | **Feste Mischung**: feste Anteile (z. B. 60 % Aktien-Welt, 30 % Gold, 10 % Bitcoin), nachjustiert ab 5 Prozentpunkten Abweichung |
| `gegenteil` | **Gegen-Bot**: schaut auf die anderen Portfolio-Bots und setzt genau andersherum (nur live in der Flotte) |

**Die Trend-Abstimmung (`trend_mix`) kurz erklärt:**
1. Vier Trend-Messer stimmen ab: Liegt der Kurs über seinem Durchschnitt der letzten
   20, 50, 100 und 200 Tage? Jede Ja-Stimme heißt: ein Viertel investieren.
   Statt auf *eine* Einstellung zu wetten, entscheidet die Mehrheit. Das ist robuster.
2. **Risiko-Steuerung:** Schwankt der Kurs gerade stärker als `vol` (z. B. 50 % im Jahr),
   wird die Position im selben Verhältnis kleiner. In wilden Crash-Phasen ist der Bot
   also automatisch vorsichtiger.
3. Mit `short=0.5` setzt er bei Nein-Stimmen mit halber Größe auf fallende Kurse.

Alle lassen sich mit `--param` anpassen, z. B. `--param fast=10 --param slow=100`.
Optional gibt es einen **Stop-Loss** (`--stop-loss 15` = Notausstieg bei 15 % Verlust).

---

## 4. Rückblick-Tests (Backtests): so haben wir die Bots ausgesucht

> **Das sind keine echten Ergebnisse**, sondern Tests auf alten Kursen (Stand 05./06.12.2026).
> Was die Bots wirklich verdienen oder verlieren, steht nur in
> **[live/STATUS.md](live/STATUS.md)** und auf der Claude-Ergebnisseite: genau in Euro,
> nach Gebühren, seit dem gemeinsamen Start aller 9 Bots am **06.12.2026 um 15:15 Uhr**.

Bitcoin ist im letzten Jahr um rund **45 %** gefallen, davor gab es einen großen Anstieg.

**Backtest der fünf Start-Bots (letzte 4 Jahre / letzte 12 Monate):**

| Bot | Rendite 4 Jahre | max. Absturz | Rendite 12 Monate |
|---|---:|---:|---:|
| Bitcoin kaufen & halten | +157 % | −60 % | −45 % |
| Trendfolger, nur long (`sma_cross` 20/50, 4h) | +85 % | −32 % | −14 % |
| Rücksetzer im Aufwärtstrend (`trend_dip`, 4h) | +15 % | −18 % | −5 % |
| Trendfolger long & short (`sma_ls` 5/50, Tag) | +334 %* | −35 % | +58 % |
| Ausbruch long & short (`breakout_ls` 55/10, Tag) | +80 %* | −40 % | +35 % |
| die 2 stärksten von 5 Coins (`rotation` 30/2/1, Tag) | +976 %* | −42 % | −19 % |

\* Diese Einstellungen wurden auf den ersten 70 % dieses Zeitraums ausgesucht und sehen
dort deshalb zu gut aus. **Der ehrliche Test** auf den unbekannten letzten ~15 Monaten
(Bitcoin dort: rund −57 % bis −59 %):

| Bot | im Training | im Test |
|---|---:|---:|
| Trendfolger, nur long | +292 % | +1 % |
| Rücksetzer im Aufwärtstrend | +17 % | −4 % |
| Trendfolger long & short | +181 % | **+52 %** |
| Ausbruch long & short | +29 % | **+39 %** |
| Coin-Rotation | +1.243 % | −20 % |

**Was wir daraus lernen:**
1. In einem steigenden Markt schlägt kaum eine Strategie einfaches Kaufen & Halten.
2. Die Stärke der Bots: Sie steigen in Abstürzen aus und verlieren deutlich weniger.
3. Mit **Leerverkauf** kann ein Bot in fallenden Märkten sogar Plus machen. Das hat er
   im Test getan, aber in Seitwärtsphasen verliert er dafür doppelt.
4. Die Rotation zeigt Overfitting perfekt: +1.243 % im Training, aber fast alles davon
   kam aus **einem einzigen** XRP-Trade Ende 2024. Im Test: −20 %.
5. **Kurze Kerzen (1 Minute, 1 Stunde) sind fast immer schlechter**, weil die Gebühren
   alles auffressen.

### Die verbesserten Bots (seit 06.12.2026)

Die Bots oben haben ein Problem: Ihre Einstellungen wurden auf Bitcoin in genau diesen
Jahren ausgesucht. Auf anderen Coins sehen sie viel schlechter aus. Der **Trendfolger
long & short** hätte zum Beispiel auf XRP **95 %** verloren. Deshalb gibt es vier neue Bots
mit der **Trend-Abstimmung**. Ihre Einstellungen (20/50/100/200 Tage, 50 % Ziel-Schwankung)
sind Lehrbuch-Werte und wurden nicht auf diesen Daten ausgesucht.

**Härtetest: jeder Bot mit seiner Live-Einstellung seit 2018 auf 5 Coins einzeln**
(BTC, ETH, BNB, XRP, SOL in US-Dollar). Die Korb-Bots laufen auf einem Korb aus 4 Coins seit 2019:

| Bot | Coins im Plus | Rendite pro Jahr (Median) | schlimmster Absturz | Sharpe |
|---|---:|---:|---:|---:|
| Coin kaufen & halten | 5 von 5 | +21 % | −96 % | 0,67 |
| Trendfolger, nur long (4h) | 5 von 5 | +32 % | −75 % | 0,77 |
| Rücksetzer im Aufwärtstrend (4h) | 2 von 5 | −2 % | −63 % | 0,22 |
| Trendfolger long & short | 4 von 5 | +41 % | −95 % | 0,75 |
| Ausbruch long & short | 5 von 5 | +31 % | −82 % | 0,74 |
| **Trend-Abstimmung, nur long** | 5 von 5 | +34 % | **−48 %** | **1,02** |
| **Trend-Abstimmung, halb short** | 5 von 5 | +36 % | −75 % | 0,96 |
| Korb kaufen & halten | – | +49 % | −72 % | 0,92 |
| Coin-Rotation | – | +99 %* | −58 % | 1,37 |
| **Trend-Abstimmung, 5 Coins, nur long** | – | +42 % | **−24 %** | **1,48** |
| **Trend-Abstimmung, 5 Coins, halb short** | – | +41 % | **−26 %** | 1,42 |

\* Die Rotation wurde auf diesen Jahren ausgesucht (siehe ehrlicher Test oben: −20 %).

**Sharpe** = Gewinn im Verhältnis zur Schwankung. Über 1 ist sehr gut, unter 0,5 schwach.

**Ehrlich gesagt:**
- Die neuen Bots sind **nicht in jedem Zeitraum die Sieger**. Im reinen Absturz der
  letzten 15 Monate (Bitcoin rund −60 %) war der volle Leerverkauf besser:
  `sma_ls` +60 %, Trend-Abstimmung halb short +24 %, im Korb +29 %.
- Ihre Stärke: Sie funktionieren auf **allen** Coins und in **allen** Jahren und haben
  die **kleinsten Abstürze**. Darum sind sie die besseren Kandidaten für die Zukunft.
- Ganz blind ist auch dieser Test nicht: Wir kannten die Kurse schon. Wir haben aber
  geprüft, dass das Ergebnis kaum davon abhängt, ob man z. B. 15/40/80/160 Tage oder
  30 % bis 80 % Ziel-Schwankung nimmt. Es ist also kein Glückstreffer einer einzigen
  Einstellung.
- 4h-Kerzen statt Tageskerzen brachten nichts außer doppelten Gebühren.

Die Zahlen dieses Abschnitts lassen sich mit `python scripts/backtest_daten.py <ordner>`
und `python scripts/robustheit.py` neu berechnen.

### Aktien & Gold (seit 28.12.2026)

Gehandelt werden ETFs an der deutschen Börse Xetra, in Euro und nur zu Börsenzeiten
(Mo–Fr 9–17:30 Uhr): iShares Core MSCI World (`EUNL.DE`) und Xetra-Gold (`4GLD.DE`),
Kurse kostenlos von Yahoo Finance.

**Wichtigste Erkenntnis:** Unsere Trend-Regeln, die bei Krypto gut sind, **funktionieren
bei Aktien und Gold nicht**. Aktien erholen sich nach Rücksetzern meist schnell, die
kurzen Trend-Signale steigen genau falsch aus:

| seit 2011 (MSCI World) bzw. 2001 (S&P 500) | Rendite gesamt | größter Absturz |
|---|---:|---:|
| MSCI World halten | +518 % | −34 % |
| MSCI World mit Trend-Abstimmung | +13 % | −22 % |
| S&P 500 halten (seit 2001) | +460 % | −56 % |
| S&P 500 mit Trend-Abstimmung | −5 % | −34 % |
| S&P 500 mit 200-Tage-Linie | +276 % | −24 % |

Was dagegen gut funktioniert, ist **Streuung mit fester Mischung** (regelmäßig nachjustiert):

| 2018–2026 | Rendite pro Jahr | größter Absturz | letzte 15 Monate |
|---|---:|---:|---:|
| nur MSCI World halten | +12,8 % | −34 % | +25 % |
| nur Bitcoin halten | +24,5 % | −77 % | −53 % |
| **70 % World / 30 % Gold** | +13,5 % | −25 % | +24 % |
| **60 % World / 30 % Gold / 10 % Bitcoin** | +16,4 % | −26 % | +14 % |

Deshalb laufen seit 28.12.2026 zwei Mischungs-Bots (`welt-gold`, `welt-gold-btc`).
Eine „Notbremse“ (nur über der 200-Tage-Linie halten) hat die Abstürze zwar kleiner
gemacht, aber zu viel Rendite gekostet.

### Ausgleich (seit 01.01.2027)

Weil viele Bots gegen Bitcoin wetten, hält `btc-dauerhaft` dauerhaft 10.000 € in Bitcoin.
Zusammen mit dem Gegen-Bot macht das dein Portfolio weniger abhängig davon, ob Bitcoin
steigt oder fällt – dafür verdient es weniger, wenn die Trend-Bots recht haben.

### Nur zum Vergleich

`trend-btc` (4h-Trendfolger) und `vorsichtig-btc` (Rücksetzer im Aufwärtstrend) waren im
8-Jahres-Härtetest am schwächsten. Sie laufen weiter, zählen aber seit 28.12.2026 nicht
mehr zum Portfolio (in `bots.json`: `"portfolio": false`).

---

## 5. Installation

Python 3.10 oder neuer:

```bash
pip install -r requirements.txt
```

## 6. Befehle

```bash
python -m bot preise                       # Live-Kurse anzeigen
python -m bot strategien                   # alle Strategien erklärt

# Backtest: alle Strategien, letzte 365 Tage, 1h-Kerzen
python -m bot backtest
# 4 Jahre, Tageskerzen, inkl. Rotation über 5 Coins
python -m bot backtest --intervall 1d --tage 1460
# eine Strategie mit eigenen Parametern, Stop-Loss und ihre letzten 15 Trades
python -m bot backtest --strategie sma_ls --param fast=5 --param slow=50 --intervall 1d --stop-loss 15 --trades 15
# Rotation mit eigenen Coins
python -m bot backtest --strategie rotation --intervall 1d --coins BTCEUR,ETHEUR,ADAEUR,DOGEEUR

# Parameter suchen und ehrlich testen
python -m bot optimieren --strategie breakout_ls --intervall 1d --tage 1460

# LIVE mit Spielgeld (läuft, bis man Strg+C drückt; Stand wird gespeichert)
python -m bot live --name meinbot --strategie sma_cross --intervall 4h
python -m bot status --name meinbot        # Kontostand ansehen
python -m bot schritt --name meinbot       # nur einen Schritt (für Zeitpläne)

# alle Bots aus bots.json einen Schritt machen lassen + Bericht schreiben
BOT_RUNS_DIR=live python -m bot flotte
```

Hilfe zu jedem Befehl: `python -m bot backtest --hilfe`

## 7. Rund um die Uhr: Zeitgeber und GitHub Actions

Die Datei `.github/workflows/spielgeld-bots.yml` führt `python -m bot flotte` aus. Alle Bots
aus **`bots.json`** machen dann einen Schritt, und der Stand wird im Ordner **`live/`** gespeichert:

- `live/STATUS.md`: Übersicht mit Grafik und letzten Trades; Bots mit demselben
  Feld `"gruppe"` in `bots.json` bekommen eine gemeinsame Tabelle und Grafik
- `live/<bot>/state.json`, `trades.csv`, `equity.csv`: alle Details

**Wer startet die Läufe?**
- **cron-job.org** (kostenlos) startet den Workflow **jede halbe Stunde** (:05 und :35 Uhr,
  deutsche Zeit) über die GitHub-Schnittstelle („workflow_dispatch“). Dafür gibt es einen
  GitHub-Schlüssel („Spielgeld-Bots Zeitgeber“), der nur dieses Projekt starten darf
  (Recht: Actions, Read and write). Er steht nur bei cron-job.org.
- **GitHubs eigener Zeitplan** ist nur noch Reserve (alle 3 Stunden), weil GitHub viele
  Zeitplan-Termine einfach ausfallen lässt (Dezember 2026: oft nur 2 von 30).

**Selbst starten:** Auf GitHub unter *Actions → Spielgeld-Bots → Run workflow*.
**Bots ändern:** `bots.json` bearbeiten. Ein neuer Name startet einen neuen Bot mit 10.000 €.
Wer einen Bot neu starten will, löscht seinen Ordner in `live/`.
**Kosten:** Ein Lauf dauert unter einer Minute. Jede halbe Stunde plus Reserve sind das
höchstens etwa 1.700 der 3.000 Freiminuten pro Monat (GitHub Pro, privates Repo). Ist das
Kontingent aufgebraucht, laufen die Bots bis Monatsende nicht – Kosten entstehen nicht.
**Wenn nichts mehr läuft:** Bei cron-job.org im Job-Verlauf nachsehen. 401 = Schlüssel
abgelaufen oder falsch → auf GitHub neuen Schlüssel anlegen und bei cron-job.org im
Header `Authorization` (`Bearer github_pat_...`) austauschen.

## 8. Tests

```bash
python -m pytest -q
```

Geprüft werden u. a. Gebühren, Leerverkauf, Leihgebühr, Stop-Loss, Rotation und dass
keine Strategie in die Zukunft schaut.

---

> **Ehrlicher Hinweis:** Gute Backtest-Ergebnisse garantieren nichts für die Zukunft.
> Die allermeisten Trading-Bots schlagen nach Kosten nicht einfaches Kaufen & Halten.
> Leerverkäufe sind mit echtem Geld besonders riskant. Dieses Projekt ist zum Lernen und
> Ausprobieren gedacht, **nur mit Spielgeld**.

## Projektstruktur

```
bot/
  data.py        Live- und historische Kurse (Binance, kostenlos)
  indicators.py  Durchschnitte, RSI, Bollinger, ...
  strategies.py  die Strategien
  broker.py      Spielgeld-Depot: long, short, mehrere Coins, Gebühren
  backtest.py    Backtest, Kennzahlen, Optimierung mit Train/Test
  live.py        Live-Paper-Trading mit Speicherstand
  report.py      STATUS.md + Grafik für die Live-Bots
  fmt.py         deutsche Zahlenformate
  __main__.py    Kommandozeile (deutsch)
bots.json        welche Bots live laufen
live/            Stand der Live-Bots (wird stündlich aktualisiert)
scripts/         Daten für die Ergebnisseite (nur live), Backtests, Robustheits-Check
tests/           automatische Tests
```
