"""Logik ohne Home Assistant: Fristen, Einträge, Stand, Vorschläge, Entscheidungen, Belege."""

from __future__ import annotations

from datetime import date

from conftest import HEUTE, ZEIT, bestellung, dokument, kassenzettel, position

from custom_components.pebs_garantieablaufliste import logik


def _sp(**einst):
    sp = logik.speicher_sauber({})
    sp["einstellungen"].update(einst)
    return sp


def _neu(sp, **werte):
    r = logik.eintrag_setzen(sp, werte, ZEIT)
    assert r["ok"], r
    return sp["eintraege"][r["id"]]


# ---------------------------------------------------------------- Fristen

def test_monate_plus_wie_bgb():
    assert logik.monate_plus(date(2026, 3, 15), 24) == date(2028, 3, 15)
    assert logik.monate_plus(date(2026, 1, 31), 1) == date(2026, 2, 28)
    assert logik.monate_plus(date(2027, 1, 31), 13) == date(2028, 2, 29)  # Schaltjahr
    assert logik.monate_plus(date(2026, 11, 30), 3) == date(2027, 2, 28)


def test_monate_zwischen_mit_einem_tag_spielraum():
    assert logik.monate_zwischen(date(2026, 3, 15), date(2028, 3, 15)) == 24
    assert logik.monate_zwischen(date(2026, 3, 15), date(2028, 3, 14)) == 24  # „bis zum Vortag“
    assert logik.monate_zwischen(date(2026, 3, 15), date(2028, 3, 13)) == 23
    assert logik.monate_zwischen(date(2026, 1, 31), date(2026, 2, 28)) == 1
    assert logik.monate_zwischen(date(2028, 3, 15), date(2026, 3, 15)) == -24


def test_dauer_und_rest_text():
    nb = "\u00a0"
    assert logik.dauer_text(24) == f"2{nb}Jahre"
    assert logik.dauer_text(30) == f"2{nb}Jahre 6{nb}Monate"
    assert logik.dauer_text(1) == f"1{nb}Monat"
    assert logik.dauer_text(None) == ""
    assert logik.rest_text(HEUTE, date(2026, 12, 17)) == "endet heute"
    assert logik.rest_text(HEUTE, date(2026, 12, 18)) == "endet morgen"
    assert logik.rest_text(HEUTE, date(2026, 12, 29)) == f"noch 12{nb}Tage"
    assert logik.rest_text(HEUTE, date(2028, 3, 17)) == f"noch 1{nb}Jahr 3{nb}Monate"
    assert logik.rest_text(HEUTE, date(2026, 12, 16)) == "gestern abgelaufen"
    assert logik.rest_text(HEUTE, date(2026, 12, 7)) == f"vor 10{nb}Tagen abgelaufen"
    assert logik.rest_text(HEUTE, date(2026, 9, 1)) == f"vor 3{nb}Monaten abgelaufen"
    assert logik.rest_text(HEUTE, date(2024, 12, 1)) == f"vor 2{nb}Jahren abgelaufen"


def test_datum_und_zahl_lesen():
    assert logik.datum_sauber("15.03.2026") == "2026-03-15"
    assert logik.datum_sauber("5.3.26") == "2026-03-05"
    assert logik.datum_sauber("2026-03-15T10:00:00+01:00") == "2026-03-15"
    assert logik.datum_sauber("31.02.2026") is None
    assert logik.datum_sauber("") is None
    assert logik.zahl_sauber("1.299,00 €") == 1299.0
    assert logik.zahl_sauber("129,99") == 129.99
    assert logik.zahl_sauber("129.99") == 129.99
    assert logik.zahl_sauber(True) is None
    assert logik.ganz_sauber(24.0, 1, 600) == 24
    assert logik.ganz_sauber("24,5", 1, 600) is None


# ---------------------------------------------------------------- Einträge

