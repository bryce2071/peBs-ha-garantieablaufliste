# Hinweise für Claude

## Versionsnummern und Releases

- Jede Änderung an `custom_components/` bekommt eine neue Versionsnummer `x.y.z`: Fehlerbehebung → z, neue Funktion → y, große Umstellung → x.
- Die Nummer steht an diesen Stellen und muss überall gleich sein (der Test `tests/test_paket.py` prüft das):
  - `custom_components/pebs_garantieablaufliste/manifest.json` („version“)
  - `custom_components/pebs_garantieablaufliste/const.py` (`VERSION`)
  - `custom_components/pebs_garantieablaufliste/frontend/pebs-garantieablaufliste-karte.js` (`VERSION` – muss die erste
    Zuweisung `…VERSION = "x.y.z"` der Datei bleiben; die Stand-Nummer von pdf.js heißt deshalb `PDFJS_STAND`)
- Nach dem Push auf `main` legt die Action „Release“ (`.github/workflows/release.yml`) Tag und GitHub-Release mit dieser Nummer an (ohne „v“). Die Commit-Texte seit dem letzten Release werden zu den Release-Notes – deshalb als Betreff „x.y.z: Was ist neu“ und darunter kurz auf Deutsch, was sich ändert.
- Ohne neue Nummer gibt es kein Release, und der Marketplace in Home Assistant bietet kein Update an. Tags und Releases nicht von Hand anlegen oder verschieben.
- In Home Assistant installieren: warten, bis GitHub das Release zeigt (`git ls-remote --tags origin`), dann im Marketplace `update_information` und `download` für dieses Repo, danach Home Assistant neu starten.
- Neue Funktionen in der Karte immer auch in den zugeklappten Erklärungen beschreiben („Wichtig zu wissen“, „Was bedeuten die Einstellungen?“).

## Datenschutz

- Das Repo ist öffentlich: keine echten Geräte, Händler, Beträge, Bestell- oder Seriennummern, Dokumenttitel oder Namen in Code, Tests, Kommentaren oder Commits. Beispiele in `tests/conftest.py` und den Tests sind frei erfunden (Musterhandel, Musterstadt).
- Echte Daten nur in Home Assistant prüfen – für Zahlen reicht `pebs_garantieablaufliste.diagnose` (nur Anzahlen).
- In Paperless wird nur gelesen (`quellen.Paperless`: Liste, Suche, Angaben, Datei). Belege suchen und zuordnen nur Administratoren (`kern.async_dienst`); die Beleg-Ansicht (`__init__.BelegAnsicht`) zeigt Nicht-Administratoren nur Belege der Liste und nichts, wenn „Nur Administratoren“ an ist (`kern.beleg_erlaubt`).

## Aufbau

- Reine Logik ohne Home Assistant (`python -m pytest tests`): `logik.py`
  - Fristen: `monate_plus` (§ 188 BGB, Monatsende), `monate_zwischen` (ein Tag Spielraum), `dauer_text`, `rest_text`.
  - Speicher: `speicher_sauber` (`eintraege`, `verworfen`, `gesehen`, `erwartet`, `einstellungen`), `eintrag_sauber`,
    `beleg_sauber`; Einträge mit Kennung `g` + 8 Hex.
  - Ändern: `eintrag_setzen` (nur übergebene Felder, leerer Text leert; `dauer_monate` oder `dauer` + `einheit`; `ende`
    = `ende_hand`), `eintrag_aktion` (archivieren, zurueckholen, loeschen – ein gelöschter Vorschlag kommt nicht wieder),
    `beleg_setzen` (dazu, weg → `beleg_nicht`, haupt, erwarten, nicht_erwarten), `einstellungen_setzen`.
  - Stand: `berechnen` (beginn, ende, ende_von hand|dauer, status aktiv|bald|abgelaufen|offen|archiviert, rest, fortschritt,
    Links für Amazon), `auswerten` (sortierte Liste, Zähler, Vorschläge, Entscheidungen, Warengruppen, Kategorien).
  - Vorschläge: `vorschlaege_bilden` (Bestellliste-Zeile `b<i>`, Kassenzettel-Position `k<pid>:<nr>:<Cent>`;
    `_schon_da` gegen vorhandene Einträge – ab 1.0.1 ist eine andere Zeile derselben Quelle ein eigener Kauf, nur eine
    wörtlich gleiche Zeile gilt als derselbe), `vorschlag_eintragen`, `vorschlag_verwerfen`.
  - Assistent: `entscheidungen` (Gruppen `vorschlaege` und `bald`), `entscheiden` (eintragen, aendern, keine, wieder;
    ok, fall, archivieren, wieder) – ein Vorschlag, dessen Kennung schon ein Eintrag trägt, wird nicht zweimal eingetragen.
  - Belege: `betrag_schreibweisen`, `treffer_bewerten` (Punkte und „warum“; schon anders zugeordnete nach hinten),
    `erwartet_zuordnen` (nach dem Hochladen), `auto_beleg_waehlen` (über die Bestellnummer, nur eindeutig;
    `verknuepft(sp, bestellnummer)` lässt den Beleg derselben Bestellung für alle ihre Artikel zu).
