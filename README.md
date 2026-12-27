# peBs Garantieablaufliste

Home-Assistant-Integration mit Karte: **alles, was du kaufst und was Garantie hat, in einer Liste** – Gerät bzw.
Artikel, **Kaufpreis**, **Kaufdatum**, **gekauft bei**, **Garantiestart**, **Garantieende** und **Garantiedauer**, dazu
der **Kassenzettel bzw. die Rechnung**, die du antippst und gleich in der Karte ansiehst.

*English: Warranty list for Home Assistant – item, price, purchase date, shop, warranty start, end and period, with the
receipt or invoice from Paperless-ngx to view right in the card. Suggestions from peBs Bestellliste and receipts read
by peBs Assistent; decisions in peBs Assistent. German user interface.*

> **Ab 2.0.0** entsteht die Liste aus peBs Geräteverwaltung: Kaufdaten und Garantie werden dort am Gerät gepflegt.

> **Start von Home Assistant (ab 2.3.1):** Neu geholt wird erst, wenn Home Assistant fertig gestartet ist – so hält das
> Einlesen den Start nicht auf. Ein paar Minuten danach ist alles aktuell.

## Was die Karte zeigt

- **Je Gerät eine Zeile:** Gerät, gekauft bei, Kaufdatum, Preis, „Garantie bis …“ mit dem Rest („noch 1 Jahr 3 Monate“)
  und einem Balken, wie viel der Garantiezeit vorbei ist. Orange = läuft bald ab (Standard 60 Tage vorher), grau =
  abgelaufen bzw. im Archiv; „kein Beleg“ markiert Geräte ohne Kassenzettel/Rechnung.
- **Beleg ansehen:** Das Beleg-Symbol rechts zeigt den Kassenzettel bzw. die Rechnung direkt unter der Zeile – PDF-Seiten
  (pdf.js) oder Foto, mit Lupe und „Öffnen“ für ein eigenes Fenster. Geladen wird über Home Assistant, also auch
  unterwegs ohne VPN, obwohl Paperless nur zu Hause erreichbar ist. Mehrere Belege je Gerät gehen (z. B. Rechnung und
  Garantiekarte).
- **Aufgeklappt:** alle Angaben (Kaufpreis, Kaufdatum, gekauft bei, Garantiestart, -ende, -dauer, Art, für wen,
  Seriennummer, Bestellnummer, Herkunft, Garantiefall, Notiz), die Belege mit Anzeigen/Öffnen/Entfernen, **Beleg
  suchen**, **Beleg hochladen**, Bearbeiten, Ins Archiv, Löschen – und Kopieren, Teilen, Als Aufgabe, Claude fragen.
- **Oben:** Garantie läuft, läuft bald ab, Wert unter Garantie, abgelaufen; Filter (Aktiv, Läuft bald ab, Abgelaufen,
  Ohne Beleg, Archiv, Alle), Suche (Gerät, Händler, Seriennummer, Bestellnummer, Notiz) und Sortierung (Garantieende,
  Kaufdatum, Preis, Name). Hinweise, wenn Vorschläge warten, eine Garantie bald abläuft oder ein Beleg erwartet wird.
- **Neuer Eintrag** mit **+**: Pflicht ist nur das Gerät. Dauer mit einem Tipp (6 Monate … 5 Jahre); das Ende wird live
  berechnet – oder du trägst es so ein, wie es auf der Garantiekarte steht. „Speichern & Beleg hochladen“ springt gleich
  in den peBs Assistenten.

## Garantieende

Garantieende = Beginn (Garantiestart, sonst Kaufdatum) plus Dauer – so, wie eine Frist nach Monaten oder Jahren endet
(§ 188 BGB): gekauft am 15.03.2026, zwei Jahre → bis einschließlich 15.03.2028; gekauft am 31.01., ein Monat → bis zum
letzten Tag des Februars. Ein von Hand eingetragenes Ende geht vor.

**Art:** Herstellergarantie, gesetzliche Gewährleistung, Händlergarantie oder Garantieverlängerung. Die gesetzliche
Gewährleistung (2 Jahre beim Kauf neuer Ware von einem Händler) gilt immer – gegenüber dem Händler; eine Garantie gibt
der Hersteller freiwillig dazu.

## Woher die Einträge kommen