def test_eintrag_anlegen_und_berechnen():
    sp = _sp()
    e = _neu(sp, artikel="Akkuschrauber Muster AS 18", kaufpreis="129,99", kaufdatum="15.03.2026",
             haendler="Musterhandel", dauer_monate=24)
    assert e["kaufpreis"] == 129.99 and e["kaufdatum"] == "2026-03-15" and e["art"] == "garantie"
    b = logik.berechnen(e, HEUTE)
    assert b["ende"] == "2028-03-15" and b["ende_von"] == "dauer" and b["status"] == "aktiv"
    assert b["beginn"] == "2026-03-15" and 0.3 < b["fortschritt"] < 0.5
    assert b["dauer_text"] == "2\u00a0Jahre"


def test_eintrag_ende_von_hand_und_dauer_in_jahren():
    sp = _sp()
    e = _neu(sp, artikel="Waschmaschine Muster W1", kaufdatum="2025-06-01", start="2025-06-03", ende="2030-06-02")
    b = logik.berechnen(e, HEUTE)
    assert b["ende"] == "2030-06-02" and b["ende_von"] == "hand" and b["dauer_wirksam"] == 60
    r = logik.eintrag_setzen(sp, {"id": e["id"], "dauer": 3, "einheit": "jahre", "ende": ""}, ZEIT)
    assert r["ok"] and sp["eintraege"][e["id"]]["dauer_monate"] == 36
    assert logik.berechnen(sp["eintraege"][e["id"]], HEUTE)["ende"] == "2028-06-03"  # ab Garantiestart


def test_eintrag_pruefungen():
    sp = _sp()
    assert not logik.eintrag_setzen(sp, {"artikel": ""}, ZEIT)["ok"]
    assert "Datum" in logik.eintrag_setzen(sp, {"artikel": "X", "kaufdatum": "morgen"}, ZEIT)["fehler"]
    assert "vor dem Beginn" in logik.eintrag_setzen(sp, {"artikel": "X", "kaufdatum": "2026-05-01",
                                                          "ende": "2026-04-01"}, ZEIT)["fehler"]
    assert "vor dem Kaufdatum" in logik.eintrag_setzen(sp, {"artikel": "X", "kaufdatum": "2026-05-01",
                                                             "start": "2026-04-01"}, ZEIT)["fehler"]
    assert "Kaufpreis" in logik.eintrag_setzen(sp, {"artikel": "X", "kaufpreis": "viel"}, ZEIT)["fehler"]
    assert not logik.eintrag_setzen(sp, {"id": "gnichtda", "artikel": "X"}, ZEIT)["ok"]
    assert sp["eintraege"] == {}


def test_stand_bald_abgelaufen_offen_archiviert():
    sp = _sp(bald_tage=60)
    _neu(sp, artikel="Bald", kaufdatum="2025-01-20", dauer_monate=24)  # bis 20.01.2027
    _neu(sp, artikel="Weg", kaufdatum="2024-01-10", dauer_monate=24)
    _neu(sp, artikel="Offen", kaufdatum="2026-01-10")
    arch = _neu(sp, artikel="Archiv", kaufdatum="2026-01-10", dauer_monate=24)
    logik.eintrag_aktion(sp, arch["id"], "archivieren", ZEIT)
    st = {x["artikel"]: x["status"] for x in logik.auswerten(sp, [], [], HEUTE)["eintraege"]}
    assert st == {"Bald": "bald", "Weg": "abgelaufen", "Offen": "offen", "Archiv": "archiviert"}
    erg = logik.auswerten(sp, [], [], HEUTE)
    assert [x["artikel"] for x in erg["eintraege"]] == ["Bald", "Offen", "Weg", "Archiv"]
    z = erg["zaehler"]
    assert z["bald"] == 1 and z["aktiv"] == 1 and z["abgelaufen"] == 1 and z["offen"] == 1 and z["archiviert"] == 1
    assert z["ohne_beleg"] == 2  # Bald und Offen (abgelaufene und archivierte zählen nicht)


