"""Konstanten von peBs Garantieablaufliste."""

from __future__ import annotations

DOMAIN = "pebs_garantieablaufliste"
NAME = "peBs Garantieablaufliste"
VERSION = "2.5.0"
REPO = "https://github.com/bryce2071/peBs-ha-garantieablaufliste"

SPEICHER_VERSION = 1
SPEICHER_SCHLUESSEL = DOMAIN

STATIC_URL = f"/{DOMAIN}_dateien"
KARTE_DATEI = "pebs-garantieablaufliste-karte.js"
KARTE_URL = f"{STATIC_URL}/{KARTE_DATEI}?v={VERSION}"
KARTE_TYP = "custom:pebs-garantieablaufliste-karte"
BELEG_URL = f"/api/{DOMAIN}/beleg"  # + /<Paperless-Kennung> – Beleg über Home Assistant ansehen (auch ohne VPN)
SIGNAL_NEU = f"{DOMAIN}_neu"
WS_ORT = f"{DOMAIN}/ort"
WS_ABO = f"{DOMAIN}/abonnieren"
SENSOR_ID = f"sensor.{DOMAIN}"

# ---------------------------------------------------------------- Quellen
PAPERLESS_DOMAIN = "paperless_ngx"  # Zugang (Adresse, Token) aus der Paperless-ngx-Integration – kein eigener
ASSISTENT_DOMAIN = "pebs_assistent"
ASSISTENT_SIGNAL = "pebs_assistent_neu"  # der Assistent hat gespeichert (neuer Upload, neue Auswertung …)
ASSISTENT_KASSENZETTEL = "einkauf_belege"  # Kassenzettel mit den Positionen, die Claude gelesen hat (ab 1.51.0)
BESTELL_DOMAIN = "bestellliste"  # peBs Bestellliste – Bestellungen aus dem Postfach
BESTELL_DIENST = "bestellungen"
BESTELL_SIGNAL = "bestellliste_aktualisiert"
GERAETE_DOMAIN = "pebs_geraeteverwaltung"  # führend: dort stehen Kaufdaten und Garantie am Gerät (ab 2.0.0)
GERAETE_SIGNAL = "pebs_geraeteverwaltung_neu"
GERAETE_NACHLAUF_S = 2
EINKAUF_DOMAIN = "pebs_einkaeufe"  # peBs Einkäufe – Namen der Kategorien der Kassenzettel
EINKAUF_KATEGORIEN = "kategorien"
ZEITLIMIT_S = 60
MAX_DATEI = 60 * 1024 * 1024  # größer liefert die Beleg-Ansicht nicht aus
NAMEN_S = 15 * 60  # Korrespondenten und Dokumenttypen aus Paperless so lange merken

# ---------------------------------------------------------------- Takt
START_VERZOEGERUNG_S = 90
INTERVALL_MIN = 60
NACHLAUF_S = 90  # nach einem Signal (Assistent, Bestellliste) so lange sammeln, dann neu lesen
ERWARTET_STUNDEN = 48  # so lange wartet ein Eintrag nach „Beleg hochladen“ auf das neue Dokument in Paperless
ERWARTET_TAKT_MIN = 5  # solange ein Beleg erwartet wird: so oft in Paperless nachsehen
ERWARTET_VORLAUF_S = 180  # Dokumente, die kurz vor dem Tipp auf „Hochladen“ ankamen, zählen mit
AUTO_SUCHE_TAGE = 7  # Beleg über die Bestellnummer: je Eintrag höchstens so oft in Paperless suchen
AUTO_SUCHE_JE_LAUF = 25
SUCHE_MAX = 25  # Treffer je Suche in Paperless

