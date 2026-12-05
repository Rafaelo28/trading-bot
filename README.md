# Trading-Bot mit Spielgeld 🤖📈

Ein Bot, der mit **echten Live-Kursen** handelt, aber **nur mit Spielgeld**
(„Paper Trading“). Es wird nie echtes Geld bewegt, es gibt kein Konto und keine
Anmeldung bei einer Börse.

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

**Warum Krypto zum Start?** Der Markt läuft rund um die Uhr (auch am Wochenende),
die Daten sind sekundengenau live, ohne Anmeldung, und es gibt viele Jahre Historie
zum Testen. Standard ist **Bitcoin in Euro (`BTCEUR`)**, andere Coins gehen genauso
(`ETHEUR`, `SOLEUR`, `XRPEUR` …).

---

## 2. Wie funktioniert so ein Bot? (die Grundbegriffe)

**Kerze (Candle):** Fasst einen Zeitraum zusammen, z. B. 4 Stunden: Eröffnungs-,
Höchst-, Tiefst- und Schlusskurs. Der Bot schaut nach jeder abgeschlossenen Kerze
einmal hin und entscheidet.

**Indikator:** Eine Formel aus vergangenen Kursen, z. B. der *Durchschnitt der
letzten 50 Kerzen* oder der *RSI* (zeigt, ob ein Kurs gerade stark gefallen oder
gestiegen ist).

**Strategie:** Die Regel, wann gekauft und verkauft wird. Unser Bot kennt nur zwei
Zustände: **investiert** oder **Bargeld**. Kein Hebel, keine Leerverkäufe, also
kann man nie mehr verlieren als eingesetzt.

**Backtest:** Die Strategie auf alten Kursen laufen lassen: „Was wäre passiert,
wenn der Bot schon seit 2022 gelaufen wäre?“ Dabei darf der Bot nie in die Zukunft
schauen. Er entscheidet am Ende einer Kerze und kauft erst zum Beginn der nächsten
(dafür gibt es extra Tests).

**Gebühren & Slippage:** Jede Order kostet 0,1 % Gebühr (wie bei Binance) und
etwa 0,05 % Slippage (man bekommt nie exakt den angezeigten Preis). Einmal kaufen
und wieder verkaufen kostet also rund **0,3 %**. Das klingt wenig, aber bei 100
Trades im Jahr sind das fast 30 % Verlust allein durch Kosten. **Viel handeln ist
der häufigste Grund, warum Bots Geld verlieren.**

**Kennzahlen im Ergebnis:**
- **Rendite:** Gewinn/Verlust in Prozent über den ganzen Zeitraum
- **pro Jahr:** dasselbe auf ein Jahr umgerechnet
- **max. Absturz (Drawdown):** der größte Verlust vom letzten Höchststand. −60 %
  heißt: Zwischendurch war mehr als die Hälfte weg. Das hält kaum jemand aus.
- **Sharpe:** Rendite im Verhältnis zum Risiko (Schwankung). Über 1 ist gut,
  unter 0 schlecht.
- **Trades:** Wie oft gekauft *und* wieder verkauft wurde
- **Treffer:** Anteil der Trades mit Gewinn
- **investiert:** Wie viel der Zeit der Bot im Markt war

**Overfitting:** Wenn man lange genug an den Einstellungen dreht, sieht *irgendeine*
Variante im Backtest toll aus. Sie hat dann aber nur die Vergangenheit auswendig
gelernt. Deshalb trennt der Befehl `optimieren` die Daten: Er sucht auf 70 % der Daten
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

Alle lassen sich mit `--param` anpassen, z. B. `--param fast=10 --param slow=100`.
Optional gibt es einen **Stop-Loss** (`--stop-loss 8` = Notverkauf bei 8 % Verlust).

---

## 4. Erste Ergebnisse (Stand 05.12.2026, 10.000 € Spielgeld, BTC in Euro)

Bitcoin ist im letzten Jahr um fast **50 %** gefallen (am 05.12. allein −14 % an
einem Tag). Davor gab es einen großen Anstieg. Gute Bedingungen für einen ehrlichen Test:

**Letzte 4 Jahre, 4h-Kerzen:**

| Strategie | Endwert | Rendite | max. Absturz |
|---|---:|---:|---:|
| Kaufen & Halten | 25.643 € | +156 % | −62 % |
| sma_cross 20/50 | 18.497 € | +85 % | −32 % |
| breakout 20/10 | 13.374 € | +34 % | −54 % |
| trend_dip | 11.541 € | +15 % | −18 % |
| rsi_dip | 9.699 € | −3 % | −46 % |

**Letztes Jahr, 1h-Kerzen (fallender Markt):** Kaufen & Halten −48 %,
trend_dip −9 %, sma_cross −24 %.

**Was wir daraus lernen:**
1. In einem steigenden Markt schlägt **kaum eine Strategie** einfaches Kaufen & Halten.
2. Die Stärke der Bots: Sie **steigen in Abstürzen aus** und verlieren deutlich weniger
   (max. Absturz −18 % bis −32 % statt −62 %).
3. **Kurze Kerzen (1 Minute, 1 Stunde) sind fast immer schlechter**, weil die Gebühren
   alles auffressen. 4h- und Tageskerzen sind besser.
4. Optimieren ist gefährlich: Der Trainings-Sieger bei `sma_cross` schaffte +293 %
   im Training und nur +0,5 % im Test.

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
# 4 Jahre, 4h-Kerzen, Ethereum, mit 8 % Stop-Loss
python -m bot backtest --symbol ETHEUR --intervall 4h --tage 1460 --stop-loss 8
# eine Strategie mit eigenen Parametern und ihre letzten 15 Trades
python -m bot backtest --strategie sma_cross --param fast=10 --param slow=100 --intervall 4h --trades 15

# Parameter suchen und ehrlich testen
python -m bot optimieren --strategie breakout --intervall 4h --tage 1460

# LIVE mit Spielgeld (läuft, bis man Strg+C drückt; Stand wird gespeichert)
python -m bot live --name meinbot --strategie sma_cross --intervall 4h
python -m bot status --name meinbot        # Kontostand ansehen
python -m bot schritt --name meinbot       # nur einen Schritt (für Zeitpläne)
```

Hilfe zu jedem Befehl: `python -m bot backtest --hilfe`

Ein Live-Bot speichert alles in `runs/<name>/` (`state.json`, `trades.csv`,
`equity.csv`). Mit demselben Befehl läuft er später einfach weiter.

## 7. Rund um die Uhr laufen lassen

Der Bot muss nur alle paar Stunden einmal kurz rechnen. Möglichkeiten:
- **Eigener PC / Laptop:** `python -m bot live ...` in einem Terminal offen lassen
- **Raspberry Pi** oder kleiner Server: ideal, verbraucht kaum Strom
- **GitHub Actions** (kostenlos): ein Zeitplan führt jede Stunde
  `python -m bot schritt` aus und speichert den Stand im Repository. Kein eigener
  Rechner nötig.

## 8. Tests

```bash
python -m pytest -q
```

Geprüft werden u. a. die Gebühren-Rechnung, der Stop-Loss und dass keine Strategie
in die Zukunft schaut.

---

> ⚠️ **Ehrlicher Hinweis:** Gute Backtest-Ergebnisse garantieren nichts für die
> Zukunft. Die allermeisten Trading-Bots schlagen nach Kosten nicht einfaches
> Kaufen & Halten. Dieses Projekt ist zum Lernen und Ausprobieren gedacht, mit
> Spielgeld.

## Projektstruktur

```
bot/
  data.py        Live- und historische Kurse (Binance, kostenlos)
  indicators.py  Durchschnitte, RSI, Bollinger, ...
  strategies.py  die Strategien
  broker.py      Spielgeld-Depot mit Gebühren & Slippage
  backtest.py    Backtest, Kennzahlen, Optimierung mit Train/Test
  live.py        Live-Paper-Trading mit Speicherstand
  __main__.py    Kommandozeile (deutsch)
tests/           automatische Tests
```