- Home-Assistant-Teil: `quellen.py` (Paperless-ngx über den Zugang der Paperless-ngx-Integration, peBs Bestellliste,
  Kassenzettel aus dem Assistenten, Kategorien aus peBs Einkäufe, Personen), `kern.py` (Speicher, Takt, Signale,
  Dienste, Belegsuche, Fundstelle der Karte), `__init__.py` (Dienste mit Rechteprüfung, Websocket `…/ort` und
  `…/abonnieren`, Beleg-Ansicht, Karte), `sensor.py`, `config_flow.py`, Karte in `frontend/` (mit pdf.js in
  `frontend/pdfjs`, dieselben Dateien wie im peBs Assistenten).
- Rechnen läuft im Hintergrund-Thread auf Kopien (`Kern._rechnen`).
- Takt: stündlich alles; das Signal `pebs_assistent_neu` liest nach 90 s die Kassenzettel und erwartete Belege; solange
  ein Beleg erwartet wird, alle 5 Minuten Paperless ansehen; nach jedem Speichern eines Eintrags kurz darauf die Suche
  über die Bestellnummer.

## Zusammenspiel mit anderen peBs-Integrationen (dort mitziehen, wenn sich etwas ändert)

- **peBs Assistent:** „Zu entscheiden“ über `assistent_offen` (Gruppen `vorschlaege`, `bald`; Einträge mit `felder`
  inkl. `auswahl`, `aktionen` mit `haupt`/`formular`, `paperless_id` für das Dokument im Eintrag, `verworfen` mit
  „wieder“) und `assistent_entscheiden` – Aufbau siehe README des Assistenten. Hochladen über
  `window.pebsAssistent.oeffnen(hass, { ansicht: "hochladen", titel, zurueck: <Pfad>?pebs_garantie=<id>, zurueckText,
  herkunft })` – vorher `beleg` mit `aktion: erwarten`. Sprung zu den Entscheidungen mit `{ ansicht: "entscheiden",
  ziel: DOMAIN, gruppe }`. Kassenzettel mit `pebs_assistent.einkauf_belege` (Felder `id`, `paperless_id`, `datum`,
  `person`, `einkauf.haendler`, `einkauf.filiale`, `einkauf.datum`, `einkauf.positionen[]` mit `name`, `text`, `preis`,
  `menge`, `einheit`, `typ`, `kategorie`, `fuer`). Signal `pebs_assistent_neu`.
- **peBs Bestellliste:** `bestellliste.bestellungen` (Felder `i`, `s`, `o`, `d`, `a`, `q`, `p`, `g`, `w`, `x`
  storniert, `r` zurückgesendet, `e`/`eb` erstattet – Datum oder true).