def test_loeschen_eines_vorschlags_kommt_nicht_wieder():
    sp = _sp()
    zeilen = [bestellung(7, "Mixer Muster M2", 89.0, "2026-10-01")]
    erg = logik.auswerten(sp, zeilen, [], HEUTE)
    r = logik.entscheiden(sp, erg, "vorschlaege", "b7", "eintragen", {}, ZEIT)
    assert r["ok"]
    assert logik.auswerten(sp, zeilen, [], HEUTE)["vorschlaege"] == []
    logik.eintrag_aktion(sp, r["id"], "loeschen", ZEIT)
    assert logik.auswerten(sp, zeilen, [], HEUTE)["vorschlaege"] == []
    assert sp["verworfen"]["b7"]["geloescht"] is True


# ---------------------------------------------------------------- Belege

def test_beleg_dazu_weg_haupt_und_erwarten():
    sp = _sp()
    e = _neu(sp, artikel="Fernseher Muster 55", kaufdatum="2026-11-02", dauer_monate=24)
    assert logik.beleg_setzen(sp, {"id": e["id"], "aktion": "erwarten"}, ZEIT)["ok"]
    assert e["id"] in sp["erwartet"]
    assert logik.beleg_setzen(sp, {"id": e["id"], "paperless_id": 11, "titel": "Rechnung A"}, ZEIT)["ok"]
    assert e["id"] not in sp["erwartet"]  # Beleg da – nichts mehr erwartet
    assert logik.beleg_setzen(sp, {"id": e["id"], "paperless_id": 12, "titel": "Garantiekarte", "haupt": False},
                              ZEIT)["ok"]
    assert [b["paperless_id"] for b in sp["eintraege"][e["id"]]["belege"]] == [11, 12]
    assert logik.beleg_setzen(sp, {"id": e["id"], "aktion": "haupt", "paperless_id": 12}, ZEIT)["ok"]
    assert [b["paperless_id"] for b in sp["eintraege"][e["id"]]["belege"]] == [12, 11]
    assert logik.beleg_setzen(sp, {"id": e["id"], "aktion": "weg", "paperless_id": 11}, ZEIT)["ok"]
    assert sp["eintraege"][e["id"]]["beleg_nicht"] == [11]
    assert not logik.beleg_setzen(sp, {"id": e["id"], "aktion": "weg", "paperless_id": 99}, ZEIT)["ok"]


def test_betrag_schreibweisen():
    assert logik.betrag_schreibweisen(129.99) == ["129,99", "129.99"]
    assert logik.betrag_schreibweisen(1299) == ["1.299,00", "1299,00", "1,299.00", "1299.00"]
    assert logik.betrag_schreibweisen(0) == []


def test_treffer_bewerten_bestellnummer_vor_betrag():
    ziel = {"artikel": "Kaffeevollautomat Muster K3", "kaufpreis": 499.0, "kaufdatum": "2026-11-20",
            "haendler": "Musterhandel GmbH", "bestellnummer": "MH-4711"}
    docs = [
        dokument(1, "Brief Musterbank", "2026-11-21", korrespondent="Musterbank", typ="Brief", gefunden=["betrag"]),
        dokument(2, "Rechnung MH-4711", "2026-11-22", korrespondent="Musterhandel", gefunden=["bestellnummer"]),
        dokument(3, "Kontoauszug", "2025-01-01", typ="Kontoauszug", gefunden=["neu"]),
    ]
    t = logik.treffer_bewerten(ziel, docs)
    assert [d["paperless_id"] for d in t] == [2, 1, 3]
    assert "Bestellnummer" in t[0]["warum"] and "Händler passt" in t[0]["warum"]


def test_erwartet_eins_allein_wird_zugeordnet():
    sp = _sp()
    e = _neu(sp, artikel="Staubsauger Muster S9", kaufdatum="2026-12-10", dauer_monate=24)
    logik.beleg_setzen(sp, {"id": e["id"], "aktion": "erwarten"}, "2026-12-17T09:58:00+01:00")
    neue = [dokument(40, "scan_001.pdf", "2026-12-17", hinzugefuegt="2026-12-17T09:59:30+01:00", typ=""),
            dokument(39, "Alt", "2026-12-01", hinzugefuegt="2026-12-01T08:00:00+01:00")]
    erledigt = logik.erwartet_zuordnen(sp, neue, ZEIT)
    assert erledigt and sp["eintraege"][e["id"]]["belege"][0]["paperless_id"] == 40
    assert sp["eintraege"][e["id"]]["belege"][0]["von"] == "hochgeladen"
    assert sp["erwartet"] == {}