| Quelle | Was | Wie |
|---|---|---|
| **Von Hand** | jedes Gerät | **+** in der Karte (Dienst `eintrag`) |
| **peBs Bestellliste** | Bestellungen aus dem Postfach (Dienst `bestellliste.bestellungen`) | Vorschlag ab dem Mindestpreis je Stück (Standard 30 €), ohne abgewählte Warengruppen (Standard: Abos & Verträge, Lebensmittel & Getränke, Versand & Gebühren, Medien & Software, Kleidung & Schuhe, Drogerie & Gesundheit), ohne Storniertes, Zurückgesendetes und Erstattetes |
| **Kassenzettel** | Positionen, die Claude im peBs Assistenten gelesen hat (Dienst `pebs_assistent.einkauf_belege`, ab Assistent 1.51.0) | Vorschlag aus den gewählten Kategorien von peBs Einkäufe (Standard: Elektro & Technik, Haus, Garten & Werkzeug, Spiel, Sport & Hobby, Schreibwaren & Büro, Tierbedarf, Sonstiges); der Kassenzettel kommt gleich als Beleg mit |

Vorgeschlagen wird nur, solange die gesetzliche Frist ab Kaufdatum noch läuft und der Kauf nicht schon in der Liste
steht (gleicher Vorschlag, oder von Hand: Kaufdatum ± 5 Tage und ähnlicher Name bzw. gleicher Preis). Ein zweiter
Artikel derselben Bestellung bzw. desselben Kassenzettels ist ein eigener Kauf, auch bei gleichem Preis oder ähnlichem
Namen; nur eine wörtlich gleiche Zeile (z. B. aus zwei Mails zur selben Bestellung) wird nicht doppelt vorgeschlagen.

## Im peBs Assistenten („Zu entscheiden“)

Die Integration bietet `assistent_offen` und `assistent_entscheiden` an – der Assistent zeigt die Einträge von selbst:

- **Garantie eintragen?** – je Vorschlag: **Eintragen** (gesetzliche Gewährleistung ab Kaufdatum, Standard 24 Monate),
  **Ändern** (Gerät, Preis, Kaufdatum, Händler, Dauer, Art, Ende, Seriennummer), **Keine Garantie** (unter „Verworfen“
  mit „Wieder vorschlagen“). Beim Kassenzettel steht das Dokument im Eintrag.
- **Garantie läuft bald ab** – ab dem eingestellten Zeitraum vor dem Ende (Standard 60 Tage): **Alles in Ordnung**,
  **Garantiefall** (notiert, was gemeldet wurde), **Gerät nicht mehr da** (Archiv). Mit Beleg im Eintrag. Wird das Ende
  später geändert, kommt der Hinweis zum neuen Ende wieder.

Die Karte selbst zeigt nur einen Hinweis mit Sprung dorthin (ohne Assistenten entscheidet man die Vorschläge in der
Karte).

## Belege aus Paperless

- **Kassenzettel-Vorschlag:** der Kassenzettel ist gleich der Beleg.
- **Bestellnummer:** Einträge mit Bestellnummer und ohne Beleg sucht die Integration in Paperless (Inhalt enthält die
  Nummer) – je Eintrag höchstens einmal die Woche. Zugeordnet wird nur, was eindeutig ist (ein Dokument, sonst genau
  eine Rechnung). Eine Rechnung über mehrere Artikel kommt zu allen Einträgen derselben Bestellung; ein Dokument, das
  schon an einer anderen Bestellung hängt, nicht. Ein entfernter Beleg wird nicht noch einmal von selbst zugeordnet.
- **Beleg suchen** (nur Administratoren): passende Dokumente – Bestellnummer, Betrag in allen Schreibweisen
  („1.299,00“, „1299,00“ …), Händler (Absender oder Titel) und die zuletzt hinzugefügten –, geordnet danach, was passt
  (Bestellnummer, Betrag, Händler, Datum nahe am Kauf, Art Rechnung/Kassenzettel). Mit Suchtext: Titel oder Inhalt.
  Dokumente, die schon zu einem anderen Gerät gehören, stehen hinten und sind markiert.
- **Beleg hochladen:** springt in den Upload des peBs Assistenten (mit Link zurück). Der Eintrag wartet danach bis zu
  48 Stunden: Kommt seitdem genau ein neues Dokument in Paperless an, wird es zugeordnet; bei mehreren nur ein klar
  passendes, sonst fragt die Karte („Auswählen“).
- **Amazon:** Bestellnummern im Amazon-Format bekommen den Link zur Bestellung, wo die Rechnung zum Herunterladen liegt.

## Einrichten

1. Im Marketplace (HACS) dieses Repository als benutzerdefiniertes Repository (Integration) hinzufügen und
   installieren, Home Assistant neu starten.
2. Einstellungen → Geräte & Dienste → Integration hinzufügen → **peBs Garantieablaufliste** (keine Fragen).
3. Karte in ein Dashboard (z. B. Tab „Garantien“ im Dashboard Finanzen, Ansicht „Panel“) – sie wird automatisch
   geladen, eine Dashboard-Ressource ist nicht nötig:

```yaml
type: custom:pebs-garantieablaufliste-karte
# titel: Garantieablaufliste
# filter: aktiv   # aktiv | bald | abgelaufen | ohne_beleg | archiv | alle
```

Voraussetzung für Belege: die Paperless-ngx-Integration von Home Assistant (ihr Zugang wird mitbenutzt, nur lesend).
Optional: peBs Assistent (Hochladen, Entscheidungen, Kassenzettel), peBs Bestellliste (Bestellungen), peBs Einkäufe
(Namen der Kategorien). Sprung von anderen Seiten: `?pebs_garantie=<Kennung des Eintrags>`.

## Dienste

| Dienst | Zweck |
|---|---|
| `pebs_garantieablaufliste.daten` | alles für die Karte (nur Antwort) |
| `pebs_garantieablaufliste.aktualisieren` | Bestellungen und Kassenzettel neu lesen, erwartete Belege und Belege über die Bestellnummer suchen |
| `pebs_garantieablaufliste.eintrag` | Eintrag anlegen (ohne `id`) oder ändern – `artikel`, `menge`, `kaufpreis`, `kaufdatum`, `haendler`, `start`, `dauer_monate` (oder `dauer` + `einheit` monate/jahre), `ende`, `art`, `person`, `seriennummer`, `bestellnummer`, `notiz`, `fall_datum`, `fall_notiz`; leerer Text leert ein Feld. `aktion`: `archivieren`, `zurueckholen`, `loeschen` |
| `pebs_garantieablaufliste.beleg` | Dokument aus Paperless zuordnen (`paperless_id`, nur Administratoren), `weg`, `haupt` (an den Anfang), `erwarten` / `nicht_erwarten` (nach dem Hochladen) |
| `pebs_garantieablaufliste.belege_suchen` | passende Dokumente in Paperless (nur Antwort, nur Administratoren) – `id` bzw. Angaben eines neuen Eintrags, oder `text` |
| `pebs_garantieablaufliste.vorschlag` | Vorschlag `eintragen`, `aendern` (mit `werte`), `keine`, `wieder` – wie im Assistenten |
| `pebs_garantieablaufliste.einstellungen` | `nur_admins`, `bald_tage`, `standard_monate`, `vorschlaege`, `erinnern`, `min_preis`, `gruppen_aus`, `kategorien` (nur Administratoren) |
| `pebs_garantieablaufliste.diagnose` | nur Anzahlen (nur Antwort) |
| `pebs_garantieablaufliste.assistent_offen`, `assistent_entscheiden` | „Zu entscheiden“ im peBs Assistenten |
| `pebs_garantieablaufliste.eintrag_erledigt` | Ab 2.2.0, ruft der peBs Assistent auf: Claude markiert „Garantie läuft bald ab“ als „Alles in Ordnung“, wenn du in der Rückfrage sagst, dass das Gerät in Ordnung ist (`rueckgaengig`: wieder offen) |

Beleg ansehen: `GET /api/pebs_garantieablaufliste/beleg/<Paperless-Kennung>` (angemeldet; `?art=original` Originaldatei,
`?art=klein` Vorschaubild) – Administratoren jedes Dokument, andere Benutzer nur Belege der Liste.

## Sensor

`sensor.pebs_garantieablaufliste` – Zahl der Garantien, die bald ablaufen. Attribute: `aktiv`, `abgelaufen`,
`ohne_ende`, `ohne_beleg`, `vorschlaege`, `wert_aktiv`, `naechstes_ende`, `naechste` (die nächsten fünf mit Gerät und
Ende; nicht im Verlauf).

## Datenschutz

- Belege bleiben in Paperless; die Integration liest dort nur (Suche, Angaben, Datei für die Ansicht) und speichert
  keine Zugangsdaten. Die Liste liegt in `.storage/pebs_garantieablaufliste`.
- Belege suchen und zuordnen dürfen nur Administratoren; „Nur Administratoren“ (Zahnrad) sperrt die ganze Liste samt
  Belegen für andere Benutzer.
- Das Repository enthält nur erfundene Beispiele (Musterhandel, Musterstadt).

## Lizenz

MIT – pdf.js (Apache-2.0) siehe `custom_components/pebs_garantieablaufliste/frontend/pdfjs/`.

## Haftungsausschluss

Privates Hobbyprojekt – kostenlos und ohne Gewähr. Die Nutzung erfolgt auf eigene Gefahr; prüfe Ergebnisse und
Einstellungen selbst, bevor du dich darauf verlässt.

*Private hobby project, provided free of charge and without any warranty – use at your own risk.*