- **peBs Einkäufe:** `pebs_einkaeufe.kategorien` (`kategorien[]` mit `id`, `name`) – sonst die Namen aus `const.KATEGORIE_NAMEN`.
- **Paperless-ngx-Integration:** Zugang aus `entry.data` (`url`, `api_key`, `verify_ssl`) wie in peBs Gehaltsabrechnungen;
  Filter `content__icontains`, `title_content`, `title__icontains`, `correspondent__name__icontains`, `ordering=-added`.
- Karte: die Bausteine „Position halten“, „Rückmeldung beim Speichern“, „Animierter Aktualisieren-Knopf“, „✕ zum Leeren“,
  „Markieren und kopieren“ und „Weitergeben“ sind dieselben wie in allen peBs-Karten (übernommen aus peBs
  Gehaltsabrechnungen 1.9.0, dort aus peBs Kostenaufstellung) – Änderungen dort hierher mitziehen.

## Position halten (gemeinsamer Baustein)

- `PebsPosition` ist in allen peBs-Karten gleich. Eingebunden mit `PebsPosition.anbinden(this.shadowRoot)` direkt nach
  `attachShadow`. Von selbst rollt die Karte nur über `PebsPosition.zeigen(el)` – kein `scrollIntoView`, nie von selbst
  ganz nach oben; `{ oben: true }` nur für Sprünge aus einer anderen Karte (Link mit Parameter).
- `PebsPosition` ab 1.2.1: fängt `wurzel.innerHTML = …` ab und hält die Höhe der Karte, bis die neue `ha-card` ihren
  Inhalt zeigt (Lit zeichnet erst im nächsten Microtask – vorher rollte die Seite beim Tippen ganz nach oben); beim
  Tippen gelten zuerst Elemente mit `data-…`/`id`, dann erst Klassen. Gleich in allen peBs-Karten (seit 24.12.2026).

## ✕ zum Leeren (gemeinsamer Baustein)

- Regel für alle peBs-Karten (Wunsch des Nutzers vom 8.12.2026): in jedem Eingabe- und Suchfeld ein ✕ zum Löschen des
  Eingetippten. `PebsLeeren` in
  `custom_components/pebs_garantieablaufliste/frontend/pebs-garantieablaufliste-karte.js` steht vor „Markieren und
  kopieren“ und ist in allen peBs-Karten mit Eingabefeldern gleich – Änderungen in allen Karten mitziehen; für neue
  Karten unverändert aus einer bestehenden nehmen. Eingebunden mit `PebsLeeren.anbinden(this.shadowRoot)` in
  `GarantieKarte`. Neue Felder brauchen nichts: Der Baustein kennzeichnet sie selbst (MutationObserver, Attribut
  `data-pebs-x`).
- Verhalten: Steht etwas im Feld, zeigt es rechts ein ✕ – in Suchfeldern immer (`type="search"` oder „such“, „search“,
  „filter“ in Name, Klasse, Platzhalter bzw. `data-*` → `data-pebs-x="suche"`), in anderen Feldern nur mit Fokus, am
  Rechner auch beim Darüberfahren. Schmale Felder (unter 110 px, `data-pebs-x-eng`) bekommen ein kleineres ✕,
  mehrzeilige eins oben rechts (links vom Rollbalken). Tipp aufs ✕: Feld leer, `input` sofort, `change` beim Verlassen
  des Felds wie beim Tippen – oder sofort, wenn es nicht ausgewählt war; ein nicht ausgewähltes Suchfeld bekommt dabei
  keinen Fokus (am Handy geht keine Tastatur auf). Strg+Z gleich danach holt den Text zurück.
- Technik: Das ✕ ist ein Hintergrundbild im Feld (kein zusätzliches Element, das Layout bleibt); der Tipp in seinen
  Bereich wird in der Capture-Phase der Wurzel abgefangen (`pointerdown`, `mousedown`, `click`). Felder ohne
  Platzhalter bekommen `placeholder=" "`, damit `:placeholder-shown` „leer“ erkennt. Seit 28.12.2026 (Version 2.3.2)
  prüft auch `mousedown` den Tipp, wenn kein `pointerdown` ankam – am Handy schluckt der Griff zum Vergrößern
  niedriger Textfelder (unten rechts, für Finger rund 30 px groß) sonst die Berührung, nur `mousedown` und `click`
  kommen an.