def test_erwartet_mehrere_unklar_bleiben_zur_auswahl_und_verfallen():
    sp = _sp()
    e = _neu(sp, artikel="Staubsauger Muster S9", kaufdatum="2026-12-10", dauer_monate=24)
    logik.beleg_setzen(sp, {"id": e["id"], "aktion": "erwarten"}, "2026-12-17T09:58:00+01:00")
    neue = [dokument(41, "Scan A", "2026-12-17", hinzugefuegt="2026-12-17T09:59:00+01:00", typ=""),
            dokument(42, "Scan B", "2026-12-17", hinzugefuegt="2026-12-17T09:59:10+01:00", typ="")]
    assert logik.erwartet_zuordnen(sp, neue, ZEIT) == []
    assert sorted(sp["erwartet"][e["id"]]["kandidaten"]) == [41, 42]
    assert logik.erwartet_zuordnen(sp, [], "2026-12-20T10:00:00+01:00") == []
    assert sp["erwartet"] == {}  # nach 48 Stunden


def test_auto_beleg_nur_eindeutig():
    e = logik.leerer_eintrag()
    eins = [dokument(5, "Bestellbestätigung", "2026-01-01", typ="Brief")]
    assert logik.auto_beleg_waehlen(e, eins)["paperless_id"] == 5
    zwei = [dokument(5, "Bestellbestätigung", "2026-01-01", typ="Brief"), dokument(6, "Rechnung", "2026-01-03")]
    assert logik.auto_beleg_waehlen(e, zwei)["paperless_id"] == 6
    e["beleg_nicht"] = [6]
    assert logik.auto_beleg_waehlen(e, zwei)["paperless_id"] == 5
    drei = [dokument(7, "Rechnung 1", "2026-01-03"), dokument(8, "Rechnung 2", "2026-01-04")]
    assert logik.auto_beleg_waehlen(logik.leerer_eintrag(), drei) is None


# ---------------------------------------------------------------- Vorschläge

def test_vorschlaege_aus_bestellungen_mit_filtern():
    sp = _sp(min_preis=30.0)
    zeilen = [
        bestellung(1, "Bohrmaschine Muster B1", 79.0, "2026-11-01", gruppe="Werkzeug & Baumarkt"),
        bestellung(2, "Kabel 1 m", 9.99, "2026-11-01"),  # zu billig
        bestellung(3, "Tierfutter 12 kg", 45.0, "2026-11-01", gruppe="Lebensmittel & Getränke"),  # Gruppe aus
        bestellung(4, "Monitor Muster 27", 199.0, "2026-11-02", x="2026-11-03"),  # storniert
        bestellung(5, "Router Muster R5", 120.0, "2026-11-02", r="2026-11-10"),  # zurückgesendet
        bestellung(6, "Kopfhörer Muster K", 60.0, "2026-11-02", e="2026-11-12"),  # erstattet (voll)
        bestellung(7, "Lampe Muster L", 40.0, "2026-11-02", e="2026-11-12", eb=10.0),  # nur zum Teil erstattet
        bestellung(8, "Alter Toaster", 49.0, "2024-10-01"),  # gesetzliche Frist vorbei
        bestellung(9, "Akkus 4er", 64.0, "2026-11-05", menge=4),  # 16 € je Stück
        bestellung(10, "Jahresabo Muster", 99.0, "2026-11-05", nummer="Abo 2026", gruppe="Sonstiges"),
        bestellung(11, "Bohrmaschine Muster B1", 79.0, "2026-11-01", gruppe="Werkzeug & Baumarkt"),  # doppelt
    ]
    v = logik.vorschlaege_bilden(sp, zeilen, [], HEUTE)
    assert [x["key"] for x in v] == ["b7", "b1"]
    b1 = v[1]
    assert b1["ende"] == "2028-11-01" and b1["art"] == "gewaehrleistung" and b1["dauer_monate"] == 24
    assert b1["bestellnummer"] == "MH-000001" and b1["person"] == ""


