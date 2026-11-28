# Entscheidungslog

Fortlaufendes Protokoll aller nicht-offensichtlichen Entscheidungen: **Was / Warum /
Verworfene Alternative / Beleg.**

Zweck: Im Januar 2027 entstehen daraus die Kapitel *Methodik* und *Fehlerquellen* der
Langfassung. Diese Kapitel lassen sich nachträglich nicht rekonstruieren — warum
Station 00433 und nicht 00403 gewählt wurde, weiß man im Januar nicht mehr. Deshalb
wird hier ab dem ersten Tag mitgeschrieben, nicht erst ab Dezember.

Neue Einträge **unten** anhängen. Jeder Eintrag bekommt ein Datum.

---

## 2026-08-05 — Vier Messstationen statt vieler

**Was:** Alexanderplatz (900100003), Zoologischer Garten (900023201), Warschauer Str.
(900120004), Hauptbahnhof (900003201).

**Warum:** Alle vier sind Umsteigeknoten mit gemischtem Produktangebot, d. h. schon
vier Haltestellen decken U-Bahn, S-Bahn, Tram, Bus, Express und Regional ab (~231–242
Abfahrten pro Poll). Tiefe einer sauberen Zeitreihe schlägt Breite: eine lückenlose
Reihe über sechs Monate ist auswertbar, 50 lückenhafte Haltestellen nicht.

**Verworfen:** Flächendeckendes Loggen aller Berliner Haltestellen — hätte das
API-Ratelimit (100 req/min) und die GitHub-Actions-Laufzeit gesprengt.

---

## 2026-08-05 — Append-only-Speicherung statt Deduplikation beim Schreiben

**Was:** Jeder Poll schreibt eine Zeile pro gesehener Abfahrt; dieselbe Fahrt erscheint
mehrfach. Dedupliziert wird erst zur Analysezeit auf `(trip_id, stop_id, planned_when)`.

**Warum:** So bleibt erhalten, *wie sich eine Verspätungsprognose entwickelt*, während
sich das Fahrzeug nähert. Das ist eine eigene Teilfrage und zusätzlich das Rohmaterial
für das Nowcast-Modell (siehe 2026-08-10, Zielgröße).

**Verworfen:** Upsert beim Schreiben — hätte Speicher gespart, aber die Prognose-
Entwicklung unwiederbringlich vernichtet.

---

## 2026-08-10 — Wetter wird nachgeladen, Verkehr wird live geloggt

**Was:** Verkehrsdaten laufen kontinuierlich mit (GitHub Actions, alle 15 min).
Wetterdaten werden **nicht** geloggt, sondern bei Bedarf in einem Durchgang geholt.

**Warum:** Asymmetrie der Nachladbarkeit. Der DWD veröffentlicht Stationsmessungen
rückwirkend (verifiziert 2026-08-10: ~16 h Verzug, `/recent/`-Archiv hält ~13.200
Stundenwerte ≈ 550 Tage). Das BVG-Realtime-Feed dagegen ist unwiederbringlich weg,
wenn es nicht im Moment des Auftretens erfasst wird. Also: das Unwiederbringliche
zuerst sichern, das Nachladbare später holen.

**Verworfen:** Ein zweiter Dauer-Logger für Wetter — doppelte Ausfallfläche ohne
jeden Gewinn.

**Offen:** `fetch_weather.py` liest nur `/recent/` (~550 Tage, also zurück bis ca.
Februar 2025). Für Bahndaten ab 2024-07 müsste zusätzlich das `/historical/`-Archiv
angebunden werden.

---

## 2026-08-10 — DWD-Station 00433 Berlin-Tempelhof

**Was:** Stundenwerte von Station 00433 (Temperatur, Luftfeuchte, Niederschlagsmenge,
**Niederschlagsform**, Windgeschwindigkeit und -richtung).

**Warum:** Zentrale Lage und längste Reihe aller Berliner Stationen (seit 1951).
Niederschlagsform ist bewusst dabei: 6 = Regen, 7 = Schnee, 8 = beides — Schnee ist
für Verspätungen der interessante Fall, und die reine Niederschlags*menge* würde ihn
verstecken.

**Verworfen:** 00403 Dahlem, 00400 Buch, 00420 Marzahn, 00427 BER — alle brauchbar,
aber kürzer bzw. randlagig.

**Fehlerquelle, die ins Kapitel gehört:** Eine einzige Station repräsentiert das
gesamte Stadtgebiet. Berliner Sommergewitter sind kleinräumig — ein Gewitter über
Spandau taucht in Tempelhof womöglich gar nicht auf. Das dämpft jeden gemessenen
Wettereffekt systematisch nach unten (Messfehler in der erklärenden Variable →
Regressionsverzerrung Richtung null).

⚠️ **Falle:** Berlin-Alexanderplatz (00399) und Berlin-Tegel (00430) sind **tote
Stationen** (Reihen enden 2011 bzw. 2021). Plausible Namen, keine aktuellen Daten.

---

## 2026-08-10 — Hosting auf GitHub Actions statt VPS

**Was:** Ein Runner pollt alle 15 min und committet die Daten zurück ins Repo.

**Warum:** Kostenlos und ohne Kreditkarte (öffentliches Repo = unbegrenzte
Actions-Minuten). Die Daten-Commits gelten zugleich als Repo-Aktivität.

**Verworfen:** Oracle Always-Free-VM (verlangt Karte zur Identitätsprüfung), Raspberry
Pi (kein Dauerbetrieb sichergestellt).

**Bewusst akzeptierter Nachteil:** GitHub garantiert Cron-Läufe nicht. Kürzestes
Intervall 5 min, Ausführung „best effort" — Läufe können 5–20 min zu spät kommen oder
unter Last ausfallen. Lücken werden in `observed_at` sichtbar und **ausgewertet, nicht
versteckt**. Zusätzlich: Geplante Workflows werden nach 60 Tagen Repo-Inaktivität
automatisch deaktiviert; ob die Bot-Commits das zuverlässig verhindern, ist nicht
dokumentiert → monatliche manuelle Kontrolle statt Vertrauen auf die Annahme.

---

## 2026-08-10 — Eine gzip-Datei pro Poll statt Anhängen an eine Tagesdatei

**Was:** `data/observations/<Tag>/<Zeitstempel>Z.ndjson.gz`, einmal geschrieben, nie
verändert. Vorher: Anhängen an eine Datei pro Tag.

**Warum:** Zwei Gründe, beide gerechnet, nicht geschätzt.
1. *Größe.* Git speichert bei jedem Commit einen vollständigen neuen Blob der
   geänderten Datei. Bei 96 Commits/Tag an einer auf 5,5 MB wachsenden Tagesdatei
   wären das ~1 GB Arbeitsverzeichnis bis Februar. Gemessene Kompression: 82 kB → 4,9 kB
   (Faktor 16,7), also ~480 kB/Tag bzw. ~86 MB bis Februar.
2. *Konflikte.* Eindeutige Dateinamen machen Schreibkonflikte zwischen gleichzeitigen
   Läufen strukturell unmöglich. Damit entfiel der `git pull --rebase`-Schritt im
   Workflow — genau der Schritt, der gegen den flachen Klon von `actions/checkout`
   fehlschlagen und einen Poll stillschweigend verlieren konnte.

**Zeitpunkt:** Umstellung am Tag 1 bei einem einzigen geloggten Poll. Später hätte sie
ein Umschreiben der Git-Historie erfordert.

**Verworfen:** Unkomprimiertes NDJSON pro Poll (im GitHub-UI lesbar, löst aber das
Größenproblem nicht); Beibehalten der Tagesdatei (verlässt sich darauf, dass Gits
Delta-Kompression es schon richten wird).

---

## 2026-08-10 — Zielgröße: Fahrplanzeitpunkt-Vorhersage (A) als Hauptergebnis, Nowcast (B) als Nebenexperiment

**Was:** Zwei getrennt ausgewertete Aufgaben.
- **(A) Vorhersage zum Fahrplanzeitpunkt** — aus Linie, Haltestelle, Stunde, Wochentag,
  Kalender und Wetter. **Keinerlei Echtzeitinformation über genau die Fahrt, die
  vorhergesagt wird.**
- **(B) Nowcast** — (A) zuzüglich der ~15 min vor Abfahrt gemeldeten Verspätung.