- Ohne ✕ bleiben Datum und Uhrzeit, Haken, Schieber und Dateiauswahl, schreibgeschützte Felder und Felder mit
  `data-pebs-x="aus"` – für Felder mit eigenem Knopf zum Leeren (hier keins).
- Erklärt zugeklappt unter „Wichtig zu wissen“ (Punkt „✕ zum Leeren“, seit 2.3.3).

## peBs-Verbund (ab 1.2.0)

- Zentrale im peBs Assistenten (ab 1.69.0, Beschreibung dort in `docs/verbund.md`). Dienst `verbund_suchen` (nur
  Antwort, `logik.verbund_suchen`): Bezüge `bestellnr:`, `paperless:`, `dokument:` → Garantien (titel, text mit Ende und
  Stand, Link `pebs_garantie`). `logik.verbund_bezuege` (Bestellnummer, Paperless-Belege, Kassenzettel im Assistenten
  über `quelle.dok`, schwach der Händler) – in der Karte gleich als `_verbundBezuege`. Karte: gemeinsamer Baustein
  `PebsVerbund` (gleich in allen peBs-Karten, nach „Weitergeben“) in den aufgeklappten Details eines Geräts. Keine
  eigenen Einträge im Verbund (kein `verbund_eintraege`) – „läuft bald ab“ hat keine gleiche Sache woanders.

## Aus peBs Geräteverwaltung (ab 2.0.0)

- Führend ist peBs Geräteverwaltung (Wunsch des Nutzers): `sp["eintraege"]` ist nur ein Abbild von
  `pebs_geraeteverwaltung.garantie_daten`. `kern._geraete_holen` vor jeder Änderung und jedem Lauf, `_geraete_melden`
  schreibt Geändertes (`logik.geaenderte` gegen `_abbild`) mit `garantie_speichern` ans Gerät. Beim ersten Mal gehen
  einmalig alle Einträge hinüber (`erstmals`), Merker `sp["aus_geraeten"]`. Kennungen: g1234abcd ↔ v1234abcd.
- Läuft die Geräteverwaltung nicht, zeigt die Liste den letzten Stand und nimmt keine Änderungen an. Neue Felder: dort in
  `logik._ZU_GERAET` und hier in `eintrag_sauber` ergänzen. In der Karte kein Formular mehr (`_zumGeraet`).

## Weitere zeigen: Ansicht bleibt stehen (ab 2.0.2)

- Jeder Knopf, der Zeilen nachlädt („Weitere zeigen“, „Alle … zeigen“), bekommt das Attribut `data-pebs-weiter` (bei
  Umschaltern nur zugeklappt). `PebsPosition` hält dann fest, was über dem Knopf steht; die neuen Zeilen wachsen nach unten.

## Dubletten (Regel für alle peBs-Integrationen, festgelegt am 27.12.2026)

- Wunsch des Nutzers: Vor jedem automatischen Anlegen oder Übernehmen prüfen, ob es das schon gibt.
  - Sicher doppelt: das neue Exemplar von selbst weg, das ältere bleibt mit allem, was daran hängt. Nur eine Meldung
    „… war eine Dublette“ – keine Aufgabe, zählt nirgends mit –, mit „Zurückholen“, wo es geht.
  - Unsicher: eine Frage „Ist das doppelt?“ mit Ja und Nein und beiden Dokumenten bzw. Einträgen direkt darunter
    (nebeneinander, am Handy untereinander). Nur dann eine Aufgabe.
  - Anderes Datum, anderer Betrag, andere Nummer oder eine andere Person im Haushalt: kein Doppel, keine Frage.