def test_vorschlaege_aus_kassenzetteln():
    sp = _sp()
    belege = [kassenzettel(301, "2026-12-11", [
        position("Akku-Rasenmäher Muster R3", 249.0, "haus_garten"),
        position("Blumenerde 40 l", 7.99, "haus_garten"),
        position("Wein", 35.0, "alkohol"),
        position("Pfand", 0.25, "pfand", typ="pfand"),
    ], person="Peter")]
    v = logik.vorschlaege_bilden(sp, [], belege, HEUTE, {"haus_garten": "Haus, Garten & Werkzeug"})
    assert len(v) == 1
    x = v[0]
    assert x["key"] == "k301:0:24900" and x["paperless_id"] == 301 and x["haendler"] == "Musterbaumarkt Musterstadt"
    assert x["gruppe"] == "Haus, Garten & Werkzeug" and x["person"] == "Peter"
    erg = logik.auswerten(sp, [], belege, HEUTE)
    r = logik.entscheiden(sp, erg, "vorschlaege", x["key"], "eintragen", {}, ZEIT)
    e = sp["eintraege"][r["id"]]
    assert e["belege"][0]["paperless_id"] == 301 and e["belege"][0]["von"] == "vorschlag"
    assert e["quelle"] == {"art": "kassenzettel", "key": x["key"], "gruppe": "Haus, Garten & Werkzeug", "dok": "d301"}


def test_vorschlag_schon_von_hand_eingetragen():
    sp = _sp()
    _neu(sp, artikel="Bohrmaschine B1 von Muster", kaufdatum="2026-11-02", kaufpreis=79.0, dauer_monate=24)
    zeilen = [bestellung(1, "Bohrmaschine Muster B1", 79.0, "2026-11-01", gruppe="Werkzeug & Baumarkt")]
    assert logik.vorschlaege_bilden(sp, zeilen, [], HEUTE) == []


def test_zweiter_artikel_derselben_bestellung_bleibt_vorschlag():
    """Gleicher Preis oder ähnlicher Name in derselben Bestellung ist ein anderer Kauf – eine wörtlich gleiche Zeile
    (z. B. aus einer zweiten Mail zur selben Bestellung) aber nicht."""
    sp = _sp()
    zeilen = [
        bestellung(1, "Schrankkorpus Muster 100×201 cm", 320.0, "2026-09-09", menge=4, nummer="MH-77"),
        bestellung(2, "Spiegelpaneele Muster 100×201 cm", 320.0, "2026-09-09", menge=4, nummer="MH-77"),
        bestellung(3, "Akku-Ventilator Muster 18 V Solo", 51.25, "2026-04-09", nummer="MH-78"),
        bestellung(4, "Akku-Kompressor Muster 18 V Solo", 43.0, "2026-04-09", nummer="MH-78"),
        bestellung(5, "Bohrmaschine Muster B1", 79.0, "2026-11-01"),
        bestellung(6, "Bohrmaschine Muster B1", 79.0, "2026-11-01"),  # dieselbe Zeile doppelt
    ]
    v = {x["key"]: x for x in logik.vorschlaege_bilden(sp, zeilen, [], HEUTE)}
    assert sorted(v) == ["b1", "b2", "b3", "b4", "b5"]
    for k in ("b1", "b3", "b5"):
        assert logik.vorschlag_eintragen(sp, v[k], {}, ZEIT)["ok"]
    assert sorted(x["key"] for x in logik.vorschlaege_bilden(sp, zeilen, [], HEUTE)) == ["b2", "b4"]