# ---------------------------------------------------------------- Einstellungen (Standard)
STANDARD_MONATE = 24  # gesetzliche Gewährleistung beim Kauf neuer Ware von einem Händler
BALD_TAGE = 60  # so viele Tage vor dem Ende gilt eine Garantie als „läuft bald ab“
MIN_PREIS = 30.0  # Vorschläge erst ab diesem Preis je Stück
# Warengruppen der peBs Bestellliste, die keine Vorschläge bringen (Verbrauchsware, Abos, Gebühren …)
GRUPPEN_AUS = ("Abos & Verträge", "Lebensmittel & Getränke", "Versand & Gebühren", "Medien & Software",
               "Kleidung & Schuhe", "Drogerie & Gesundheit")
# Kategorien der Kassenzettel (peBs Einkäufe), aus denen Vorschläge kommen
KATEGORIEN_AN = ("elektro", "haus_garten", "freizeit", "buero", "tier", "sonstiges")
# Falls peBs Einkäufe nicht erreichbar ist: Namen der Kategorien (Kennungen wie dort)
KATEGORIE_NAMEN = {
    "obst_gemuese": "Obst & Gemüse", "brot": "Brot & Backwaren", "milch": "Milch, Käse & Eier",
    "fleisch": "Fleisch, Wurst & Fisch", "tiefkuehl": "Tiefkühl", "vorrat": "Vorrat & Fertiges",
    "suesses": "Süßes & Snacks", "getraenke": "Getränke", "kaffee": "Kaffee & Tee",
    "alkohol": "Bier, Wein & Spirituosen", "drogerie": "Drogerie & Körperpflege", "putzen": "Putz- & Waschmittel",
    "haushalt": "Haushaltsbedarf", "gesundheit": "Gesundheit", "tier": "Tierbedarf", "kleidung": "Kleidung & Schuhe",
    "elektro": "Elektro & Technik", "haus_garten": "Haus, Garten & Werkzeug", "buero": "Schreibwaren & Büro",
    "medien": "Bücher & Zeitschriften", "freizeit": "Spiel, Sport & Hobby", "geschenke": "Geschenke & Gutscheine",
    "pfand": "Pfand", "sonstiges": "Sonstiges",
}

# Art der Absicherung (Kennung → Anzeige)
ARTEN = {
    "garantie": "Herstellergarantie",
    "gewaehrleistung": "Gewährleistung (gesetzlich)",
    "haendler": "Händlergarantie",
    "verlaengert": "Garantieverlängerung",
}
ART_HAND = "garantie"  # neue Einträge von Hand
ART_VORSCHLAG = "gewaehrleistung"  # Vorschläge: sicher ist nur die gesetzliche Gewährleistung

# Woher ein Eintrag kommt
QUELLEN = {"hand": "von Hand", "bestellung": "peBs Bestellliste", "kassenzettel": "Kassenzettel"}
BELEG_VON = {"hand": "von Hand zugeordnet", "auto": "über die Bestellnummer gefunden",
             "vorschlag": "Kassenzettel des Vorschlags", "hochgeladen": "nach dem Hochladen zugeordnet"}

# ---------------------------------------------------------------- Grenzen
MAX_EINTRAEGE = 3000
MAX_BELEGE = 6
MAX_TEXT = 160
MAX_NOTIZ = 1500
MAX_VERWORFEN = 4000
MAX_MONATE = 600  # 50 Jahre
MAX_MENGE = 999

DIENSTE = (
    "daten",
    "aktualisieren",
    "eintrag",
    "beleg",
    "belege_suchen",
    "vorschlag",
    "einstellungen",
    "diagnose",
    "assistent_offen",
    "assistent_entscheiden",
    "verbund_suchen",
    "eintrag_erledigt",  # ab 2.2.0: Claude hakt „Garantie läuft bald ab“ ab (ruft der peBs Assistent auf)
)
NUR_ANTWORT = ("daten", "belege_suchen", "diagnose", "assistent_offen", "verbund_suchen")
# peBs-Verbund (ab 1.2.0): Zentrale im peBs Assistenten (docs/verbund.md dort) – Garantien zu Bezügen anderer
# Integrationen (Bestellnummer, Paperless-Beleg, Dokument im Assistenten)
VERBUND_NAME = "peBs Garantieablaufliste"
VERBUND_KARTE = "custom:pebs-garantieablaufliste-karte"