- Dokumente (Paperless, Synology Drive) prüft und löscht nur peBs Assistent; hier geht es um die eigenen Einträge.
  Vorbild: Repo peBs-ha-assistent, `dubletten_logik.py`, `dubletten.py`, in der Karte `_dublettenHtml` und
  `_dubletteFrageHtml` (dort in der CLAUDE.md: „Dubletten ab“).
- Diese Regel ist hier nur festgehalten. Was es in dieser Integration schon gegen Doppeltes gibt, steht oben; bei der
  nächsten passenden Änderung angleichen. Verlangt eine Regel oben ausdrücklich ein OK vor dem Löschen, vorher fragen.

## Aktualisieren-Knopf und „Zuletzt aktualisiert“ (feste Regel für alle peBs-Karten, 27.12.2026)

- Jeder Knopf, der Daten neu holt, nutzt den gemeinsamen Baustein `PebsAktualisieren` (Attribut `data-pebs-ak`, unverändert
  aus den anderen Karten): Solange es läuft, dreht sich das ⟳; danach kurz ✓ (grün) oder rot mit dem Grund. Holt die
  Integration von selbst Daten, setzt die Karte `data-pebs-ak="laeuft"`.
- Beim Knopf steht immer `pebsStand(zeit)`: „Zuletzt aktualisiert: TT.MM.JJJJ, HH:MM Uhr“ – mit Datum, nicht „Stand“,
  „heute“ oder „vor 5 Min.“. `zeit` ist der letzte gelungene Abruf der Integration; lädt der Knopf nur die Ansicht neu,
  der Zeitpunkt dieses Ladens. Nach dem Aktualisieren muss dort die neue Zeit stehen.
- `pebsStand` steht direkt hinter `PebsAktualisieren` und ist in allen peBs-Karten gleich.

## „Antworten“ im Baustein „Weitergeben“ (gemeinsamer Baustein, ab 1.1.0)

- Wunsch des Nutzers (20.12.2026): direkt unter Claudes Antwort antworten können, ohne woandershin zu springen.
- Unter der letzten beantworteten Rückfrage aus „Claude fragen“ steht „Antworten“ – das Feld öffnet sich genau dort
  (`fragenFormular(karte, k, auf)`), gesendet über `pebs_assistent.frage` mit `antwort_auf`; Claude sieht dabei Frage
  und Antwort davor. Erklärung zugeklappt in der Hilfe („Claude antworten (neu in 1.1)“). Abhaken durch Claude
  (`erledigen` → `<domain>.eintrag_erledigt`, peBs Assistent ab 1.68.0) gibt diese Karte ab 2.2.0 bei „Garantie läuft
  bald ab“ mit (siehe „Claude hakt „Garantie läuft bald ab“ ab“). Den Baustein in allen peBs-Karten gleich halten
  (Vorlage: eine aktuelle Karte, z. B. peBs Kontoauszüge).

## Claude hakt „Garantie läuft bald ab“ ab (ab 2.2.0)

- Wunsch des Nutzers (20./27.12.2026): Rückfragen und Einträge in anderen Bereichen soll Claude selbst als erledigt
  markieren, nicht er. Dienst `eintrag_erledigt` (`logik.claude_abhaken`, im Kern über `_dienst`; ziel
  `garantie:<id>`, auftrag, grund, antwort, rueckgaengig, ziele → ok, text, ziele), aufgerufen nur vom peBs Assistenten
  (`kern._eintrag_erledigen`, ab 1.68.0), wenn Claude eine Rückfrage aus „Claude fragen“ mit `erledigt: true` speichert.
- Abhaken heißt nur „Alles in Ordnung“ für einen Eintrag im Stand „bald“, der noch nicht gesehen ist:
  `sp["gesehen"][id]` mit `von: "claude"` und `auftrag` (bleibt beim Laden in `speicher_sauber`). Archivieren oder
  „Garantiefall“ nie. Zurück nur, solange `von`/`auftrag` passen; „Alles in Ordnung“ von Hand schreibt den Eintrag ohne
  `von` neu. `auswerten` setzt `gesehen_von`, `_bald_eintrag` zeigt „Von Claude als „Alles in Ordnung“ markiert“.