def test_vorschlaege_aus():
    sp = _sp(vorschlaege=False)
    assert logik.vorschlaege_bilden(sp, [bestellung(1, "Monitor", 199.0, "2026-11-01")], [], HEUTE) == []
    assert [g["key"] for g in logik.auswerten(sp, [], [], HEUTE)["entscheidungen"]] == ["bald"]


# ---------------------------------------------------------------- Zu entscheiden

def test_assistent_vorschlag_eintragen_aendern_keine_wieder():
    sp = _sp()
    zeilen = [bestellung(1, "Monitor Muster 27", 199.0, "2026-11-01"),
              bestellung(2, "Drucker Muster D2", 149.0, "2026-10-01"),
              bestellung(3, "Tastatur Muster T", 59.0, "2026-09-01")]
    erg = logik.auswerten(sp, zeilen, [], HEUTE)
    g = next(x for x in erg["entscheidungen"] if x["key"] == "vorschlaege")
    assert [e["id"] for e in g["eintraege"]] == ["b1", "b2", "b3"]
    e1 = g["eintraege"][0]
    assert e1["betrag"] == 199.0 and e1["datum"] == "2026-11-01"
    assert {a["key"] for a in e1["aktionen"]} == {"eintragen", "aendern", "keine"}
    assert next(f for f in e1["felder"] if f["key"] == "dauer_monate")["wert"] == 24

    r = logik.entscheiden(sp, erg, "vorschlaege", "b1", "eintragen", {}, ZEIT)
    assert r["ok"] and "28.11.2028" not in r["text"] and "01.11.2028" in r["text"]
    werte = {"artikel": "Drucker D2", "dauer_monate": 36, "art": "garantie", "seriennummer": "SN-1"}
    r = logik.entscheiden(sp, erg, "vorschlaege", "b2", "aendern", werte, ZEIT)
    e2 = sp["eintraege"][r["id"]]
    assert e2["artikel"] == "Drucker D2" and e2["dauer_monate"] == 36 and e2["seriennummer"] == "SN-1"
    assert e2["art"] == "garantie" and e2["quelle"]["key"] == "b2" and e2["bestellnummer"] == "MH-000002"
    assert logik.entscheiden(sp, erg, "vorschlaege", "b3", "keine", {}, ZEIT)["ok"]

    erg = logik.auswerten(sp, zeilen, [], HEUTE)
    g = next(x for x in erg["entscheidungen"] if x["key"] == "vorschlaege")
    assert g["eintraege"] == [] and [v["id"] for v in g["verworfen"]] == ["b3"]
    assert logik.entscheiden(sp, erg, "vorschlaege", "b3", "wieder", {}, ZEIT)["ok"]
    assert [v["key"] for v in logik.auswerten(sp, zeilen, [], HEUTE)["vorschlaege"]] == ["b3"]
    # zweimal getippt (alte Liste im Assistenten): kein zweiter Eintrag
    r = logik.entscheiden(sp, erg, "vorschlaege", "b1", "eintragen", {}, ZEIT)
    assert not r["ok"] and "schon" in r["fehler"] and len(sp["eintraege"]) == 2


