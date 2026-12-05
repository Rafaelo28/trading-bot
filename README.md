# Trading-Bot mit Spielgeld 🤖📈

Bots, die mit **echten Live-Kursen** handeln, aber **nur mit Spielgeld**
(„Paper Trading“). Es wird nie echtes Geld bewegt, es gibt kein Börsenkonto und
keine Anmeldung.

**👉 Aktueller Live-Stand: [live/STATUS.md](live/STATUS.md)**. Ein GitHub-Zeitplan
lässt fünf Bots jede Stunde rechnen und aktualisiert diese Seite.

---

## 1. Woher kommen die Live-Daten? (kostenlos)

| Quelle | Was | Schlüssel nötig? | Bemerkung |
|---|---|---|---|
| **Binance Public Data** (`data-api.binance.vision`) | Krypto, live, Historie ab 2017 | **nein** | **wird hier benutzt** |
| Kraken / Coinbase API | Krypto, live | nein | gute Ausweich-Quellen |
| CoinGecko | Krypto-Preise | nein | eher für Übersichten, wenige Abrufe |
| Yahoo Finance (`yfinance`) | Aktien, ETFs, Indizes | nein | inoffiziell, kann jederzeit kaputtgehen, teils verzögert |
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

Alle lassen sich mit `--param` anpassen, z. B. `--param fast=10 --param slow=100`.
Optional gibt es einen **Stop-Loss** (`--stop-loss 15` = Notausstieg bei 15 % Verlust).

---

## 4. Ergebnisse (Stand 05.12.2026, je 10.000 € Spielgeld)

Bitcoin ist im letzten Jahr um rund **45 %** gefallen, davor gab es einen großen Anstieg.

**Backtest der fünf Live-Bots (letzte 4 Jahre / letzte 12 Monate):**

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

Grafisch, mit Verlauf zum Antippen: die Claude-Ergebnisseite
„Trading-Bot mit Spielgeld – Ergebnisse“.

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

## 7. Rund um die Uhr: der GitHub-Zeitplan

Die Datei `.github/workflows/spielgeld-bots.yml` startet **jede Stunde** (um ca. :17 Uhr UTC)
`python -m bot flotte`. Alle Bots aus **`bots.json`** machen dann einen Schritt, und der
Stand wird im Ordner **`live/`** gespeichert:

- `live/STATUS.md`: Übersicht mit Grafik und letzten Trades
- `live/<bot>/state.json`, `trades.csv`, `equity.csv`: alle Details

**Selbst starten:** Auf GitHub unter *Actions → Spielgeld-Bots → Run workflow*.
**Bots ändern:** `bots.json` bearbeiten. Ein neuer Name startet einen neuen Bot mit 10.000 €.
Wer einen Bot neu starten will, löscht seinen Ordner in `live/`.
**Kosten:** Ein Lauf dauert unter einer Minute, also etwa 750 der 3.000 Freiminuten
pro Monat (GitHub Pro, privates Repo).

## 8. Tests

```bash
python -m pytest -q
```

Geprüft werden u. a. Gebühren, Leerverkauf, Leihgebühr, Stop-Loss, Rotation und dass
keine Strategie in die Zukunft schaut.

---

> ⚠️ **Ehrlicher Hinweis:** Gute Backtest-Ergebnisse garantieren nichts für die Zukunft.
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
scripts/         Daten für die Ergebnisseite erzeugen
tests/           automatische Tests
```