- Karte: der Eintrag (`garantie:<id>`) gibt `erledigen` nur bei `status === "bald" && !gesehen` mit; Hilfe „Claude hakt
  mit ab (neu in 2.2)“. Test: `test_claude_hakt_bald_ab`.

## Fragen an Claude als orange Zahl (ab 2.3.0, Regel für alle peBs-Karten mit „Claude fragen“)

- Wunsch des Nutzers (27.12.2026): Alles, was er in Home Assistant in ein Claude-Feld eingibt, bekommt eine orange Zahl
  und zählt in jedem Bereich mit, wo das geht – vom Absenden, bis die Antwort gesehen ist.
- Der Baustein „Weitergeben“ (gleich in allen peBs-Karten, Stand peBs Assistent 1.97.0) schickt beim Fragen den Reiter
  mit (`pebsReiter()` der Karte) und hat die Helfer `claudeAnzahl` (je Eintrag, Schlüssel wie bei
  `PebsWeitergeben.knoepfe`), `claudeJeReiter` (Fragen ohne oder mit unbekanntem Reiter zählen beim angegebenen Reiter,
  so ergeben die Reiter zusammen alle Fragen der Karte), `claudeZahl` (orange mit Sprechblase, `.pebs-claude-zahl`) und
  `claudeNeu` (in `set hass`: neu zeichnen, wenn sich die Zahlen ändern). Daten: `sensor.pebs_assistent_in_arbeit`,
  Attribute `claude_schluessel` und `claude_reiter`. peBs Menü-Zahlen färbt die Zahl grau, wenn „Fragen an Claude“ der
  Karte nicht mitzählt.
- Hier: keine Reiter (nur Filter) – `_cz(...ids)` je Garantie (`garantie:<id>`) und an jedem Filter (Summe der Garantien darin). Hilfe: Punkt in „Wichtig zu wissen“.
- Neue Einträge mit „Claude fragen“ bekommen die Zahl ebenso, neue Bereiche die Summe ihrer Einträge.

## Zeitgeber erst nach dem Start (ab 2.3.1, gemeinsamer Baustein)

- `nach_start.py` ist in allen Integrationen mit diesem Baustein gleich (Änderungen überall mitziehen): `async_call_later`
  und `async_track_time_interval` von dort statt aus `homeassistant.helpers.event` nehmen – `tests/test_nach_start.py`
  prüft das. Die Zeit läuft erst ab dem fertigen Start. Grund: Home Assistant wartet am Ende des Starts auf alle
  angemeldeten Aufgaben, höchstens 5 Minuten; das Einlesen hielt den Start so lange auf. Auch der erste Lauf beim Start
  gehört dahin – kein `hass.async_create_task` in `async_start`.
  Eingebaut in (Stand 27.12.2026): Assistent, Kostenaufstellung, Versicherungen, Strom & Wasser, Gehaltsabrechnungen,
  Kontoauszüge, Krankenkassenleistungen, Diabetes-Live, Hausanalyse, Garantieablaufliste, Google Play, Laborwerte,
  Einkäufe, Update-Überwachung, Grundlast, YouTube-Serien, FRITZ!Box-Infos, BVB-Infos, Geräteverwaltung. Bewusst nicht:
  YourLoops und Medikamente (Alarme und Erinnerungen sollen nach einem Neustart nicht später kommen), Warmwasser und
  Aquarium (Steuerung), Logs-Auswertung (misst den Start selbst); Fahrtenbuch und Dawarich warten schon selbst mit
  `async_at_started`; die übrigen haben beim Start keine solche Aufgabe.

## Veröffentlichung: Lizenz, Haftungsausschluss, keine echten Daten

Das Repo ist öffentlich. Seit 6.12.2026 gilt (so für alle peBs-Repos festgelegt):