def test_assistent_bald_ok_fall_archivieren():
    sp = _sp(bald_tage=60)
    a = _neu(sp, artikel="Kühlschrank Muster KS", kaufdatum="2025-01-20", dauer_monate=24)
    b = _neu(sp, artikel="Herd Muster H", kaufdatum="2025-02-01", dauer_monate=24)
    c = _neu(sp, artikel="Föhn Muster F", kaufdatum="2025-01-25", dauer_monate=24)
    erg = logik.auswerten(sp, [], [], HEUTE)
    g = next(x for x in erg["entscheidungen"] if x["key"] == "bald")
    assert [e["id"] for e in g["eintraege"]] == [a["id"], c["id"], b["id"]]
    assert g["eintraege"][0]["datum"] == "2027-01-20" and "Ein Beleg fehlt noch" in g["eintraege"][0]["hinweis"]

    assert logik.entscheiden(sp, erg, "bald", a["id"], "ok", {}, ZEIT)["ok"]
    assert not logik.entscheiden(sp, erg, "bald", b["id"], "fall", {}, ZEIT)["ok"]  # ohne Notiz
    assert logik.entscheiden(sp, erg, "bald", b["id"], "fall", {"notiz": "Ceranfeld gesprungen"}, ZEIT)["ok"]
    assert sp["eintraege"][b["id"]]["fall"] == {"datum": "2026-12-17", "notiz": "Ceranfeld gesprungen"}
    assert logik.entscheiden(sp, erg, "bald", c["id"], "archivieren", {}, ZEIT)["ok"]

    erg = logik.auswerten(sp, [], [], HEUTE)
    g = next(x for x in erg["entscheidungen"] if x["key"] == "bald")
    assert g["eintraege"] == [] and {e["id"] for e in g["verworfen"]} == {a["id"], b["id"]}
    # Ende verlängert → der Hinweis kommt wieder, wenn es wieder bald so weit ist
    logik.eintrag_setzen(sp, {"id": a["id"], "ende": "2027-02-01"}, ZEIT)
    g = next(x for x in logik.auswerten(sp, [], [], HEUTE)["entscheidungen"] if x["key"] == "bald")
    assert [e["id"] for e in g["eintraege"]] == [a["id"]]
    assert logik.entscheiden(sp, erg, "bald", b["id"], "wieder", {}, ZEIT)["ok"]



def test_claude_hakt_bald_ab():
    """Ab 2.2.0: Dienst eintrag_erledigt – Claude markiert „Garantie läuft bald ab“ als „Alles in Ordnung“; andere
    Einträge haben nichts abzuhaken; „Rückgängig“ nur, solange es so steht und für dieselbe Rückfrage."""
    sp = _sp(bald_tage=60)
    a = _neu(sp, artikel="Kühlschrank Muster KS", kaufdatum="2025-01-20", dauer_monate=24)
    b = _neu(sp, artikel="Herd Muster H", kaufdatum="2026-06-01", dauer_monate=24)  # läuft noch lange
    erg = logik.auswerten(sp, [], [], HEUTE)
    r = logik.claude_abhaken(sp, erg, f"garantie:{a['id']}", "f1", False, [], ZEIT)
    assert r["ok"] and r["ziele"] == [f"garantie:{a['id']}"] and r.pop("geaendert")
    assert sp["gesehen"][a["id"]]["von"] == "claude" and sp["gesehen"][a["id"]]["auftrag"] == "f1"
    erg = logik.auswerten(sp, [], [], HEUTE)
    g = next(x for x in erg["entscheidungen"] if x["key"] == "bald")
    assert g["eintraege"] == [] and g["verworfen"][0]["hinweis"].startswith("Von Claude als „Alles in Ordnung“")
    assert logik.speicher_sauber(sp)["gesehen"][a["id"]]["von"] == "claude"  # bleibt beim Laden
    assert logik.claude_abhaken(sp, erg, f"garantie:{a['id']}", "f2", False, [], ZEIT)["ziele"] == []  # schon so
    assert not logik.claude_abhaken(sp, erg, f"garantie:{b['id']}", "f3", False, [], ZEIT)["ok"]  # nichts offen
    assert not logik.claude_abhaken(sp, erg, "garantie:gnichts", "f3", False, [], ZEIT)["ok"]
    assert not logik.claude_abhaken(sp, erg, "hinweis:1", "f3", False, [], ZEIT)["ok"]
    assert not logik.claude_abhaken(sp, erg, f"garantie:{a['id']}", "anders", True, [], ZEIT)["ok"]
    r = logik.claude_abhaken(sp, erg, f"garantie:{a['id']}", "f1", True, [f"garantie:{a['id']}"], ZEIT)
    assert r["ok"] and a["id"] not in sp["gesehen"]
    # von Hand „Alles in Ordnung“ → Claude nimmt nichts zurück
    assert logik.entscheiden(sp, logik.auswerten(sp, [], [], HEUTE), "bald", a["id"], "ok", {}, ZEIT)["ok"]
    assert not logik.claude_abhaken(sp, erg, f"garantie:{a['id']}", "f1", True, [], ZEIT)["ok"]
    assert "von" not in sp["gesehen"][a["id"]]