**Warum:** Ohne diese Trennung ist die zweite Hälfte der Forschungsfrage („welche
Faktoren treiben sie tatsächlich?") nicht beantwortbar. Darf das Modell die
Echtzeit-Verspätung derselben Fahrt sehen, gibt es sie im Wesentlichen nur wieder;
dieses eine Merkmal dominiert dann jede Wichtigkeitsanalyse und alle übrigen Faktoren
verschwinden dahinter. Das ist Leakage im Hinblick auf die Fragestellung, auch wenn es
formal keines im Hinblick auf die Zeitachse ist.

**Nebengewinn:** Der *Abstand* zwischen (A) und (B) ist selbst ein Ergebnis — er
beziffert, wieviel Echtzeitdaten überhaupt wert sind.

---

## 2026-08-10 — `delay_in_min` im Bahn-Datensatz ist die **Abfahrts**verspätung (empirisch geklärt)

**Was:** `piebro/deutsche-bahn-data` dokumentiert die Spalte nur als „Delay in
minutes". Jede Zeile ist ein Halt und enthält Ankunfts- *und* Abfahrtszeiten — die
Angabe ist also mehrdeutig.

**Belegt statt angenommen:** Beide Kandidaten rekonstruiert und verglichen
(2025-01, 1,5 Mio. Zeilen):

| Kandidat | n | exakte Übereinstimmung | Korrelation |
|---|---|---|---|
| `departure_change_time − departure_planned_time` | 1.574.895 | **100,0 %** | **1,000** |
| `arrival_change_time − arrival_planned_time` | 1.573.442 | 61,6 % | 0,965 |

→ Es ist eindeutig die Abfahrtsverspätung.

**Zweiter Fund dabei:** `*_change_time` ist **null, wenn nichts abweicht** — also
genau bei den pünktlichen Zügen. Eine Differenzbildung ohne vorheriges Auffüllen
hätte jeden pünktlichen Zug zu `NaN` gemacht und aus der Auswertung geworfen. Das
hätte die gemessene mittlere Verspätung systematisch nach oben verzerrt. Behoben in
`_elapsed_min()`.

**Außerdem:** Das README des Datensatzes ist veraltet — es beschreibt eine Spalte
`train_name`, die im Parquet nicht existiert (dort: `train_number`, `line_number`).
Deshalb wird das Schema zur Laufzeit ausgegeben und geprüft, statt der Dokumentation
zu vertrauen.

---

## 2026-08-10 — Baseline: Gruppen-**Median** für MAE, Gruppen-**Mittelwert** für RMSE

**Was:** Die ursprüngliche Baseline („mittlere Verspätung je Zugtyp × Stunde ×
Wochentag") war **schlechter als die triviale Vorhersage 0**. Kein Bug — eine falsch
spezifizierte Baseline.

**Warum:** Der MAE wird vom **Median** minimiert, der RMSE vom **Mittelwert**. Die
Verspätungsverteilung ist stark rechtsschief (Mittelwert 3,20 min, Median 1,00 min,
14,0 % über 5 min), also liegen Gruppenmittelwerte systematisch zu hoch, wenn in MAE
gemessen wird.

**Messwerte (2025-01, deutschlandweit, Testfenster 22.–31.01.2025, 451.441 Zeilen):**

| Prädiktor | MAE (min) | RMSE (min) |
|---|---|---|
| Vorhersage 0 (naiv) | 3,126 | 8,201 |
| globaler Median | 2,897 | 7,879 |
| globaler Mittelwert | 3,720 | 7,597 |
| **Gruppen-Median** (Zugtyp × Stunde × Wochentag) | **2,845** | 7,627 |
| **Gruppen-Mittelwert** | 3,483 | **7,376** |

**Zu schlagende Werte (deutschlandweit, 2025-01): MAE 2,845 min, RMSE 7,376 min.**

**Nur Berlin (11 Stationen, 107.083 Testzeilen):** MAE 1,540 / RMSE 4,610. Berliner
Züge sind deutlich pünktlicher (Mittelwert 1,68 min statt 3,20 min; 5,6 % statt 14,0 %
über 5 min).

**Konsequenz für alles Weitere:** Immer MAE **und** RMSE berichten. Ein einzelner Wert
verbirgt, dass die beiden Maße verschiedene Prädiktoren bevorzugen — und ein Modell,
das nur gegen die jeweils schwächere Baseline antritt, sieht besser aus als es ist.

**Verworfen:** Nur den MAE berichten (verstünde das schiefe Verteilungsproblem nicht);
Verspätungen vorher log-transformieren (negative Verspätungen — verfrühte Abfahrten —
existieren real, z. B. Zugtyp RSM mit −3,46 min Mittelwert).

---

## 2026-08-10 — Novitätsanspruch korrigiert: Berliner S-Bahn ist **nicht** neu, U-Bahn/Tram/Bus schon

**Was:** Das README behauptete, es gebe „no public historical BVG delay dataset". Das
ist so **falsch** und wurde korrigiert.

**Befund:** `piebro/deutsche-bahn-data` enthält die Berliner S-Bahn — allein im Januar
2025 **296.163 Zeilen** vom Zugtyp `S` an 11 Berliner Bahnhöfen (Ostkreuz,
Friedrichstraße, Hauptbahnhof, Südkreuz, Gesundbrunnen, Ostbahnhof, Lichtenberg,
Zoologischer Garten, Potsdamer Platz, Wannsee, Spandau), rückwirkend bis 2024-07. Die
S-Bahn Berlin GmbH ist eine DB-Tochter und erscheint deshalb in der DB-Fahrplan-API.

**Was weiterhin neu ist:** U-Bahn, Tram und Bus — also der von der BVG selbst
betriebene Verkehr — kommen in keinem öffentlichen historischen Datensatz vor. Im
eigenen Log sind das rund zwei Drittel jedes Polls (Bus 55, U-Bahn 46, Tram 46 von
231 Abfahrten). **Dort liegt der eigene Beitrag.**

**Warum das ein Gewinn und kein Verlust ist:** Die eigenen Logs erfassen die S-Bahn an
Zoologischer Garten und Hauptbahnhof — beide Stationen sind auch im Bahndatensatz
enthalten. Damit lässt sich die selbst erhobene Messung gegen eine **unabhängige
Quelle validieren**. Eine externe Validierung des eigenen Datensatzes ist methodisch
deutlich mehr wert als der ursprüngliche Alleinstellungsanspruch.

**Konsequenz:** Der Novitätsanspruch wird auf U-Bahn/Tram/Bus eingegrenzt, und die
S-Bahn-Überlappung wird als Validierungsexperiment ausgewiesen — nicht verschwiegen.

---

## 2026-08-10 — Schulferien fest im Code statt API-Abfrage zur Laufzeit

**Was:** Die Berliner Schulferien stehen als Tabelle in `analysis/calendar_de.py`.
Quelle: OpenHolidays API (openholidaysapi.org, EU-gefördert), abgefragt am 2026-08-10
für DE-BE. Aktualisierbar über `python analysis/calendar_de.py --refresh`, das einen
neuen Block zum Einsetzen ausgibt.

**Warum:** `ferien-api.de` — die naheliegende Wahl — liefert für Berlin 2026 und 2027
**eine leere Liste** zurück (getestet 2026-08-10). Ein solcher Fehler stürzt nicht ab:
Er markiert stillschweigend jeden Tag als Schultag und schwächt damit einen realen
Effekt ab, ohne dass irgendetwas auffällt. Zweitens muss die Auswertung im Januar 2027
und für eine Jury danach reproduzierbar bleiben — eine eingecheckte Tabelle kann nicht
offline gehen.

**Verworfen:** Laufzeit-Abfrage einer Ferien-API (siehe oben); die Termine selbst
abtippen (fehleranfällig und ohne Beleg).

**Gesetzliche Feiertage** kommen dagegen aus dem Paket `holidays`
(`holidays.Germany(subdiv="BE")`) — offline, versioniert, und es kennt Berliner
Besonderheiten wie den Frauentag am 8. März.

**Glücklicher Umstand:** Die Sommerferien 2026 enden am 22.08.2026, also elf Tage nach
Messbeginn. Der Kontrast Ferien/Schulzeit liegt damit direkt am Anfang der Messreihe
und nicht erst Monate später.

---

## 2026-08-10 — Kalendermerkmale in Ortszeit, Wetter-Join in UTC

**Was:** Stunde, Wochentag, Berufsverkehrs-Flags usw. werden aus **Europe/Berlin**
berechnet; der Wetter-Join läuft dagegen über die **UTC**-Stunde.

**Warum:** Berufsverkehr richtet sich nach der Uhr an der Wand, nicht nach UTC. Würde
man die Stunde aus UTC ableiten, verschöbe sich jedes Kalendermerkmal um eine Stunde,
sobald die Sommerzeit endet — und zwar am **25.10.2026**, also mitten im Messzeitraum.
Der DWD stempelt seine Stundenwerte umgekehrt in UTC (`MESS_DATUM`), deshalb ist dort
UTC richtig. Beide Zeitbasen sind bewusst gewählt, nicht zufällig gemischt.

---

## 2026-08-10 — `lead_time_s`: das Label ist eine Prognose, keine Messung

**Was:** Für jede Abfahrt wird mitgeschrieben, wie lange vor der geplanten Abfahrt die
letzte Beobachtung lag.

**Warum das die wichtigste eigene Fehlerquelle ist:** Die BVG-API liefert die
*aktuelle Schätzung* der Verspätung. Sobald ein Fahrzeug abgefahren ist, verschwindet
es von der Anzeige — die tatsächlich realisierte Verspätung wird also nie direkt
beobachtet. Das Label ist die letzte Schätzung vor Abfahrt.

**Gemessen (erste 444 Abfahrten):** Median 7,7 min, 95 %-Quantil 18,5 min, und in
14,0 % der Fälle **negativ**, d. h. die Abfahrt stand zum Beobachtungszeitpunkt noch
auf der Anzeige, obwohl ihre planmäßige Zeit schon vorbei war.

**Der subtile Teil — ein Selektionseffekt:** Ein verspätetes Fahrzeug bleibt *länger*
auf der Anzeige und wird deshalb näher an seiner echten Abfahrt beobachtet als ein
pünktliches. Die Labelqualität ist also **nicht gleichmäßig** über den Wertebereich
verteilt, sondern gerade dort am besten, wo die Verspätungen am größten sind. Das
gehört so in die Diskussion und wird geprüft, indem der Modellfehler gegen
`lead_time_s` aufgetragen wird.

---

## 2026-08-10 — Analyse-Abhängigkeiten getrennt von `requirements.txt`

**Was:** Neue Datei `requirements-analysis.txt` (pandas, pyarrow, huggingface_hub,
holidays, scikit-learn, LightGBM, SHAP, matplotlib). `requirements.txt` enthält nur
noch `httpx`.

**Warum:** Der Actions-Workflow führt bei **jedem** 15-Minuten-Poll
`pip install -r requirements.txt` aus. Lägen pandas und LightGBM darin, würde aus
einem 25-Sekunden-Job ein mehrminütiger — 96-mal am Tag, ohne jeden Nutzen, denn der
Logger braucht ausschließlich `httpx`.

---

## 2026-08-10 — Messung: GitHub führt `*/15` faktisch nur **stündlich** aus

**Was:** Der Cron läuft — aber deutlich seltener als konfiguriert. Erste Messung
über die ersten drei Betriebsstunden (15:17–18:27 UTC):

| | |
|---|---|
| geplante Läufe laut `*/15` | ~9 |
| tatsächliche Läufe | 4 |
| **Abdeckung** | **44,4 %** |
| längste Lücke | 63 min |

Die beiden planmäßigen Läufe kamen um 16:24 und 17:27 UTC — also im Abstand von
etwa einer Stunde, nicht von 15 Minuten. Der stündliche Dashboard-Workflow
(`7 * * * *`) lief dagegen pünktlich. Das Muster passt zu GitHubs dokumentiertem
Verhalten, hochfrequente Zeitpläne unter Last zu verwerfen.

**Warum das ernst ist:** Verworfene Slots sind keine Verzögerung, sondern
**endgültiger Datenverlust** — dieselbe Unwiederbringlichkeit, die überhaupt der
Grund war, früh mit dem Loggen anzufangen. Bei rund einem Poll pro Stunde statt
vier ist die Datendichte viergeteilt, und bei 30 Minuten Vorschau entstehen zwischen
zwei Polls Abfahrten, die **nie** beobachtet werden.

**Wie es gefunden wurde:** durch das Dashboard (`scripts/collection_dashboard.py`),
das Soll- gegen Ist-Slots stellt. Genau dafür misst es Abdeckung und nicht nur
Zeilenzahl — „wir haben N Zeilen" hätte das Problem vollständig verdeckt.

**Entschieden (2026-08-10):** zwei sich ergänzende Änderungen statt Verzicht auf
Dichte.

1. **Vorschaufenster von 30 auf 65 Minuten.** Ist das Fenster länger als der
   schlimmstenfalls auftretende Poll-Abstand, wird **jede** Abfahrt mindestens
   einmal gesehen — auch wenn ein geplanter Lauf ausfällt. Das beseitigt den
   eigentlichen Schaden (nie beobachtete Abfahrten), nicht nur die Symptomatik.
2. **Jeder Lauf pollt in einer Schleife statt einmal**
   (`timeout 3300 python -m transit_logger.logger --loop 900 --out ndjson`).
   Damit hängt die Messdichte nicht mehr davon ab, wie oft GitHub auslöst: ein
   einziger gestarteter Lauf deckt ~55 Minuten mit vier Zyklen ab. Über die
   `concurrency`-Gruppe startet ein wartender Lauf unmittelbar nach dem
   vorherigen, die Abdeckung wird also durchgehend.

**Dabei gefundener Folgefehler:** `RESULTS = 60` begrenzte die Antwort pro
Haltestelle. Mit dem längeren Fenster liefert allein der Alexanderplatz **195**
Abfahrten — die alte Grenze hätte über zwei Drittel davon **stillschweigend**
abgeschnitten. Auf 250 angehoben, und `poll_once` warnt jetzt aktiv, falls die
Grenze je erreicht wird. Genau diese Art Fehler wäre in den Daten unsichtbar
geblieben: keine Fehlermeldung, nur weniger Zeilen. Messwerte danach: 614 statt
231 Abfahrten pro Zyklus, Maximum 195 pro Halt.

**Ebenfalls gehärtet:** Die Zyklusdatei wird jetzt erst als `.tmp` geschrieben und
dann per `os.replace` umbenannt. Da der Prozess unter `timeout` läuft, kann er
mitten im Schreiben abgebrochen werden; eine halb geschriebene `.gz`-Datei wäre
ein unlesbares Loch in der Messreihe. So ist ein Zyklus entweder vollständig oder
gar nicht vorhanden.

**Bewusst akzeptierter Preis (1):** Der Runner läuft damit nahezu durchgehend
(~20–24 h/Tag). Auf einem öffentlichen Repo sind Actions-Minuten unbegrenzt, und
die Läufe erzeugen genau die Forschungsdaten, für die dieses Repo existiert.
Sollte GitHub das drosseln, bleibt der Umzug auf einen Dauerbetrieb-Rechner
(`scripts/transit-logger.service`) der Rückfallweg.

---

## 2026-08-10 — Poll-Protokoll für den NDJSON-Backend (stiller Fehlschlag behoben)

**Wie es auffiel:** Im ersten Schleifen-Lauf lieferte der mittlere Zyklus
`logged 0 departures`:

```
18:31:53  logged 611 departures
18:47:31  logged 0 departures     <-- ?
19:01:52  logged 533 departures
```

Die Ursache ließ sich **nur aus der Laufzeit erschließen**: Ein normaler Zyklus
dauert ~5 s, dieser 43 s (Start 18:46:48, Ausgabe 18:47:31). Bei
`HTTP_TIMEOUT_S = 20` entspricht das etwa zwei in den Timeout gelaufenen Stops —
also ein Netz-/API-Aussetzer, keine leere Antwort.

**Der eigentliche Fehler:** Beide Fehlerzweige in `poll_once` schrieben
ausschließlich nach SQLite (`if conn is not None: log_poll(...)`). Im
NDJSON-Backend — dem, das produktiv in der CI läuft — ist `conn` immer `None`.
Ein fehlgeschlagener Poll hinterließ damit **keinerlei Spur**: keine
Log-Zeile, keine Datei, nichts. Zusätzlich wurde die Zyklusdatei nur bei
`cycle_rows` ≠ leer geschrieben, ein Totalausfall also gar nicht.

**Warum das für die Auswertung gefährlich ist:** Ein Poll, der lief und an dem
die API scheiterte, war in den Daten **byteweise identisch** mit einem Slot, den
GitHub nie ausgelöst hat. Die Abdeckungsanalyse hätte einen fremden
API-Ausfall dem GitHub-Scheduler zugeschrieben — eine falsche Ursachenzuordnung
mitten im Kapitel Fehlerquellen.

**Behoben:**
1. Stop-Fehler werden **immer** nach stdout gemeldet (in den Actions-Logs sichtbar),
   unabhängig vom Backend.
2. Pro Zyklus entsteht eine kleine Statusdatei `<stamp>Z.poll.json` mit dem Ergebnis
   je Stop (`ok` / `http_error` / `exception` samt Ursache). Bewusst als eigene
   Datei, damit die Abfahrtszeilen genau ein Schema behalten.
3. Die Zyklusdatei wird **auch leer** geschrieben. Leere Datei + Statusdatei heißt
   „gepollt, API ausgefallen"; gar keine Datei heißt „Slot nie ausgeführt".
4. Das Dashboard liest die Statusdateien, zählt solche Zyklen als stattgefunden und
   weist Stop-Fehler getrennt von Planungslücken aus.

**Geprüft** gegen einen erzwungenen Totalausfall (`API_BASE` auf einen toten Port):
vier Fehler protokolliert, Ursache je Stop erfasst, leere Zyklusdatei geschrieben,
Dashboard weist ihn als API-Ausfall statt als Lücke aus. Die dabei erzeugten
synthetischen Datensätze wurden anschließend aus `data/observations/` entfernt —
in den Forschungsdaten stehen ausschließlich echte Messungen.


---

## 2026-08-10 — Datenverlust durch abgelehnten Push (Vorfall, Ursache, Behebung)

**Was passiert ist:** Lauf `31419516255` pollte 55 Minuten lang korrekt vier Zyklen
(611 / 0 / 533 / 509 Abfahrten), scheiterte dann aber am abschließenden Push:

```
! [rejected]  main -> main (fetch first)
```

Drei Zyklusdateien mit rund **1.650 Abfahrten sind endgültig verloren** — der
Runner wird nach dem Lauf samt Dateisystem verworfen. Das ist genau die
Unwiederbringlichkeit, wegen der dieses Projekt überhaupt früh mit dem Loggen
begonnen hat.

**Ursache 1 — falsche Begründung beim Entfernen des Rebase.** Der Schritt
`git pull --rebase` war mit dem Argument gestrichen worden, eindeutige Dateinamen
machten Konflikte unmöglich. Das verwechselt zwei verschiedene Dinge:
eindeutige Dateinamen verhindern **Merge-Konflikte**, aber ein Push wird
zurückgewiesen, sobald das Remote *irgendeinen* neuen Commit hat — ob er die
gleichen Dateien berührt oder nicht. Bei einem 55-Minuten-Lauf ist das der
Normalfall, nicht der Ausnahmefall.

**Ursache 2 — alles hing an einem einzigen Schritt.** Ein Commit am Ende des Laufs
stellte die Daten aller vier Zyklen hinter einen einzigen fehlbaren Vorgang. Ein
abgelehnter Push kostete damit nicht einen Zyklus, sondern alle.

**Behoben:**
1. Der Workflow schleift jetzt selbst und **committet nach jedem Zyklus**
   (`--once` statt `--loop`). Ein fehlgeschlagener Push kostet höchstens einen
   Zyklus statt vier.
2. `git pull --rebase` ist zurück, mit fünf Wiederholungen und **ohne** `|| true`.
   Da Dateinamen weiterhin nie kollidieren, kann der Rebase selbst nicht in einen
   Konflikt laufen.
3. Der Schritt endet mit Exit-Code ≠ 0, wenn die Versuche erschöpft sind — der
   Lauf schlägt also sichtbar fehl, statt Daten stillschweigend zu verlieren.

**Geprüft am reproduzierten Rennen, nicht am Glücksfall:** Während Lauf
`31424332673` lief, wurde absichtlich ein fremder Commit auf `main` gepusht —
exakt die Konstellation, an der der vorherige Lauf zerbrach. Ergebnis in der
Historie:

```
9aa681b data: poll 2026-08-10T19:44Z   <- 2. Zyklus, sauber obendrauf gepusht
bbb3f68 test: move remote during run   <- der störende Commit
b59ae58 data: poll 2026-08-10T19:29Z   <- 1. Zyklus
```

Der Lauf hat über den fremden Commit rebased und erfolgreich gepusht.

**Was daraus für die Langfassung folgt:** Bei einer selbst erhobenen Messreihe ist
nicht nur die Messung selbst eine Fehlerquelle, sondern auch der **Transportweg der
Daten**. Ein Fehler zwischen Messung und Speicherung ist von einem Messausfall in
den Daten nicht zu unterscheiden — und war hier obendrein durch eine plausible,
aber falsche Annahme verursacht. Deshalb protokolliert der Logger inzwischen jeden
Poll (siehe Eintrag zum Poll-Protokoll), und das Dashboard weist Abdeckung getrennt
von API-Fehlern aus.

---

## 2026-08-17 — Die Zielgröße ist quantisiert und extrem nulllastig (Konsequenz für die Modellwahl)

**Anlass:** Rückfrage, ob „0 min" auf dem Dashboard stimmen kann.

**Es stimmt — und zwar als *Median*, nicht als Mittelwert.** Über 35.235 nicht
ausgefallene Abfahrten (7 Tage):

| | |
|---|---|
| exakt 0 | **74,4 %** |
| verspätet (> 0) | 17,9 % |
| **verfrüht (< 0)** | **7,7 %** |
| ohne Echtzeitwert (null) | 7,9 % |
| Median / Mittelwert | **0,00 min / 0,50 min** |

**Befund 1 — die Daten sind echt, kein zurückgespiegelter Fahrplan.** Drei
unabhängige Belege: (a) `null` existiert getrennt von `0`, die API unterscheidet
also „keine Echtzeit" von „pünktlich"; (b) es gibt **negative** Verspätungen (Bus
13,7 %, Tram 12,8 % zu früh) — ein bloß zurückgegebener Fahrplan könnte das nie
erzeugen; (c) die Produkte unterscheiden sich stark (Express 45,1 % pünktlich,
Mittel 8,9 min gegenüber S-Bahn 88,1 %, Mittel 0,4 min), passend zum Befund aus
dem Bahndatensatz.

**Befund 2 — die Verspätung ist auf ganze Minuten quantisiert.** 100,00 % aller
Werte sind Vielfache von 60 s, insgesamt nur 75 verschiedene Werte. „Verspätung =
0" heißt also **„unter einer Minute"**, nicht „sekundengenau pünktlich". Das ist
eine Auflösungsgrenze der Messung und gehört als solche in die Fehlerquellen:
Unterschiede unterhalb einer Minute sind grundsätzlich nicht beobachtbar.

**Befund 3 — Verspätung ist ein seltenes Ereignis, kein Normalzustand.** Der
Mittelwert entsteht fast vollständig im Rand der Verteilung:

| Bereich | Anteil der Abfahrten | Anteil an der Gesamtverspätung |
|---|---|---|
| verfrüht | 7,7 % | −24,3 % |
| exakt 0 | 74,4 % | 0,0 % |
| 1–2 min | 12,1 % | 31,0 % |
| 3–5 min | 3,5 % | 25,7 % |
| **6+ min** | **2,3 %** | **67,6 %** |

Das schlechteste **1 %** der Abfahrten trägt **48,6 %** aller Verspätungsminuten.

**Konsequenz für die Modellierung — und der Grund, das hier festzuhalten:** Eine
MAE-Regression auf diese Zielgröße ist nahezu wertlos. Die konstante Vorhersage 0
erreicht bereits einen MAE von ~0,50 min und schlägt damit die meisten Modelle,
ohne irgendetwas erklärt zu haben. Die inhaltlich sinnvolle Aufgabe ist die
**unbalancierte Klassifikation** („Verspätung ≥ 3 min", ~5,8 % positive Fälle)
bzw. die Modellierung des Randes. Das ist keine Notlösung, sondern folgt direkt
aus der gemessenen Verteilung — und es beantwortet die Forschungsfrage besser:
Gefragt ist, welche Faktoren Verspätung *treiben*, und getrieben wird sie
nachweislich von den seltenen großen Fällen, nicht vom Normalbetrieb.

---

## 2026-08-17 — Kernbefund: Je schwerer die Störung, desto besser vorhersagbar

**Anlass:** Kritische Prüfung, ob das Projekt mit dieser Datenlage tragfähig ist.

**Messung** (7 Tage, 32.450 auswertbare Abfahrten, zeitlich getrennter Test):

| Ziel | Anteil | Ereignisse | GBM ROC-AUC | Baseline (Linie × Stunde) | Gewinn |
|---|---|---|---|---|---|
| ≥ 1 min | 17,91 % | 5.813 | 0,695 | 0,644 | +0,051 |
| ≥ 3 min | 5,78 % | 1.875 | 0,751 | 0,684 | +0,067 |
| ≥ 5 min | 3,00 % | 973 | 0,772 | 0,637 | +0,135 |
| **≥ 10 min** | **1,12 %** | **364** | **0,849** | 0,683 | **+0,166** |

**Befund:** Schwere und Vorhersagbarkeit steigen **gemeinsam**. Verspätungen unter
einer Minute sind Rauschen und praktisch nicht vorhersagbar; ernsthafte Störungen
ab 10 Minuten sind deutlich systematisch (AUC 0,849, PR-AUC 0,222 bei 0,63 %
Positivrate im Test — **35,5-facher** Lift gegenüber Zufall). Auch der *Mehrwert
des Modells* gegenüber der trivialen Nachschlagetabelle wächst mit der Schwere
(+0,051 → +0,166).

**Warum das die Fragestellung schärft statt sie zu beschädigen:** Dieselben
seltenen Ereignisse tragen den Großteil der Gesamtverspätung (2,3 % der Abfahrten
= 67,6 % aller Verspätungsminuten, siehe vorheriger Eintrag). Die praktisch
relevanten *und* die statistisch vorhersagbaren Fälle sind also dieselben. Die
starke Nulllastigkeit der Zielgröße ist damit kein Defekt der Daten, sondern
verweist auf die richtige Zielgröße: **nicht „wie viele Minuten Verspätung", sondern
„kommt es zu einer ernsthaften Störung".**

**Was ausdrücklich NICHT hilft — mit Zahlen belegt:**
- **Wetter:** Beitrag −0,016 (also nichts). Bislang jedoch **nur Sommerdaten**,
  ohne Schnee und Eis. Der eigentliche Test steht mit den Winterdaten Nov–Jan an.
- **Kalender:** Schulferien, Feiertage, Wochenende — jeweils ±0,000.
- **Netzzustand** (Verspätungsquote derselben Linie/Haltestelle in der
  vorangehenden Stunde, um 30 min verzögert und damit leckagefrei): nur **+0,015
  AUC**. Die ursprüngliche Vermutung, das Merkmalsset sei zu dünn und Netzzustand
  würde viel bringen, ist damit **widerlegt** — festgehalten, weil eine widerlegte
  Hypothese genauso zum Ergebnisteil gehört wie eine bestätigte.

**Vorläufige Antwort auf „welche Faktoren treiben sie tatsächlich?":** Verspätung
in Berlin ist **strukturell, nicht umweltbedingt** — sie hängt an Linie
(+0,136 AUC), Verkehrsmittel (+0,060) und Tageszeit, nicht am Wetter und nicht am
Kalender. Das ist ein belastbares und der Alltagsintuition zuwiderlaufendes
Ergebnis.

**Einschränkung, die mitgeschrieben gehört:** Die Zeile „≥ 10 min" beruht auf 364
Ereignissen, im Testfenster auf ~110. Das Konfidenzintervall ist entsprechend
breit. Bis Ende Januar sind rund 9.000 solcher Ereignisse zu erwarten; erst dann
ist der Wert belastbar. `analysis/signal_check.py --sweep` reproduziert die
Tabelle jederzeit.

---

## 2026-08-23 — Ausfall der Datenquelle: transport.rest ist seit 2026-08-20 tot

**Vorfall:** Seit dem **2026-08-20** schlagen **100 %** aller Polls fehl —
`ConnectError('[Errno 101] Network is unreachable')`. Vier volle Tage, **348
aufeinanderfolgende leere Polls**, null Abfahrten. Die Zahl der erfassten
Abfahrten steht seit dem 19.08. unverändert bei 114.548.

| Tag | Polls | leer |
|---|---|---|
| 2026-08-19 | 94 | 6,4 % |
| **2026-08-20** | 91 | **100 %** |
| **2026-08-21** | 90 | **100 %** |
| **2026-08-22** | 91 | **100 %** |
| **2026-08-23** | 76 | **100 %** |

**Ursache:** `v6.bvg.transport.rest` ist nicht erreichbar — weder von den
GitHub-Runnern noch lokal (IPv4 lehnt sofort ab, IPv6 läuft in den Timeout).
Entscheidend: **alle** transport.rest-Instanzen (`v6.bvg`, `v6.vbb`, `v5.bvg`,
`v6.db`) lösen auf **dieselbe Maschine** auf — `thuya.jannisr.de` /
`162.55.47.160`. Ein einzelner, privat betriebener Server war damit ein *Single
Point of Failure* für den gesamten Datensatz. Die eigene Netzanbindung wurde
gegengeprüft (github.com, example.com: HTTP 200).

**Fehler in der bisherigen Bewertung — der eigentliche Lerneffekt:** Das
Dashboard meldete weiterhin **91,8 % Abdeckung**, weil es *versuchte* Polls
zählt. Tatsächlich nutzbar waren rund **60 %**. Die Trennung von „Poll fand
statt" und „Poll lieferte Daten" war bereits eingebaut (Eintrag zum
Poll-Protokoll) — sie wurde aber nicht prominent genug angezeigt, sodass ein
viertägiger Totalausfall hinter einer guten Kennzahl verschwand. Kennzahl und
Nutzbarkeit müssen dasselbe messen, sonst beruhigt die Kennzahl, statt zu warnen.

**Entscheidung: parallele Erfassung des offiziellen VBB-GTFS-Realtime-Feeds**,
ohne sofortige Vollmigration.

Quelle: `https://production.gtfsrt.vbb.de/data` — offiziell, **ohne
Authentifizierung**, 60 Anfragen/min, CC-BY 4.0, betrieben von VBB selbst statt
von einer Privatperson.

Gemessen am 2026-08-23: Gesamtfeed 6,6 MB, 6.546 Fahrten, 131.689
Stop-Time-Updates. Gefiltert auf die vier Haltestellen und 65 Minuten Vorschau
bleiben **399 Datensätze, davon 73 % mit Verspätungsangabe** — pro Zyklus 7,4 kB
gzip, also ~0,7 MB/Tag. Die Haltestellen-IDs sind als DHID kodiert
(`de:11000:900100003::3`) und enthalten die bereits verwendeten VBB-Nummern, die
beiden Quellen bleiben also verknüpfbar. Konsistenzprüfung: bei **290 von 290**
Datensätzen gilt `planned_when + delay_s == when_est`.

⚠️ Die zunächst gemessenen „nur 8,4 % mit Verspätung" waren ein **Artefakt der
Auswertung**: Der Feed enthält überwiegend Fahrten Stunden im Voraus, die
naturgemäß noch keine Echtzeit haben. Innerhalb des relevanten 65-Minuten-Fensters
sind es 73 %. Festgehalten, weil die falsche Zahl beinahe zur Verwerfung einer
brauchbaren Quelle geführt hätte.

**Warum parallel und nicht sofort migrieren:** Nicht erfasste Echtzeitdaten sind
unwiederbringlich, Parse-Entscheidungen dagegen jederzeit revidierbar — dieselbe
Asymmetrie, die schon die Trennung „Verkehr live loggen, Wetter nachladen"
begründet hat. Der alte Logger läuft weiter, falls transport.rest zurückkehrt;
keiner der beiden darf den Zyklus abbrechen.

**Konsequenz für die Langfassung:** Die Abhängigkeit von einer einzigen,
privat betriebenen Schnittstelle war ein methodisches Risiko, das im Nachhinein
vermeidbar gewesen wäre. Für eine über Monate laufende Eigenerhebung gehört
Quellenredundanz von Beginn an zum Versuchsaufbau — und eine Kennzahl, die
Ausfall nicht als Ausfall anzeigt, ist Teil desselben Fehlers.

---

## 2026-09-03 — Nachprüfung mit 232.799 Abfahrten: Kernbefund bestätigt, Modellvorteil geschrumpft

**Anlass:** Der Befund vom 17.08. beruhte auf 7 Tagen und nur 364 Ereignissen der
Klasse „≥ 10 min". Damals wurde ausdrücklich festgehalten, dass das
Konfidenzintervall breit ist. Jetzt liegen **232.799 Abfahrten** vor (24 Tage,
209.798 mit Echtzeitwert), also die fällige Nachprüfung.

**Bestätigt:** Schwere und Vorhersagbarkeit steigen weiterhin gemeinsam.

| Ziel | Ereignisse | GBM AUC | Baseline (Linie × Stunde) | Gewinn |
|---|---|---|---|---|
| ≥ 1 min | 42.815 | 0,694 | 0,663 | +0,031 |
| ≥ 3 min | 15.916 | 0,741 | 0,718 | +0,023 |
| ≥ 5 min | 8.578 | 0,772 | 0,739 | +0,032 |
| ≥ 10 min | 3.306 | **0,805** | 0,765 | **+0,040** |

**Korrigiert — und das ist der wichtigere Teil:** Die früher berichteten 0,849 bei
„≥ 10 min" waren **zu optimistisch**; mit dem Zehnfachen an Ereignissen sind es
0,805. Vor allem aber ist der **Vorsprung des Modells gegenüber der trivialen
Nachschlagetabelle von +0,166 auf +0,040 zusammengeschrumpft**: Mit mehr Daten
wird die historische Quote je (Linie × Stunde) selbst deutlich besser
(0,683 → 0,765). Beim PR-AUC ist die Baseline dem GBM sogar **überlegen**
(0,157 gegenüber 0,115).

**Ehrliche Konsequenz:** Der aufwendige Lernalgorithmus schlägt eine
Zwei-Spalten-Tabelle nur noch knapp — bei einer Metrik gar nicht. Genau dieser
Befund gehört prominent in die Ergebnisse und nicht in eine Fußnote. Er ist
zugleich ein Ergebnis über den Gegenstand: Verspätungsrisiko in Berlin ist
weitgehend eine **stabile Eigenschaft der Linie zur Tageszeit** und kaum ein
komplexes Zusammenspiel wechselnder Umstände.

**Offen (nicht als Ergebnis ausgeben, sondern erst prüfen):** Das GBM läuft mit
Standard-Hyperparametern und **ohne Klassengewichtung** bei 1,58 % Positivrate.
Der schlechtere PR-AUC kann daher ebenso gut ein Modellierungsmangel wie eine
echte Obergrenze sein. Vor jeder Schlussfolgerung: Klassengewichte, Kalibrierung
und eine saubere Hyperparametersuche.

**Erste Änderung beim Wetter:** Der Wetterblock trägt jetzt **+0,032** statt
−0,016, getragen von Temperatur (+0,0217) und Luftfeuchte (+0,0087). Das ist ein
Vorzeichenwechsel gegenüber dem August, aber klein und noch immer aus einer
warmen Jahreszeit. Ob Temperatur echte Wirkung zeigt oder nur die Jahreszeit
vertritt, ist offen; der belastbare Test bleibt der Winter.

---

## 2026-09-03 — Belastbarkeitsprüfung: Signal echt, Modellvorsprung klein, Zielgröße korrigiert

**Anlass:** Die Frage „zeigen unsere Daten überhaupt etwas?" wurde mit drei
unabhängigen Untersuchungen geprüft (Modellvergleich, Validierungsstatistik,
Merkmalsablation) statt mit einem einzelnen ungetunten Modell.

### 1. Das Signal ist statistisch eindeutig echt

Permutationstest mit **200 vollständigen Neuanpassungen auf zufällig vertauschten
Labels**: Null-Verteilung ROC-AUC **Mittel 0,5001, sd 0,0090, Maximum 0,5258** —
beobachtet **0,8139**. Das sind ~35 Standardabweichungen; p = 0,005 (der Boden bei
200 Permutationen). Ein strengerer Test, der die Labels nur *innerhalb* eines Tages
vertauscht und damit die Tagesbasisrate erhält, ergibt p = 0,020. Das Signal
betrifft also **welche Abfahrt**, nicht bloß **welchen Tag**.

### 2. Zielgröße korrigiert: ≥ 3 min statt ≥ 10 min

Der Eintrag vom 17.08. empfahl „≥ 10 min", weil dort die AUC am höchsten war. Die
Rolling-Origin-Validierung über 7 Folds widerlegt das:

| Ziel | Streuung über Folds (sd) | Modell schlägt Baseline |
|---|---|---|
| ≥ 10 min | **0,089** (0,605–0,890) | ROC 7/7, **PR-AUC nur 3/7** |
| ≥ 3 min | **0,024** (0,736–0,815) | ROC 7/7, **PR 7/7** |

Bei „≥ 10 min" ist die Fold-Streuung **doppelt so groß wie der Vorsprung selbst**
(+0,045) — genau das erklärt den Sprung 0,849 → 0,805. Bei „≥ 3 min" beträgt der
Vorsprung +0,080 ROC mit tagesgeclustertem Konfidenzintervall [+0,065; +0,092].
**„≥ 3 min" ist die verteidigbare Zielgröße.**

### 3. Zentrales Negativergebnis: kein Modell schlägt die Nachschlagetabelle bei ≥ 10 min

PR-AUC bei ≥ 10 min (Positivrate 1,74 %):

| Modell | PR-AUC |
|---|---|
| Mischung (GBM + geglättete Tabelle) | 0,158 |
| **Nachschlagetabelle (Linie × Stunde)** | **0,157** |
| RandomForest (balanced) | 0,156 |
| HistGB getunt | 0,142 |
| HistGB ungetunt (ursprünglich berichtet) | 0,089 |

Die zuvor als offen markierte Frage ist damit beantwortet: Die schwache PR-AUC von
0,089 war tatsächlich **ein Konfigurationsfehler** — mit Klassengewichtung steigt
sie auf 0,148. Aber selbst vollständig getunt schlägt **kein** Verfahren die
einzeilige Nachschlagetabelle. Auf der für seltene Ereignisse maßgeblichen Metrik
bringt Gradient Boosting bei ≥ 10 min keinen Gewinn.

### 4. Zahlenangaben müssen unschärfer werden

Tagesgeclustertes Bootstrap (Tage, nicht Abfahrten, sind die unabhängige Einheit —
eine Fahrt wird an bis zu vier Halten erfasst und Störungen treten gebündelt auf):
ROC-AUC bei ≥ 10 min = **0,81 mit 95 %-Intervall [0,79; 0,85]**. Ein zeilenweises
Bootstrap liefert ein rund **doppelt zu enges** Intervall. Anzugeben ist „etwa 0,8",
nicht „0,805".

### 5. Ein zufälliger Split hätte um +0,098 ROC getäuscht

Zufälliger Zeilen-Split: ROC 0,912 / PR 0,316. Zeitlicher Split: 0,814 / 0,137.
Hält man zusätzlich alle Halte einer Fahrt zusammen, ändert das nur 0,003 — die
Überschätzung stammt also aus **zeitlicher Nähe** (gleicher Tag, gleiches Wetter,
gleiche Störung), nicht aus Mehrfacherfassung. Jede veröffentlichte Zahl muss aus
dem zeitlichen Split stammen.

### 6. Nicht-Stationarität und Instrumentenwechsel sind die bindende Grenze

Die Tagesrate schwankt bei ≥ 10 min zwischen **0,58 % und 3,36 %** (Faktor 5,8;
χ² = 610, p ≈ 1e-115). Über den Quellenwechsel hinweg steigt sie von 1,47 %
(transport.rest) auf 1,68 % (VBB GTFS-RT) — dieser Wechsel ist mit jeder realen
Veränderung im Netz **vollständig konfundiert** und lässt sich aus diesem Datensatz
nicht trennen.

### 7. Ablation: Identität trägt fast alles — aber nicht alles

Zielgröße ≥ 3 min, zeitlicher Split:

| Merkmalssatz | ROC-AUC | PR-AUC |
|---|---|---|
| alles | 0,801 | 0,306 |
| **ohne Identität** (keine Linie/Halt/Produkt) | **0,609** | **0,108** |
| nur Identität | 0,774 | 0,255 |
| Identität + Zeit | 0,783 | 0,266 |

Ohne Identität bricht das Modell auf Zufallsnähe ein. Die Identität allein erreicht
0,774 von 0,801 — **der weitaus größte Teil des Signals ist „welche Linie zu welcher
Stunde"**. Die übrigen Merkmale steuern aber messbar bei: PR-AUC 0,255 → 0,306
(+20 % relativ).

**Entscheidender Test — völlig unbekannte Linien:** 61 von 245 Linien wurden aus
dem Training ausgeschlossen und nur auf ihnen getestet (12.138 Zeilen, Positivrate
8,32 %). Ergebnis **ROC 0,689 / PR-AUC 0,211**, also das 2,5-Fache der Basisrate.
Ohne Identitätsmerkmale bleiben nur 0,574 / 0,105. Das Modell **verallgemeinert
also tatsächlich** auf nie gesehene Linien — schwächer als auf bekannten (0,801),
aber deutlich über Zufall. Es ist keine reine Nachschlagetabelle mit Zusatzschritten.

### 8. Wetter ist real, aber winzig — und **kein** Saison-Artefakt

Die Vermutung, Temperatur vertrete nur die Jahreszeit, wurde direkt geprüft:

| Merkmalssatz | ROC-AUC | PR-AUC |
|---|---|---|
| Basis (ohne Wetter, ohne `day_of_year`) | 0,793 | 0,296 |
| + Wetter | 0,799 | 0,304 |
| + `day_of_year` (Saison-Proxy) | 0,793 | 0,301 |
| + `day_of_year` + Wetter | 0,801 | 0,306 |

Wetter allein: +0,0059 ROC. **Wetter zusätzlich zur Saison: +0,0074 ROC** — der
Beitrag verschwindet also nicht, wenn die Jahreszeit kontrolliert wird, sondern ist
sogar minimal größer. **Also keine Konfundierung.** Zugleich ist der Effekt mit
+0,007 ROC / +0,005 PR **praktisch vernachlässigbar**. Beide Aussagen gehören
zusammen berichtet. Der belastbare Test bleibt der Winter.

---

## 2026-09-12 — „Fehlgeschlagene" Läufe waren kein Datenverlust (Kennzahl, nicht Vorfall)

**Symptom:** Zwei der letzten 40 Logger-Läufe waren als *failed* markiert
(2026-09-09 und 2026-09-11).

**Tatsächliche Ursache:** GitHubs Server lehnte einzelne Pushes ab mit

```
remote: fatal error in commit_refs
 ! [remote rejected] main -> main (failure)
```

Das ist **kein** Fast-Forward-Problem und kein Fehler auf unserer Seite, sondern
ein sporadischer Backend-Fehler bei GitHub. Alle fünf Wiederholungen scheiterten,
der Commit blieb lokal — **und wurde beim nächsten Zyklus mitgeschoben.**

**Belegt, dass nichts verloren ging:** Der Zyklus, dessen Push um 21:54:29
scheiterte, liegt als `20260911T215429Z.ndjson.gz` im Repo, ebenso die folgenden
(22:10, 22:25). Die Wiederholungslogik hat also funktioniert.

**Der eigentliche Fehler lag in der Bewertung:** Die Variable `failed` wurde beim
ersten misslungenen Push auf 1 gesetzt und **nie zurückgesetzt**, sodass der
gesamte, mehrstündige Lauf am Ende als fehlgeschlagen galt — obwohl die Daten
vollständig angekommen waren. Damit war „hat sich selbst erholt" nicht mehr von
„Daten sind verloren" zu unterscheiden, und genau diese Unterscheidung ist die
einzige, auf die es ankommt.

**Behoben:** Das Urteil fällt jetzt am Ende des Laufs aus dem Zustand, nicht aus
der Historie — `git rev-list --count origin/main..HEAD` prüft, ob noch etwas
ausschließlich auf dem Runner liegt. Vorübergehende Fehlversuche erzeugen eine
*warning* mit Anzahl, ein echter Verlust einen *error* mit Exit-Code 1.

**Muster, das sich hier wiederholt:** Schon zweimal zuvor war nicht die Messung
das Problem, sondern die **Kennzahl über die Messung** — die Abdeckungszahl, die
einen viertägigen Totalausfall hinter 91,8 % verbarg, und jetzt ein Exit-Code, der
Erholung als Fehler meldete. Eine Überwachung, die den Unterschied zwischen
„gestört" und „verloren" nicht macht, ist selbst eine Fehlerquelle.

**Beobachtungspunkt:** Das Repo enthält inzwischen 2.958 Commits und 9.447
Dateien (69 MB Daten, 46 MB `.git`) bei rund 96 Commits pro Tag. Das liegt weit
unter GitHubs Größengrenzen, aber `commit_refs`-Fehler treten erfahrungsgemäß eher
bei hoher Commit-Frequenz auf. Sollte sich das häufen, wäre das Bündeln mehrerer
Zyklen pro Commit (z. B. stündlich statt alle 15 Minuten) die naheliegende
Gegenmaßnahme — mit dem bewusst abzuwägenden Nachteil, dass dann wieder mehr Daten
hinter einem einzelnen Push stehen.

---

## 2026-09-12 — Zweite Quelle war in der Auswertung unsichtbar (und hätte beim Zusammenführen Duplikate erzeugt)

**Befund bei der Durchsicht:** `build_dataset.py` durchsuchte ausschließlich
`data/observations/`. Die seit dem 23.08. erhobene VBB-GTFS-RT-Quelle war der
Auswertung damit **völlig unbekannt**: **1.007.504 Zeilen ungenutzt**, und in
**288 Zyklus-Slots (16,2 %)** lagen ausschließlich dort Daten — darunter ein
Großteil des viertägigen Ausfalls vom 20.–25.08. Die gesamte Modellierung lief auf
etwa 70 % der tatsächlich vorhandenen Abdeckung.

**Voraussetzung dafür geschaffen:** GTFS-RT benennt eine Fahrt nur über
`route_id` (z. B. `10148_109`) — ohne Linienname und ohne Verkehrsmittel, also
ohne genau die beiden Merkmale, die das Modell am stärksten trägt (ohne Identität
fällt ROC-AUC von 0,801 auf 0,609). Der statische VBB-GTFS-Feed
(`https://www.vbb.de/vbbgtfs`, 77 MB) liefert beides. `fetch_gtfs_routes.py` lädt
ihn **einmalig** und reduziert ihn auf `analysis/vbb_routes.csv` (1.259 Routen,
29 kB, eingecheckt) — die Auswertung braucht danach keinen Netzzugriff und bleibt
für eine Jury reproduzierbar. Kontrolle: in einem Live-Zyklus lösten sich **37 von
37** `route_id`s auf. (`urllib` erhält von vbb.de ein 403; ein aussagekräftiger
User-Agent ist erforderlich.)

**Beinahe-Fehler beim Zusammenführen — der eigentliche Lerninhalt:** Ein einfaches
Aneinanderhängen beider Quellen ergab 511.729 Abfahrten. Die Prüfung zeigte
jedoch: **47,5 % der Schlüssel (Halt, geplante Zeit, Linie) kamen in beiden
Quellen vor**, 329.620 Zeilen waren betroffen. Beide Feeds beobachten dieselben
physischen Abfahrten, vergeben aber `trip_id`s in getrennten Namensräumen — die
Deduplikation auf `trip_id` konnte das prinzipiell nicht erkennen. Ungeprüft
übernommen hätte das denselben realen Vorgang gleichzeitig in Trainings- und
Testmenge gebracht und **jede Kennzahl aufgebläht**.

**Bewusst konservative Lösung:** `(stop_id, planned_when, line_name)` ist kein
perfekter Identifikator — schon innerhalb der Logger-Quelle teilen sich 5,8 % der
Abfahrten einen solchen Schlüssel (zwei Richtungen derselben Linie zur selben
Minute), mit `direction` nur noch 1,5 %, und GTFS-RT führt gar keine Richtung.
Deshalb gilt: Existiert der Schlüssel bereits in den Logger-Daten, wird die
GTFS-RT-Zeile **verworfen**. Der mögliche Fehler ist damit immer „ein echter
Datensatz zu wenig", nie „ein erfundenes Duplikat" — bei einem Datensatz, dessen
Zweck Integrität ist, die richtige Richtung.

**Ergebnis:** 163.492 Duplikate entfernt, **348.237 Abfahrten** bleiben — davon
**9.181 ausschließlich aus GTFS-RT**, 874 davon aus dem Ausfallfenster. Verbleibende
quellenübergreifende Duplikate: **0**. Der Zugewinn ist mit +2,7 % kleiner als die
16,2 % Slot-Abdeckung vermuten ließ, weil dieselbe Abfahrt meist im Nachbarslot
ohnehin von der anderen Quelle gesehen wurde. Die Spalte `source` bleibt im
Datensatz, damit jede Zeile rückverfolgbar ist.

**Offen:** Bei 21,1 % der GTFS-RT-Zeilen fehlt der Linienname — die Routentabelle
stammt vom 10.09., die Daten reichen bis 23.08. zurück, und VBB vergibt
`route_id`s zwischen Releases neu. Für die Endauswertung sollte die Tabelle aus
einem GTFS-Release vom Anfang des Messzeitraums ergänzt werden.

---

## 2026-09-12 — `healthcheck.py` prüfte seit einem Monat die falsche Datenquelle

**Was:** Das Skript las ausschließlich `data/transit.db` — den SQLite-Backend, der
seit der Umstellung auf GitHub Actions am 10.08. **nicht mehr benutzt wird**. Jeder
Aufruf seither meldete einen gesund aussehenden Bericht, der am 10.08. endete.

**Warum das schlimmer ist als kein Test:** Die Ausgabe wäre identisch gewesen, ob
die Erhebung einwandfrei läuft oder seit einem Monat tot ist. Ein Monitor, der
„funktioniert" nicht von „steht still" unterscheidet, **beruhigt**, statt zu warnen.

**Behoben:** Das Skript prüft jetzt beide produktiven Quellen anhand der
Poll-Statusdateien, meldet Alter und Zeilenzahl des letzten Zyklus je Quelle und
endet mit Exit-Code 1, wenn keine Quelle frische Daten liefert.

**Damit ist es das dritte Mal, dass die Überwachung und nicht die Messung der
Fehler war** — die Abdeckungszahl, die einen viertägigen Ausfall hinter 91,8 %
verbarg; der Exit-Code, der Erholung als Fehlschlag meldete; und nun ein
Healthcheck auf einer toten Datenbank. Für die Langfassung ist das ein eigener
Punkt unter Fehlerquellen: Bei einer über Monate laufenden Eigenerhebung muss
**jede Kennzahl selbst geprüft werden**, sonst misst man am Ende die Anzeige statt
der Wirklichkeit.

---

## 2026-09-21 — Drei Pivot-Kandidaten geprüft: einer tot, drei Befunde schlagen erstmals die Nachschlagetabelle

**Anlass:** Der Modellvorsprung gegenüber der trivialen (Linie × Stunde)-Tabelle war
über sechs Wochen auf praktisch null geschrumpft (bei ≥ 3 min zuletzt +0,007). Statt
darüber zu spekulieren, ob das Projekt die Richtung wechseln sollte, wurden drei
konkrete Alternativen **empirisch getestet**.

### A. Linien-Struktur als Erklärung — **widerlegt**

Hypothese: Wenn die Linienidentität fast alles erklärt, dann sollte erklärbar sein,
*warum* — über Streckenlänge, Haltestellenabstand, Takt, Umsteigedichte,
Betriebsform (eigener Tunnel / eigenes Gleis / Mischverkehr).

Drei unabhängige Tests, alle negativ:

| Test | Ergebnis |
|---|---|
| Struktur zusätzlich zur Betriebsform | Leave-one-out R² **0,278 → 0,029** (wird *schlechter*) |
| innerhalb der Betriebsform, Permutationstest | partielles R² 0,233, Null-Median 0,275, **p = 0,60** |
| nur Busse, bestes Einzelmerkmal | max |ρ| = 0,232, **p = 0,85** |

Die scheinbar starken Koeffizienten waren die Betriebsform in Verkleidung: 8 km
Haltestellenabstand bei 70 km/h *ist* „Regionalzug".

**Aber der Rest ist echt:** Die Betriebsform erklärt nur **42,6 %**. Das
verbleibende Streuungsmaß liegt beim **20,6-Fachen** des binomialen Rauschens —
unter Bussen allein reicht die Spanne von M85 (2,0 %) bis Linie 147 (30,2 %), also
Faktor 15 auf demselben Straßennetz. Das ist reproduzierbar und steht **nicht** im
Fahrplan. Die Erklärung müsste in Daten liegen, die derzeit nicht erhoben werden
(Fahrzeiten je Streckenabschnitt).

### B. Netzzustand anderer Linien — **erstmals ein klarer Gewinn**

Verspätungsquote *anderer* Linien an derselben Haltestelle, ausschließlich aus
Beobachtungen **vor** der planmäßigen Abfahrt der Zielfahrt:

| Modell (≥ 3 min) | ROC-AUC | PR-AUC |
|---|---|---|
| (Linie × Stunde)-Tabelle | 0,732 | 0,213 |
| GBM ohne Netzzustand | 0,729 | 0,223 |
| **GBM + Netzzustand** | **0,794** | **0,271** |

Bei ≥ 10 min: 0,804 → **0,875** ROC, PR 0,133 → **0,200**.

**Wichtig — das widerspricht einer eigenen früheren Messung.** Am 17.08. war
„verzögerter Netzzustand" mit **+0,015** als wirkungslos eingestuft worden. Damals
betrug die Verzögerung 30 Minuten, hier ist der Zustand frischer. Der Unterschied
*ist* der Befund: Der Wert von Netzzustandsdaten hängt entscheidend an ihrer
Aktualität. Die frühere Aussage war nicht falsch, aber zu allgemein formuliert.

### C. Nowcast (Experiment B, seit 10.08. geplant, nie durchgeführt) — **deutlichster Effekt**

| Modell (≥ 3 min, n = 115.924, Basisrate 6,97 %) | ROC-AUC | PR-AUC |
|---|---|---|
| (Linie × Stunde)-Tabelle | 0,732 | 0,226 |
| **(A) Vorhersage zum Fahrplanzeitpunkt** | 0,780 | 0,263 |
| **(B) Nowcast** (mit erster Echtzeitmeldung) | **0,865** | **0,575** |

Echtzeit **mehr als verdoppelt** die PR-AUC. Entscheidender ist aber der Verlauf
über den Vorhersagehorizont:

| Vorlauf | PR-AUC (A) | PR-AUC (B) |
|---|---|---|
| 0–10 min | 0,260 | **0,912** |
| 20–30 min | 0,353 | 0,600 |
| 30–40 min | 0,283 | 0,452 |
| > 60 min | 0,258 | 0,439 |

„Echtzeitdaten sind zehn Minuten vorher sehr viel wert und eine Stunde vorher
wenig" — mit Zahlen belegt. Das beantwortet die Forschungsfrage direkter als jede
AUC-Einzelzahl.

⚠️ **Zwei Varianten wurden als ungültig verworfen, nicht berichtet:** Mit
`delay_drift_s` erreicht das Modell ROC 0,995 — die Größe ist als
`final − first` definiert und enthält die Antwort. `n_obs` und `lead_time_s` sind
Erhebungsartefakte, die erst im Nachhinein feststehen. Beide sind gekennzeichnet
und aus jeder Ergebnisaussage ausgeschlossen.

### D. Ausfälle statt Verspätungen — **dort verdient das Modell seinen Platz**

| Modell (Ziel: `cancelled`, Basisrate 4,08 %) | ROC-AUC | PR-AUC |
|---|---|---|
| (Linie × Halt)-Tabelle | 0,643 | 0,056 |
| **GBM zum Fahrplanzeitpunkt** | **0,752** | **0,142** |

Hier schlägt das gelernte Modell die Tabelle deutlich (+0,11 ROC, 2,5-fache
PR-AUC) — anders als bei Verspätungen, wo es gleichauf liegt. **Ausfälle sind
systematischer als Verspätungen.**

### E. Geprüfter Einwand gegen die Fortpflanzungs-Auswertung — **entkräftet**

Auffällig war: Bei **63,3 %** aller an mehreren Halten beobachteten Fahrten ist die
Verspätung an jedem Halt **identisch**. Verdacht: Der Feed schreibt eine einmal
gebildete Schätzung fort, statt unabhängig zu messen — das hätte jede Aussage über
Fortpflanzung wertlos gemacht.

Nachgerechnet: **94,8 %** dieser identischen Fälle sind **durchgehend null**, also
schlicht pünktliche Fahrten — bei 74 % Nullanteil insgesamt genau das Erwartete.
Betrachtet man nur Fahrten, die irgendwo Verspätung haben:

| Fahrten mit … | Verspätung variiert zwischen den Halten | Median-Spanne |
|---|---|---|
| ≥ 1 min | **91,8 %** | 1 min |
| ≥ 3 min | **94,6 %** | 4 min |
| ≥ 10 min | **92,3 %** | 10 min |

Die Spanne wächst mit der Schwere — genau das Verhalten einer echten Messung. Der
Einwand ist ausgeräumt.

### Konsequenz für die Fragestellung

Die Forschungsfrage muss **nicht** gewechselt werden, sie bekommt endlich eine
Antwort: *Wetter und Kalender: fast nichts. Fahrplan: nichts über die Linie hinaus.
**Aktueller Netzzustand: viel — und sein Wert fällt messbar mit dem
Vorhersagehorizont.*** Dafür wird genau der selbst erhobene Datensatz gebraucht,
und keine Nachschlagetabelle erreicht es.

**Offen:** Der Geschwisterhaltestellen-Fehler (siehe folgender Eintrag) verfälscht
die GTFS-RT-Quelle; die Fortpflanzung *innerhalb* einer Fahrt ist noch nicht gegen
Fahrtzeit-Plausibilität geprüft.

---

## 2026-09-21 — Geschwisterhaltestellen: die Reservequelle erfasste ganze Verkehrsmittel nicht

**Befund:** Berlin führt einen Umsteigeknoten nicht unter *einer* Kennung. Der
GTFS-RT-Feed benennt die einzelne Station, nicht den Knoten. Die Filterung auf die
Hub-Kennung allein erfasste deshalb vom 23.08. bis 21.09.2026:

| Knoten | Tram | Bus |
|---|---|---|
| Alexanderplatz | **0** | **0** |
| Hauptbahnhof | 973 | 674 |

Regional- und Expressverkehr fehlten **überall**. Ursache: Die Straßenbahn am
Alexanderplatz liegt unter `900100005` („U Alexanderplatz (Berlin) **[Tram]**"),
die Busse unter `900100006/024/026/031`, und die Regionalbahnsteige des
Hauptbahnhofs unter einer **zweiten Hub-Kennung `900003200`**.

**Warum das gefährlich war:** Betroffen war ausschließlich die **Reservequelle** —
diejenige, deren einziger Zweck es ist, Ausfälle der Hauptquelle aufzufangen. Die
transport.rest-API löst eine Station serverseitig vollständig auf und war nie
betroffen. Beim nächsten mehrtägigen Ausfall wäre also „abgesichert" worden —
**ohne Straßenbahnen, ohne Busse am Alexanderplatz und ohne jeden Regionalverkehr**.
Ein unbemerkt unvollständiges Backup ist schlimmer als ein bekannt fehlendes.

**Regel, bewusst konservativ** (`analysis/derive_stop_siblings.py`): Eine Station
gehört zum Knoten, wenn sie **innerhalb von 400 m** liegt **und** ihr Name das
Kennwort des Knotens enthält. Nähe allein würde eigenständige Nachbarhaltestellen
einschließen (Littenstr., Memhardstr., Helsingforser Platz); die Namensprüfung
schließt sie aus. Der Radius wurde von 300 m auf 400 m erweitert, weil
„S+U Alexanderplatz Bhf/Grunerstr." bei 383 m liegt und namentlich eindeutig zum
Knoten gehört; an den übrigen Knoten kommt dadurch nichts hinzu.

Ergebnis: **4 → 13 Stationen**. Die Liste ist als Literal in
`transit_logger/stops.py` eingecheckt, nicht zur Laufzeit berechnet — so ist jede
Änderung im Diff sichtbar und der Logger braucht keinen 77-MB-Download.

**Messung nach der Korrektur** (ein Zyklus, 2026-09-21): **1.076 statt ~450 Zeilen**
(Faktor 2,4). Alexanderplatz: **132 Tram, 39 Bus** (vorher jeweils 0).
Hauptbahnhof: **13 Regional** (vorher 0).

**Bewusst hingenommener Bruch:** Der Erfassungsumfang der GTFS-RT-Quelle ändert sich
mitten in der Messreihe. Vor dem 21.09.2026 fehlen dort Tram und Bus am
Alexanderplatz sowie Regionalverkehr durchgehend; danach nicht. Das ist bei jeder
Auswertung zu berücksichtigen, die GTFS-RT-Daten über diesen Zeitpunkt hinweg
vergleicht — die Spalte `source` und die neue Spalte `stop_station_id` machen den
Umfang je Zeile nachvollziehbar. Der Bruch wurde in Kauf genommen, weil eine
dauerhaft unvollständige Reservequelle teurer ist als eine dokumentierte Naht.

**Weiterhin offen:** Expressverkehr (ICE/IC) erscheint auch nach der Korrektur
nicht — das ist vermutlich kein Fehler, sondern der Zuschnitt des VBB-Feeds, der
den Verbundverkehr abdeckt und nicht den DB-Fernverkehr. Nicht abschließend
geprüft.

---

## 2026-09-27 — Horizont-Validierung: Wert von Echtzeitinformation belastbar bestätigt, Netzzustand kleiner als behauptet

**Anlass:** Die beiden Befunde vom 21.09. (Nowcast verdoppelt die PR-AUC;
Netzzustand schlägt die Nachschlagetabelle) beruhten auf **einem einzigen**
zeitlichen Split aus abgebrochenen Agentenläufen — anders als alle übrigen
Ergebnisse, die Folds und Permutationstests durchlaufen hatten. Außerdem war der
Netzzustand fälschlich als „Fahrplanzeitpunkt-tauglich" eingeordnet worden,
obwohl er aus Beobachtungen kurz vor Abfahrt stammte.

**Versuchsaufbau** (`analysis/experiments/horizon_sweep.py`): Beim Horizont *h*
wird zum Zeitpunkt `geplante Abfahrt − h` vorhergesagt, und nur Information bis zu
diesem Zeitpunkt ist erlaubt. **Entscheidend:** Bewertet werden nur Abfahrten, deren
Label **nach** diesem Zeitpunkt beobachtet wurde (Label höchstens 10 min vor Abfahrt,
285.776 von 455.276 Abfahrten = 62,8 %). Sonst wäre die „letzte Schätzung zum
Vorhersagezeitpunkt" bei veralteten Labels schlicht das Label selbst, und kurze
Horizonte sähen grundlos brillant aus. Die Population ist bei allen Horizonten
dieselbe, die Kurve also vergleichbar. 4 Rolling-Origin-Folds à 4 Tage
(12.–27.09.), tagesgeclustertes Bootstrap (400×) über 16 Testtage für jeden Gewinn.

**Ergebnis ≥ 3 min** (94.088 Testabfahrten, 10.751 verspätet, Basisrate 11,4 %):

| Horizont | Fahrplan (A) | A + eigene Schätzung | A + Netzzustand | Gewinn eigene Schätzung [95 %-KI] | Gewinn Netzzustand [95 %-KI] |
|---|---|---|---|---|---|
| 10 min | 0,287 | **0,590** | 0,337 | +0,302 [+0,281; +0,329] | +0,051 [+0,015; +0,087] |
| 20 min | 0,287 | 0,474 | 0,337 | +0,186 [+0,163; +0,218] | +0,051 [+0,021; +0,080] |
| 30 min | 0,287 | 0,385 | 0,319 | +0,097 [+0,077; +0,127] | +0,032 [+0,019; +0,046] |
| 45 min | 0,287 | 0,321 | 0,302 | +0,033 [+0,020; +0,054] | +0,015 [+0,007; +0,026] |
| 60 min | 0,287 | 0,290 | 0,287 | +0,003 [−0,000; +0,007] | +0,000 [−0,008; +0,008] |

(PR-AUC; Nachschlagetabelle 0,287 — gleichauf mit dem Fahrplanmodell.)

**Befund 1 — bestätigt:** Die eigene Echtzeitschätzung einer Fahrt **verdoppelt**
die PR-AUC zehn Minuten vor Abfahrt (0,287 → 0,590) und verliert ihren Wert
gleichmäßig mit dem Horizont, bis er nach 60 Minuten **verschwunden** ist (KI
schließt 0 ein). Bis 45 min in allen 4 Folds besser als das Fahrplanmodell.

**Befund 2 — bestätigt, aber kleiner:** Der Netzzustand hilft messbar (+0,05 bei
10–20 min, KI ohne 0), jedoch deutlich weniger als die eigene Schätzung. Bei
**≥ 10 min** beträgt der Gewinn nur **+0,017** — der Einzelsplit vom 21.09. hatte
dort +0,067 gezeigt. **Diese frühere Angabe war zu optimistisch** und ist hiermit
korrigiert.

**Befund 3 — wichtig für die Deutung:** Der Netzzustand ist bei *allen* Horizonten
zu ~97 % verfügbar — und trotzdem fällt sein Wert von +0,05 auf 0. Das ist sauberer
Beleg für **echten Informationsverfall**. Bei der eigenen Schätzung ist der Verfall
dagegen teilweise ein **Verfügbarkeitseffekt**: 60 min vor Abfahrt liegt sie nur
noch für **8,4 %** der Fahrten vor (10 min: 83,2 %, 30 min: 61,5 %), weil der Feed
Fahrten so weit im Voraus kaum führt. Beide Ursachen gehören getrennt benannt.

**Befund 4 — „beides zusammen":** Netzzustand *zusätzlich* zur eigenen Schätzung
bringt bei ≥ 3 min konstant nur **+0,016** (KI ohne 0). Wer die eigene Schätzung
hat, gewinnt durch den Netzzustand kaum noch etwas. In der Hauptabbildung deshalb
nicht als eigene Linie gezeichnet (wäre von „eigene Schätzung" nicht zu
unterscheiden), sondern im Text genannt.

**Befund 5 — Fahrplanmodell vs. Tabelle, erneut:** ≥ 3 min gleichauf (je 0,287);
≥ 10 min schlägt die Nachschlagetabelle das Modell sogar (0,168 vs. 0,150 PR-AUC).
Der zentrale Negativbefund hält auf der unabhängigen Stichprobe.

**Einschränkungen:** Gilt für die 62,8 % der Abfahrten mit frischem Label; die
Fold-Streuung ist bei ≥ 10 min groß (siehe Fehlerbalken). Testzeitraum nur 16 Tage
im September.

Abbildung: `analysis/experiments/horizon_sweep.png/.pdf` (Hauptabbildung der
Langfassung, Abb. 4). Nach dem ersten Rendern überarbeitet: Beschriftungen
kollidierten, und eine Beschriftungsbox verdeckte einen Teil einer Datenlinie.

---

## 2026-09-27 — Liniennamen aus mehreren GTFS-Releases, Verkehrsmittel aus der route_id

**Befund:** Bei 21,1 % der GTFS-RT-Abfahrten fehlte der Linienname, weil die
Routentabelle aus einem einzigen GTFS-Release stammte, VBB aber `route_id`s zwischen
Releases neu vergibt und die Erhebung mehrere Releases umspannt.

**Lösung:** `fetch_gtfs_routes.py` **ergänzt** die Tabelle je Release, statt sie zu
überschreiben (ältere Einträge gewinnen bei Konflikten, damit sich keine Bezeichnung
stillschweigend ändert). Zwei weitere Releases (17.09., 27.09.) brachten nur
12 neue `route_id`s, darunter aber verkehrsstarke: fehlende Liniennamen **21,1 % →
0,2 %**.

**Verkehrsmittel unabhängig von der Tabelle:** In jeder VBB-`route_id` ist der Teil
nach dem letzten „_" der GTFS-`route_type` (1.259 von 1.259 Routen geprüft). Das
Verkehrsmittel wird daraus abgeleitet, wenn die Route unbekannt ist: fehlend **0,0 %**.

---

## 2026-09-27 — Gliederung der Langfassung und KI-Offenlegung

**Was:** `docs/langfassung/gliederung.md` nach dem offiziellen *Leitfaden zum
Verfassen der schriftlichen Arbeit* (Stand Juli 2025): 15 Seiten inkl. aller
Abbildungen, vorgeschriebene Kapitelreihenfolge, Seitenbudget je Kapitel,
Abbildungsplan, Zeitplan ab Oktober, Anmeldetext.

**Warum jetzt:** Laut Leitfaden machen Auswertung und Schreiben mindestens die
Hälfte des Aufwands aus; ein Entscheidungslog von über 1.100 Zeilen auf 15 Seiten zu
verdichten ist genau der Schritt, an dem es bisher gescheitert ist.

**KI-Offenlegung:** Das *Leitbild zum Umgang mit KI* der Stiftung (Nov. 2024) erlaubt
und begrüßt KI-Nutzung, verlangt aber **klare Kennzeichnung als
Unterstützungsleistung** (Programm benannt, Verwendung beschrieben) und gewichtet das
**Jurygespräch** zur Feststellung des Eigenanteils stärker als die schriftliche
Arbeit. Die Gliederung enthält dafür einen Abschnitt; den eigenen Anteil kann nur der
Verfasser selbst beschreiben.

---

## 2026-10-05 — Größte Lücke bisher: 28.09., 09:27–16:04 UTC (6,6 h, beide Quellen)

**Befund:** Lauf `36392985809` lief nur von 08:51 bis 10:12 UTC (81 statt ~345 Minuten)
und endete als *failure*. Danach startete bis 16:04 kein Nachfolger. In diesem Fenster
fehlen Daten aus **beiden** Quellen — die bisher längste Lücke (vorher 5,9 h am 28.08.).

**Ursache nicht feststellbar:** Für den Lauf ist kein Protokoll abrufbar. Das spricht
für einen abgebrochenen Runner (GitHub-Infrastruktur) statt eines Fehlers im Skript;
belegen lässt es sich nicht. Dass anschließend sechs Stunden lang kein geplanter Lauf
startete, ist das bekannte Verwerfen von Zeitplan-Auslösern durch GitHub.

**Bewertung:** Der korrigierte Exit-Status (12.09.) hat hier richtig angeschlagen —
dies war ein echter Verlust, kein erholter Push. Die eigene Lückenprüfung meldete
zunächst fälschlich „keine Lücke", weil sie nur Abstände *zwischen* Zyklen innerhalb
eines Fensters prüfte und die Fensterränder ignorierte; erst die Prüfung über den
ganzen Tag zeigte die 398-Minuten-Lücke. Für Lückenprüfungen gilt deshalb: immer über
ein Fenster, das deutlich über den fraglichen Zeitraum hinausreicht.

**Gesamtbild unverändert gut:** kombinierte nutzbare Abdeckung 99,1 % (transport.rest
77,2 %, GTFS-RT 96,0 %, 33 Slots ohne jede Quelle). Gegenmaßnahme nicht ergriffen:
Ein einzelner Infrastrukturausfall in 56 Tagen rechtfertigt keinen zusätzlichen
Überwachungs-Workflow; als bekannte Lücke in der Fehlerquellen-Tabelle zu führen.

---

## 2026-10-05 — Datenqualität geprüft: das Label war systematisch zu niedrig, jetzt behoben

**Prüfung** (`analysis/data_quality.py`, `analysis/source_agreement.py`), 638.185
Abfahrten, 55 Tage:

- **Integrität gut:** 0 doppelte Schlüssel, 0 quellenübergreifende Duplikate,
  `drift == final − first` zu 100 %; Linienname/Verkehrsmittel 0,0 % fehlend, Wetter
  1–2 %. Nur drei dünne Tage (Starttag, 20.08., 23.08. — Ausfall).
- **Stark veraltete Labels unterschätzen Verspätung:** ≥ 3 min verspätet bei 25,2 %
  der Abfahrten, die zuletzt bei/nach Abfahrt gesehen wurden, aber nur bei 1,9 %, wenn
  die letzte Sichtung > 30 min vor Abfahrt lag. Was danach an Verspätung entsteht,
  wird nie erfasst. (Ein Teil des Unterschieds ist Selektion: verspätete Fahrzeuge
  bleiben länger auf der Anzeige.)
- **GTFS-RT erfasst auch bereits passierte Halte.** Der Filter begrenzt nur die
  Vorschau nach vorn; der VBB-Feed behält passierte Halte einer Fahrt rund eine Stunde.
  94 % der nur in GTFS-RT vorhandenen Abfahrten wurden zuletzt **nach** der Abfahrt
  gesehen — ihr Label liegt nahe an der tatsächlichen Verspätung. Unbeabsichtigt, aber
  wertvoll.

**Direkter Quellenvergleich** auf 278.700 Abfahrten, die beide Quellen sahen:
63,4 % identisch, 85,7 % innerhalb 1 Minute, nur 4,3 % > 3 Minuten Unterschied —
**aber ≥ 3 min verspätet: Logger 6,9 %, GTFS-RT 10,3 % für dieselben Fahrten.** Das
GTFS-RT-Label war in 99,8 % der Paare das jüngere; große Abweichungen gingen mit einem
Altersunterschied von im Median 51 Minuten einher. Ursache ist also der Zeitpunkt,
nicht ein Messfehler. Die bisherige Zusammenführung bevorzugte den Logger und damit
**das ältere, schlechtere Label** — rund ein Drittel der Verspätungen fehlte.

**Behoben — „jüngstes Label gewinnt":** Haben beide Quellen eine Abfahrt, bleibt die
Logger-Zeile (Richtung, Gleis), ihr Label wird aber durch das GTFS-RT-Label ersetzt,
wenn dieses später beobachtet wurde. Mehrdeutige Schlüssel (5,8 % innerhalb des
Loggers) bleiben unangetastet. Neue Spalte `label_source`. Ergebnis:

| | vorher (Logger bevorzugt) | nachher (jüngstes Label) |
|---|---|---|
| Abfahrten mit Label | 547.183 | **582.152** |
| ≥ 3 min verspätet | 7,76 % | **9,36 %** |
| Label > 30 min alt | 10,8 % | **4,0 %** |
| zuletzt nach Abfahrt gesehen | 17,4 % | 63,8 % |

316.361 Labels wurden ersetzt. Keine Rohdaten verändert.

**Neue Fehlerquelle für die Langfassung:** Die Labeldefinition hängt von der Quelle ab
(Logger: letzte Schätzung *vor* Abfahrt; GTFS-RT: oft Wert *nach* Abfahrt), und der
GTFS-RT-Anteil stieg von 0 % auf 35 %. Wöchentliche Pünktlichkeitswerte spiegeln
deshalb teils die Quellenmischung — kein Zeitreihenvergleich ohne diesen Hinweis.

---

## 2026-10-05 — Modellgüte über 4 Wochen-Folds: Tabelle = Modell; Ausfall-Befund zurückgezogen

`analysis/model_quality.py`, 4 Folds à 7 Tage (08.09.–05.10.), jüngste Labels:

| Ziel | Population | Tabelle PR-AUC | GBM PR-AUC | GBM gewinnt |
|---|---|---|---|---|
| ≥ 3 min | alle Labels (Basis 9,9 %) | 0,253 | 0,256 | 3/4 |
| ≥ 3 min | frische Labels (10,7 %) | 0,270 | 0,275 | 3/4 |
| ≥ 10 min | frische Labels (2,2 %) | 0,142 | 0,135 | 2/4 |
| Ausfall | alle Abfahrten (2,9 %) | ROC 0,572 | ROC 0,572 | 2/4 |

**Bestätigt (zum dritten Mal, jetzt mit besseren Labels):** Zum Fahrplanzeitpunkt ist
das gelernte Modell **nicht besser** als die Nachschlagetabelle.

**Zurückgezogen:** Am 21.09. wurde berichtet, Ausfälle seien „systematischer als
Verspätungen" (Modell ROC 0,752 vs. Tabelle 0,643). Das stammte aus einem einzelnen
Split eines abgebrochenen Agentenlaufs und **hält nicht**: über vier Folds 0,572 zu
0,572, Streuung ±0,10, nahe Zufall. Ausfälle sind aus Fahrplanmerkmalen nicht
vorhersagbar. Dies ist der zweite Einzelsplit-Befund aus diesen Läufen, der sich bei
sauberer Prüfung als zu optimistisch erwies (vgl. Netzzustand, 27.09.) — **Regel ab
jetzt: kein Ergebnis in die Langfassung ohne Fold-Validierung.**

**Kalibrierung** (ungewichtetes Modell, gepoolt): in den oberen Dezilen gut
(vorhergesagt 16,6 % → beobachtet 16,5 %; 33,1 % → 30,9 %), in den unteren leicht zu
niedrig (2,3 % → 4,2 %). Das klassengewichtete Modell taugt für Ranglisten, nicht für
Wahrscheinlichkeiten (Brier 0,182 statt 0,089) — für jede Wahrscheinlichkeitsaussage
das ungewichtete verwenden.

**Praktischer Nutzen trotz Gleichstand:** Die riskantesten 5 % der Abfahrten sind zu
39,5 % ≥ 3 min verspätet (3,7-fache Basisrate) bzw. zu 14,2 % ≥ 10 min (6,4-fach) und
enthalten 31,9 % aller Verspätungen ≥ 10 min. Diese Trennschärfe liefert aber ebenso
schon die Nachschlagetabelle.

---

## 2026-10-05 — Horizont-Validierung neu mit jüngsten Labels: Netzzustand-Effekt verschwindet

Neu gerechnet nach der Label-Korrektur, mit **6 statt 4 Folds** (16 → 24 Testtage,
12.09.–05.10.) und deutlich größerer Population (493.654 statt 285.776 Abfahrten mit
frischem Label; Test 245.134, davon 26.225 ≥ 3 min verspätet).

| Horizont | Fahrplan (A) | A + eigene Schätzung | A + Netzzustand |
|---|---|---|---|
| 10 min | 0,256 | **0,459** | 0,257 |
| 30 min | 0,256 | 0,323 | 0,261 |
| 60 min | 0,256 | 0,262 | 0,258 |

(≥ 3 min, PR-AUC; Nachschlagetabelle 0,254.)

**Eigene Echtzeitschätzung — hält:** +0,203 [+0,191; +0,216] bei 10 min, +0,067 bei
30 min, +0,005 bei 60 min; in **6/6 Folds bei jedem Horizont** besser als (A). Bei
≥ 10 min: 0,114 → 0,398 (+0,282). Der Effekt ist kleiner als am 27.09. (+0,302), aber
robust.

**Netzzustand — hält nicht:** +0,001 [−0,011; +0,016] bei 10 min (≥ 3 min), +0,001
bei ≥ 10 min — **das Konfidenzintervall schließt 0 bei jedem Horizont ein.** Verlauf
dieses Befunds:

| Datum | Prüfung | Gewinn PR-AUC |
|---|---|---|
| 21.09. | Einzelsplit (Agent) | ≈ +0,05 bis +0,07 |
| 27.09. | 4 Folds, alte Labels | +0,051 [+0,015; +0,087] |
| 05.10. | 6 Folds, jüngste Labels | **+0,001 [−0,011; +0,016]** |

Der Effekt hing also an der alten Labeldefinition bzw. Population. Plausibelste
Erklärung: Mit den veralteten Logger-Labels war ein Teil der Verspätungen
„unsichtbar", und der Netzzustand half, diese Lücke zu überbrücken; mit dem jüngsten
Label gibt es dort nichts mehr zu überbrücken. Nicht bewiesen.

**Folgen:**
1. Die am 27.09. vorgebrachte Deutung, der Netzzustand belege „echten
   Informationsverfall", entfällt. Der Verfall der eigenen Schätzung über den Horizont
   ist **teilweise ein Verfügbarkeitseffekt** (Schätzung vorhanden: 10 min 83 %,
   30 min 59 %, 60 min nur 7,6 %) — diese Trennung ist noch zu prüfen.
2. Die Kernaussage der Langfassung wurde korrigiert (Gliederung, Abschnitt 1 und
   Anmeldetext): Netzzustand wird als **Negativbefund** berichtet, samt dieser Tabelle.
3. Bestätigt die Regel von heute: ein Befund ist erst belastbar nach Fold-Validierung
   **mit dem endgültigen Label**.

---

## 2026-11-28 — Zweiter Datenstrom im Minutentakt an zwei Haltestellen

**Was:** Zusätzlich zum 15-Minuten-Logger läuft ab dem 28.11.2026 ein zweiter
Logger (`transit_logger/fine.py`, Workflow `fine-logger.yml`). Er fragt
Zoologischer Garten (900023201) und Alexanderplatz (900100003) alle 60 Sekunden
ab, mit 30 Minuten Vorschau, und schreibt pro 15-Minuten-Fenster eine Datei nach
`data/fine/<UTC-Tag>/`. Geplant bis Anfang Januar 2027.

**Warum:** Mit 15-Minuten-Abstand lässt sich nur für 0,37 % der Prognosen mit
weniger als fünf Minuten Vorlauf ein späterer Vergleichswert finden. Genau diese
letzten Minuten sind für Fahrgäste entscheidend. Stehenbleibende Countdowns,
Sprünge und verschwindende Abfahrten passieren zwischen zwei Abfragen und sind
im alten Datensatz nicht sichtbar. Außerdem brauche ich für die eigenen
Zeitmessungen an der Haltestelle Daten im selben Takt.

**Auswahl der Haltestellen:** Zoo hat den höchsten Busanteil, und bei Bussen
ändern sich die Prognosen am häufigsten. Alexanderplatz hat Tram und Bus und
liegt nah an der Schule, sodass ich dort selbst Abfahrten stoppen kann.

**Neue Spalten gegenüber dem 15-Minuten-Archiv:** `station_id` und
`station_name` (welcher Teil des Knotens, z. B. Gontardstr.), `prognosis_type`
(Echtzeitprognose oder nur Fahrplan). Pro Abfrage steht in der `.poll.json`
zusätzlich `realtime_updated_at` (wann die Quelle ihre Echtzeitdaten zuletzt
aktualisiert hat) und `fetch_ms`.

**Verworfen:**
- Den Hauptlogger auf eine Minute umstellen: Die Zeitreihe seit August hätte dann
  ab dem 28.11. einen anderen Takt, und das Repository würde um ein Vielfaches
  schneller wachsen.
- Eine Datei pro Abfrage: rund 1.440 Commits pro Tag.
- Zeilen in Abfrage-Reihenfolge speichern: Sortiert nach Fahrt sind die Dateien
  nur etwa ein Drittel so groß (gemessen: 55 kB gegenüber 18 kB pro Fenster).

**Bekannte Grenzen:** Ein abgebrochenes Fenster geht ganz verloren (höchstens
15 Minuten). Die Daten zeigen weiterhin nur, was der Betreiber meldet, nicht wann
ein Fahrzeug tatsächlich abgefahren ist. Dafür sind die eigenen Messungen nötig.

**Unterstützung:** Der Fein-Logger wurde am 28.11.2026 mit einem KI-Assistenten
(Claude) geschrieben und eingerichtet. Die Entscheidung dafür, die Haltestellen
und der Zeitraum gehen auf die Auswertung des bisherigen Datensatzes zurück.

**Beleg:** Testlauf am 28.11.2026, 18:37–18:39 UTC: 631 Zeilen aus 6 Abfragen,
kein Fehler, Antwortzeit rund 0,4 s.