- Lizenz MIT (Datei `LICENSE`). Die README endet mit dem Abschnitt „Haftungsausschluss“ (privates Hobbyprojekt,
  kostenlos und ohne Gewähr, Nutzung auf eigene Gefahr, darunter eine englische Zeile) – beim Überarbeiten der
  README stehen lassen.
- Tests, Beispiele und Kommentare nur mit erfundenen Namen und Orten (z. B. „Musterstadt“): keine echten Namen,
  Adressen, Koordinaten, Kennzeichen, Vertrags- oder Versichertennummern, Zugangsdaten oder Messwerte.

## Auswahllisten von A bis Z (gemeinsamer Baustein, ab 2.4.0)

- Regel für alle peBs-Karten (Wunsch des Nutzers vom 30.12.2026): alle Pull-Down-Felder alphabetisch von A bis Z – deutsch
  sortiert, Groß/klein egal, Umlaute beim Grundbuchstaben, Zahlen nach ihrem Wert.
- Baustein `PebsAz` (steht vor „✕ zum Leeren“, in allen peBs-Karten gleich – Änderungen überall mitziehen), eingebunden mit
  `PebsAz.anbinden(…)` direkt nach `PebsLeeren.anbinden(…)`. Er sortiert nach jedem Zeichnen jede `<datalist>` und jedes
  `<select>` mit dem Attribut `data-pebs-az`; die Auswahl bleibt erhalten. Oben bleiben Einträge mit leerem Wert („alle“,
  „automatisch“, „bitte wählen“), unten Einträge zum Neuanlegen (Wert beginnt mit „+“ oder „__“, oder ist „-“).
- Kein `data-pebs-az` bekommen Listen mit eigener Reihenfolge: Zeiträume, Jahre, Sortierung, Zustand, Einheiten, Stufen,
  Ja/Nein. Eine `<datalist>` mit eigener Reihenfolge bekommt `data-pebs-az="aus"`.
- Hier gekennzeichnet – `pebs-garantieablaufliste-karte.js`: `data-f="art"`.
- Neue Auswahllisten mit Namen (Personen, Kategorien, Konten, Gruppen …) immer mit `data-pebs-az` anlegen. Vorbild für
  Sortieren schon beim Erzeugen: peBs Geräteverwaltung (`az`, `azPaare`). Erklärt zugeklappt in der Hilfe der Karte
  („Auswahllisten von A bis Z“).

## Fragezeichen und Zahnrad (ab 2.5.0, gemeinsamer Baustein `PebsLeiste`)

- Regel des Nutzers für alle peBs-Karten (30.12.2026, Muster: peBs FRITZ!Box-Infos 1.14.0): Erklärungen stehen nur hinter
  einem Fragezeichen, Einstellungen nur hinter einem Zahnrad – beide rechts außen in einer schmalen Zeile über der Karte.
  Nur die Zeichen öffnen (nicht die Zeile, kein Pfeil nach unten). Der Bereich geht direkt darunter auf: Erklärungen grün
  umrandet, Einstellungen blau (`#1976d2`), Kopf- und Fußzeile in der Rahmenfarbe mit Pfeil nach oben, beide schließen auf
  ganzer Breite. Abschnitte der Erklärungen als kräftige Balken: „Zu den Einstellungen“ (nur solange sie offen sind),
  „Zum Reiter …“ (nur der gerade offene Reiter – nicht überall dieselbe Hilfe), „Allgemein“.
- Baustein `PebsLeiste` (Block „Fragezeichen und Zahnrad (gleich in allen peBs-Karten)“, Vorlage: peBs-ha-update-ueberwachung (ab 1.3.0)) –
  unverändert übernehmen. Er hält Zeile und Bereiche in einem eigenen Knoten (`#pl`) und setzt ihn nach jedem Zeichnen an
  den Anfang des Schattenbaums: `PebsLeiste.zeichnen(this, { hilfe, einst, einstHilfe, geaendert, neu })` direkt nach
  dem Zeichnen, vor dem Anbinden der Klicks. Offen/zu: `PebsLeiste.offen(karte, name)`, `PebsLeiste.oeffnen(…)`.