def test_unbekanntes_wird_abgelehnt():
    sp = _sp()
    erg = logik.auswerten(sp, [], [], HEUTE)
    assert not logik.entscheiden(sp, erg, "gibtsnicht", "x", "ok", {}, ZEIT)["ok"]
    assert not logik.entscheiden(sp, erg, "vorschlaege", "b999", "eintragen", {}, ZEIT)["ok"]
    assert not logik.entscheiden(sp, erg, "bald", "gnichts", "ok", {}, ZEIT)["ok"]


# ---------------------------------------------------------------- Speicher und Einstellungen

def test_speicher_sauber_verwirft_kaputtes():
    sp = logik.speicher_sauber({
        "eintraege": {"gok": {"id": "gok", "artikel": "Gut", "kaufpreis": "12,50", "belege": [{"paperless_id": "7"},
                                                                                             {"paperless_id": "x"}]},
                      "x": {"id": "kaputt", "artikel": "A"}, "y": "unsinn", "gleer": {"id": "gleer", "artikel": ""}},
        "gesehen": {"gok": {"ende": "2027-01-01"}, "gweg": {"ende": "2027-01-01"}},
        "erwartet": {"gok": {"seit": ZEIT, "kandidaten": [1, "2", "x"]}},
        "einstellungen": {"bald_tage": 9999, "min_preis": "15", "gruppen_aus": ["A", "A", ""]},
    })
    assert list(sp["eintraege"]) == ["gok"]
    assert sp["eintraege"]["gok"]["kaufpreis"] == 12.5 and sp["eintraege"]["gok"]["belege"][0]["paperless_id"] == 7
    assert list(sp["gesehen"]) == ["gok"] and sp["erwartet"]["gok"]["kandidaten"] == [1, 2]
    assert sp["einstellungen"]["bald_tage"] == 60 and sp["einstellungen"]["min_preis"] == 15.0
    assert sp["einstellungen"]["gruppen_aus"] == ["A"]


def test_einstellungen_setzen():
    sp = _sp()
    assert logik.einstellungen_setzen(sp, {"bald_tage": "30", "min_preis": "50,00", "vorschlaege": False,
                                           "kategorien": ["elektro"]})["ok"]
    e = sp["einstellungen"]
    assert e["bald_tage"] == 30 and e["min_preis"] == 50.0 and not e["vorschlaege"] and e["kategorien"] == ["elektro"]
    assert not logik.einstellungen_setzen(sp, {"bald_tage": 0})["ok"]
    assert not logik.einstellungen_setzen(sp, {"min_preis": "viel"})["ok"]


def test_amazon_link():
    sp = _sp()
    e = _neu(sp, artikel="Kamera", kaufdatum="2026-11-01", dauer_monate=24, haendler="Amazon",
             bestellnummer="123-4567890-1234567")
    assert logik.berechnen(e, HEUTE)["links"][0]["url"].endswith("orderID=123-4567890-1234567")
    e2 = _neu(sp, artikel="Lampe", kaufdatum="2026-11-01", haendler="Musterhandel", bestellnummer="123-4567890-1234567")
    assert logik.berechnen(e2, HEUTE)["links"] == []


def test_diagnose_nur_zahlen():
    sp = _sp()
    _neu(sp, artikel="Testgerät Alpha", kaufdatum="2026-01-01", dauer_monate=24)
    dg = logik.diagnose(sp, logik.auswerten(sp, [bestellung(1, "Monitor Beta", 199.0, "2026-11-01")], [], HEUTE))
    assert dg["eintraege"] == 1 and dg["vorschlaege"] == 1 and dg["quellen"] == {"hand": 1}
    assert "Alpha" not in str(dg) and "Beta" not in str(dg)