- peBs Menü-Zahlen (ab 2.14.0): `pebsEinstellungenPlatz()` gibt `PebsLeiste.platz(this)` zurück – bei offenen
  Einstellungen `#pl-mz`, sonst `null`. Dort stehen die Schalter „Im Menü mitzählen“; Menü-Zahlen zeigt für die Karte kein
  eigenes Zahnrad mehr. Hat die Karte keine eigenen Einstellungen, zeigt sie das Zahnrad nur, wenn Menü-Zahlen nachfragt.
- In dieser Karte:
  - Eigene Einstellungen (nur Administratoren): `_einstHtml()` steht im blauen Bereich; `this._einst` ist jetzt ein Zugriff auf `PebsLeiste` (offen/zu), das Zahnrad in der Kopfzeile der Karte gibt es nicht mehr. Die Erklärung „Was bedeuten die Einstellungen?“ steht bei offenen Einstellungen als „Zu den Einstellungen“ hinter dem Fragezeichen.
  - `_darstellen` sammelt alle `_hilfe`-Blöcke in `this._plTeile` (Paare aus Schlüssel und HTML); `allgemein` steht unter „Allgemein“, der Rest unter „Zu dieser Karte“.
- Auf- und Zuklappen: gemeinsamer Baustein `PebsKlappen` (unverändert aus peBs News 1.10.0), eingebunden mit
  `PebsKlappen.anbinden(shadowRoot)` – Doppelpfeil rechts an jeder aufklappbaren Zeile, ganze Zeile antippbar, Zeile
  „Zuklappen“ am Ende; ausnehmen mit `data-pebs-klapp="aus"`. Keine eigene `summary::after`-Gestaltung in der Karte.
- Neue Erklärungen weiter mit `_hilfe(…)` im betroffenen Reiter schreiben – sie landen von selbst hinter dem Fragezeichen.
  Nicht wieder unten in den Reiter oder als eigenen Reiter „Hilfe“/„Einstellungen“ bauen.
- Geprüft am 30.12.2026 im Test-Browser (echtes Chrome mit nachgebautem Home Assistant: Fragezeichen, Reiterwechsel,
  Zuklappen, Platz für Menü-Zahlen übersteht das Neuzeichnen); im echten Home Assistant vom Nutzer noch nicht angesehen.

### Zeilenfarben, Version in der Kopfzeile (ab 2.5.1, Baustein `PebsLeiste` wie in peBs-ha-youtube 1.26.5)

- Aufklappbare Zeilen im grünen und blauen Bereich hinterlegt (`--pl-zeile` grau, `--pl-zeile-offen` hellgrün/hellblau, oben und „Zuklappen“ unten) und schmaler.
- Im blauen Bereich keine Trennlinien (`section`, `hr`) und kein Leerraum vor den Überschriften-Balken.
- Versionsnummer rechts in der Kopfzeile: Getter `pebsVersion` der Karte (oder `version` an `PebsLeiste.zeichnen`); eigene Versionszeilen in Erklärungen/Einstellungen entfernt.

## Signierte Links gelten mindestens eine Stunde (ab 2.5.2, Regel für alle peBs-Karten)

- Anlass 2.1.2027: Vorschauen luden mit `auth/sign_path` und `expires: 120`; die Abrufe kamen erst nach Ablauf an. Home
  Assistant zählt jeden abgelaufenen Link als falsche Anmeldung (`http.ban`) und sperrte die Internet-Adresse des Hauses
  (403 in der App, für alle Geräte im WLAN über Nabu Casa). Deshalb nie kürzer als `expires: 3600`.
- Die Sperre steht in `/config/ip_bans.yaml` und bleibt über einen Neustart bestehen; aufgehoben ist sie erst, wenn der
  Eintrag dort gelöscht und Home Assistant danach neu gestartet ist.
