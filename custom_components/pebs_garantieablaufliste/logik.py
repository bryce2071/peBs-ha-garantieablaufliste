"""Reine Logik ohne Home Assistant (testbar mit ``python -m pytest tests``).

Einträge prüfen und speichern, Ende der Garantie berechnen, Stand je Eintrag (aktiv, läuft bald ab, abgelaufen),
Vorschläge aus peBs Bestellliste und den Kassenzetteln (peBs Assistent bzw. peBs Einkäufe), Entscheidungen unter „Zu
entscheiden“ im peBs Assistenten, Bewerten von Belegen aus Paperless.
"""

from __future__ import annotations

import calendar
import copy
import math
import re
import secrets
from datetime import date, datetime, timedelta
from typing import Any

from .const import (
    ART_HAND,
    ART_VORSCHLAG,
    ARTEN,
    BALD_TAGE,
    BELEG_VON,
    ERWARTET_STUNDEN,
    ERWARTET_VORLAUF_S,
    GRUPPEN_AUS,
    KATEGORIE_NAMEN,
    KATEGORIEN_AN,
    MAX_BELEGE,
    MAX_EINTRAEGE,
    MAX_MENGE,
    MAX_MONATE,
    MAX_NOTIZ,
    MAX_TEXT,
    MAX_VERWORFEN,
    MIN_PREIS,
    QUELLEN,
    SPEICHER_VERSION,
    STANDARD_MONATE,
)

NB = "\u00a0"
_LEER = (None, "")


# ---------------------------------------------------------------- Hilfen

def txt(wert: Any, laenge: int = MAX_TEXT) -> str:
    """Einzeiliger Text ohne doppelte Leerzeichen, höchstens ``laenge`` Zeichen."""
    if wert is None or isinstance(wert, (dict, list)):
        return ""
    return re.sub(r"\s+", " ", str(wert)).strip()[:laenge]


def mehrzeilig(wert: Any, laenge: int = MAX_NOTIZ) -> str:
    if wert is None or isinstance(wert, (dict, list)):
        return ""
    zeilen = [re.sub(r"[ \t\r\f\v]+", " ", z).strip() for z in str(wert).split("\n")]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(zeilen)).strip()[:laenge]


def leer(wert: Any) -> bool:
    return wert is None or (isinstance(wert, str) and not wert.strip())


_ISO = re.compile(r"^\s*(\d{4})-(\d{1,2})-(\d{1,2})")
_DE = re.compile(r"^\s*(\d{1,2})\.(\d{1,2})\.(\d{2}|\d{4})\s*$")


def datum_sauber(wert: Any) -> str | None:
    """JJJJ-MM-TT – auch aus „TT.MM.JJJJ“, „TT.MM.JJ“ oder einem Zeitstempel. None, wenn es kein gültiges Datum ist."""
    if isinstance(wert, datetime):
        return wert.date().isoformat()
    if isinstance(wert, date):
        return wert.isoformat()
    if wert is None or isinstance(wert, (bool, int, float, dict, list)):
        return None
    s = str(wert)
    if m := _ISO.match(s):
        j, mo, t = int(m[1]), int(m[2]), int(m[3])
    elif m := _DE.match(s):
        t, mo, j = int(m[1]), int(m[2]), int(m[3])
        if j < 100:
            j += 2000
    else:
        return None
    if not 1970 <= j <= 2200:
        return None
    try:
        return date(j, mo, t).isoformat()
    except ValueError:
        return None


def zu_datum(iso: Any) -> date | None:
    s = datum_sauber(iso)
    return date.fromisoformat(s) if s else None


def de_datum(iso: Any) -> str:
    d = zu_datum(iso)
    return d.strftime("%d.%m.%Y") if d else ""


def zahl_sauber(wert: Any) -> float | None:
    """Zahl aus Karte oder Assistent: 129.99, „129,99 €“, „1.299,00“ – None ohne Zahl."""
    if isinstance(wert, bool) or wert is None:
        return None
    if isinstance(wert, (int, float)):
        return float(wert) if math.isfinite(wert) else None
    s = re.sub(r"[\s\u00a0€]|EUR", "", str(wert), flags=re.IGNORECASE)
    if not s:
        return None
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    elif s.count(".") > 1:
        s = s.replace(".", "")
    try:
        x = float(s)
    except ValueError:
        return None
    return x if math.isfinite(x) else None


def ganz_sauber(wert: Any, mini: int, maxi: int) -> int | None:
    x = zahl_sauber(wert)
    if x is None or abs(x - round(x)) > 1e-6:
        return None
    n = int(round(x))
    return n if mini <= n <= maxi else None


def eur(wert: Any) -> str:
    x = zahl_sauber(wert)
    if x is None:
        return ""
    s = f"{abs(x):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"{'−' if x < 0 else ''}{s}{NB}€"


def neue_id(vorhanden: Any) -> str:
    while True:
        k = f"g{secrets.token_hex(4)}"
        if k not in vorhanden:
            return k


# ---------------------------------------------------------------- Fristen

def monate_plus(tag: date, monate: int) -> date:
    """Tag plus Monate: derselbe Tag im Zielmonat, sonst dessen letzter Tag (31.01. + 1 Monat = 28./29.02.) – so endet
    eine Frist nach Monaten oder Jahren (§ 188 BGB: Kauf am 15.03.2026, zwei Jahre → bis einschließlich 15.03.2028)."""
    m = tag.month - 1 + int(monate)
    j = tag.year + m // 12
    mo = m % 12 + 1
    return date(j, mo, min(tag.day, calendar.monthrange(j, mo)[1]))


def monate_zwischen(a: date, b: date) -> int:
    """Volle Monate von a bis b – ein Tag Spielraum („bis zum Vortag“ zählt als voller Monat)."""
    if b < a:
        return -monate_zwischen(b, a)
    n = (b.year - a.year) * 12 + (b.month - a.month)
    grenze = b + timedelta(days=1)
    while n > 0 and monate_plus(a, n) > grenze:
        n -= 1
    while monate_plus(a, n + 1) <= grenze:
        n += 1
    return n


def dauer_text(monate: int | None) -> str:
    """24 → „2 Jahre“, 30 → „2 Jahre 6 Monate“, 6 → „6 Monate“."""
    if monate is None or monate <= 0:
        return ""
    j, m = divmod(int(monate), 12)
    teile = []
    if j:
        teile.append(f"{j}{NB}Jahr" if j == 1 else f"{j}{NB}Jahre")
    if m:
        teile.append(f"{m}{NB}Monat" if m == 1 else f"{m}{NB}Monate")
    return " ".join(teile)


def _vor(n: int, einheit: str) -> str:
    """Dativ für „vor …“: vor 1 Tag, vor 3 Tagen, vor 2 Monaten, vor 1 Jahr."""
    mehr = {"Tag": "Tagen", "Monat": "Monaten", "Jahr": "Jahren"}[einheit]
    return f"{n}{NB}{einheit if n == 1 else mehr}"


def rest_text(heute: date, ende: date | None) -> str:
    """„noch 1 Jahr 3 Monate“, „noch 12 Tage“, „endet heute“, „vor 3 Monaten abgelaufen“."""
    if ende is None:
        return ""
    tage = (ende - heute).days
    if tage < 0:
        vorbei = -tage
        if vorbei == 1:
            return "gestern abgelaufen"
        if vorbei < 31:
            return f"vor {_vor(vorbei, 'Tag')} abgelaufen"
        mon = monate_zwischen(ende, heute)
        if mon < 12:
            return f"vor {_vor(max(1, mon), 'Monat')} abgelaufen"
        return f"vor {_vor(mon // 12, 'Jahr')} abgelaufen"
    if tage == 0:
        return "endet heute"
    if tage == 1:
        return "endet morgen"
    mon = monate_zwischen(heute, ende)
    if tage < 31 or mon < 1:
        return f"noch {tage}{NB}Tage"
    return f"noch {dauer_text(mon)}"


# ---------------------------------------------------------------- Speicher

def einstellungen_sauber(roh: Any) -> dict[str, Any]:
    r = roh if isinstance(roh, dict) else {}
    bald = ganz_sauber(r.get("bald_tage"), 1, 730)
    monate = ganz_sauber(r.get("standard_monate"), 1, MAX_MONATE)
    preis = zahl_sauber(r.get("min_preis"))
    gruppen = r.get("gruppen_aus")
    kategorien = r.get("kategorien")
    return {
        "nur_admins": bool(r.get("nur_admins", False)),
        "bald_tage": bald if bald is not None else BALD_TAGE,
        "standard_monate": monate if monate is not None else STANDARD_MONATE,
        "vorschlaege": bool(r.get("vorschlaege", True)),
        "erinnern": bool(r.get("erinnern", True)),
        "min_preis": round(preis, 2) if preis is not None and 0 <= preis <= 1_000_000 else MIN_PREIS,
        "gruppen_aus": _namen_liste(gruppen) if isinstance(gruppen, list) else list(GRUPPEN_AUS),
        "kategorien": _namen_liste(kategorien, 40) if isinstance(kategorien, list) else list(KATEGORIEN_AN),
    }


def _namen_liste(werte: Any, laenge: int = 80, anzahl: int = 100) -> list[str]:
    aus: list[str] = []
    for w in werte if isinstance(werte, list) else []:
        t = txt(w, laenge)
        if t and t not in aus:
            aus.append(t)
    return aus[:anzahl]


def beleg_sauber(roh: Any) -> dict[str, Any] | None:
    if not isinstance(roh, dict):
        return None
    pid = ganz_sauber(roh.get("paperless_id"), 1, 10**12)
    if pid is None:
        return None
    von = txt(roh.get("von"), 20)
    return {"paperless_id": pid, "titel": txt(roh.get("titel"), 200), "datum": datum_sauber(roh.get("datum")) or "",
            "typ": txt(roh.get("typ"), 80), "korrespondent": txt(roh.get("korrespondent"), 100),
            "von": von if von in BELEG_VON else "hand", "zeit": txt(roh.get("zeit"), 40)}


def _fall_sauber(roh: Any) -> dict[str, str] | None:
    if not isinstance(roh, dict):
        return None
    notiz = mehrzeilig(roh.get("notiz"), 600)
    datum = datum_sauber(roh.get("datum")) or ""
    return {"datum": datum, "notiz": notiz} if (notiz or datum) else None


def leerer_eintrag(zeit: str = "") -> dict[str, Any]:
    return {
        "id": "", "artikel": "", "menge": 1, "kaufpreis": None, "kaufdatum": None, "haendler": "", "start": None,
        "dauer_monate": None, "ende_hand": None, "art": ART_HAND, "person": "", "seriennummer": "",
        "bestellnummer": "", "notiz": "", "belege": [], "beleg_nicht": [], "quelle": {"art": "hand"}, "fall": None,
        "archiviert": None, "angelegt": zeit, "geaendert": zeit, "beleg_gesucht": None,
    }


def eintrag_sauber(roh: Any) -> dict[str, Any] | None:
    if not isinstance(roh, dict):
        return None
    eid = txt(roh.get("id"), 20)
    artikel = txt(roh.get("artikel"), MAX_TEXT)
    if not re.fullmatch(r"g[0-9a-z]{2,19}", eid) or not artikel:
        return None
    e = leerer_eintrag()
    preis = zahl_sauber(roh.get("kaufpreis"))
    belege: list[dict[str, Any]] = []
    for b in roh.get("belege") or []:
        s = beleg_sauber(b)
        if s and all(x["paperless_id"] != s["paperless_id"] for x in belege):
            belege.append(s)
    quelle = roh.get("quelle") if isinstance(roh.get("quelle"), dict) else {}
    q_art = txt(quelle.get("art"), 20)
    art = txt(roh.get("art"), 20)
    e.update(
        id=eid, artikel=artikel, menge=ganz_sauber(roh.get("menge"), 1, MAX_MENGE) or 1,
        kaufpreis=round(preis, 2) if preis is not None and preis >= 0 else None,
        kaufdatum=datum_sauber(roh.get("kaufdatum")), haendler=txt(roh.get("haendler"), 100),
        start=datum_sauber(roh.get("start")), dauer_monate=ganz_sauber(roh.get("dauer_monate"), 1, MAX_MONATE),
        ende_hand=datum_sauber(roh.get("ende_hand")), art=art if art in ARTEN else ART_HAND,
        person=txt(roh.get("person"), 60), seriennummer=txt(roh.get("seriennummer"), 80),
        bestellnummer=txt(roh.get("bestellnummer"), 80), notiz=mehrzeilig(roh.get("notiz"), MAX_NOTIZ),
        belege=belege[:MAX_BELEGE],
        beleg_nicht=[n for n in (ganz_sauber(x, 1, 10**12) for x in roh.get("beleg_nicht") or []) if n][:50],
        quelle={"art": q_art if q_art in QUELLEN else "hand", "key": txt(quelle.get("key"), 100),
                "gruppe": txt(quelle.get("gruppe"), 80), "dok": txt(quelle.get("dok"), 40)},
        fall=_fall_sauber(roh.get("fall")), archiviert=txt(roh.get("archiviert"), 40) or None,
        angelegt=txt(roh.get("angelegt"), 40), geaendert=txt(roh.get("geaendert"), 40),
        beleg_gesucht=txt(roh.get("beleg_gesucht"), 40) or None,
    )
    return e


def _verworfen_sauber(roh: Any) -> dict[str, Any] | None:
    if not isinstance(roh, dict):
        return None
    betrag = zahl_sauber(roh.get("betrag"))
    return {"zeit": txt(roh.get("zeit"), 40), "titel": txt(roh.get("titel"), MAX_TEXT),
            "datum": datum_sauber(roh.get("datum")) or "", "betrag": round(betrag, 2) if betrag is not None else None,
            "haendler": txt(roh.get("haendler"), 100), "quelle": txt(roh.get("quelle"), 20),
            "geloescht": bool(roh.get("geloescht"))}


def speicher_sauber(roh: Any) -> dict[str, Any]:
    r = roh if isinstance(roh, dict) else {}
    eintraege: dict[str, dict[str, Any]] = {}
    for wert in (r.get("eintraege") or {}).values() if isinstance(r.get("eintraege"), dict) else []:
        e = eintrag_sauber(wert)
        if e and len(eintraege) < MAX_EINTRAEGE:
            eintraege[e["id"]] = e
    verworfen: dict[str, dict[str, Any]] = {}
    for k, v in (r.get("verworfen") or {}).items() if isinstance(r.get("verworfen"), dict) else []:
        s = _verworfen_sauber(v)
        if s and txt(k, 100):
            verworfen[txt(k, 100)] = s
    if len(verworfen) > MAX_VERWORFEN:  # die ältesten fallen weg
        verworfen = dict(sorted(verworfen.items(), key=lambda kv: kv[1]["zeit"])[-MAX_VERWORFEN:])
    gesehen = {k: {"ende": datum_sauber(v.get("ende")) or "", "zeit": txt(v.get("zeit"), 40),
                   **({"von": "claude", "auftrag": txt(v.get("auftrag"), 40)} if v.get("von") == "claude" else {})}
               for k, v in (r.get("gesehen") or {}).items() if k in eintraege and isinstance(v, dict)}
    erwartet = {}
    for k, v in (r.get("erwartet") or {}).items() if isinstance(r.get("erwartet"), dict) else []:
        if k in eintraege and isinstance(v, dict) and txt(v.get("seit"), 40):
            erwartet[k] = {"seit": txt(v.get("seit"), 40),
                           "kandidaten": [n for n in (ganz_sauber(x, 1, 10**12) for x in v.get("kandidaten") or [])
                                          if n][:10]}
    return {"version": SPEICHER_VERSION, "eintraege": eintraege, "verworfen": verworfen, "gesehen": gesehen,
            "erwartet": erwartet, "aus_geraeten": txt(r.get("aus_geraeten"), 40),
            "einstellungen": einstellungen_sauber(r.get("einstellungen"))}


# ---------------------------------------------------------------- Einträge aus peBs Geräteverwaltung (ab 2.0.0)

def eintraege_uebernehmen(sp: dict[str, Any], liste: Any, zeit: str = "") -> None:
    """Die Einträge sind nur noch ein Abbild der Geräte. Merker zu verschwundenen Einträgen fallen weg; der Kauf eines
    gelöschten Geräts kommt nicht wieder als Vorschlag."""
    neu = [e for e in (eintrag_sauber(x) for x in liste or []) if e]
    da = {e["id"] for e in neu}
    for eid, e in sp["eintraege"].items():
        key = (e.get("quelle") or {}).get("key")
        if eid not in da and key:
            sp["verworfen"][key] = _verworfen_sauber({
                "zeit": zeit, "titel": e["artikel"], "datum": e["kaufdatum"], "betrag": e["kaufpreis"],
                "haendler": e["haendler"], "quelle": e["quelle"]["art"], "geloescht": True})
    sp["eintraege"] = {e["id"]: e for e in neu}
    for teil in ("gesehen", "erwartet"):
        sp[teil] = {k: v for k, v in sp[teil].items() if k in sp["eintraege"]}


def geaenderte(vorher: dict[str, Any], jetzt: dict[str, Any]) -> list[dict[str, Any]]:
    """Einträge, die hier geändert oder angelegt wurden (Kauf übernommen, Beleg gefunden …) – gehen ans Gerät."""
    return [copy.deepcopy(e) for k, e in jetzt.items() if vorher.get(k) != e]


# ---------------------------------------------------------------- Einträge ändern

_TEXTE = {"artikel": MAX_TEXT, "haendler": 100, "person": 60, "seriennummer": 80, "bestellnummer": 80}
_DATEN = {"kaufdatum": "Kaufdatum", "start": "Garantiestart", "ende": "Garantieende"}


def _felder_uebernehmen(e: dict[str, Any], d: dict[str, Any]) -> str:
    """Übergebene Felder in den Eintrag – leerer Text leert ein Feld. Antwort: Fehlertext oder „“."""
    for k, n in _TEXTE.items():
        if k in d:
            e[k] = txt(d[k], n)
    if "notiz" in d:
        e["notiz"] = mehrzeilig(d["notiz"], MAX_NOTIZ)
    if "menge" in d:
        if leer(d["menge"]):
            e["menge"] = 1
        else:
            m = ganz_sauber(d["menge"], 1, MAX_MENGE)
            if m is None:
                return f"Menge: bitte eine ganze Zahl von 1 bis {MAX_MENGE}."
            e["menge"] = m
    if "kaufpreis" in d:
        if leer(d["kaufpreis"]):
            e["kaufpreis"] = None
        else:
            x = zahl_sauber(d["kaufpreis"])
            if x is None or x < 0 or x > 10_000_000:
                return "Kaufpreis: bitte einen Betrag eintragen (z. B. 129,99)."
            e["kaufpreis"] = round(x, 2)
    for k, name in _DATEN.items():
        if k not in d:
            continue
        ziel = "ende_hand" if k == "ende" else k
        if leer(d[k]):
            e[ziel] = None
            continue
        tag = datum_sauber(d[k])
        if tag is None:
            return f"{name}: bitte ein Datum eintragen (TT.MM.JJJJ)."
        e[ziel] = tag
    if "dauer_monate" in d:
        if leer(d["dauer_monate"]):
            e["dauer_monate"] = None
        else:
            m = ganz_sauber(d["dauer_monate"], 1, MAX_MONATE)
            if m is None:
                return "Garantiedauer: bitte ganze Monate (1 bis 600)."
            e["dauer_monate"] = m
    elif "dauer" in d:
        if leer(d["dauer"]):
            e["dauer_monate"] = None
        else:
            x = zahl_sauber(d["dauer"])
            jahre = str(d.get("einheit") or "monate").lower().startswith("j")
            m = None if x is None else round(x * 12) if jahre else round(x)
            if m is None or not 1 <= m <= MAX_MONATE or (not jahre and abs(x - round(x)) > 1e-6):
                return "Garantiedauer: bitte eine Zahl (Monate oder Jahre)."
            e["dauer_monate"] = int(m)
    if "art" in d and not leer(d["art"]):
        art = txt(d["art"], 20)
        if art not in ARTEN:
            return f"Unbekannte Art „{art}“."
        e["art"] = art
    if "fall_notiz" in d or "fall_datum" in d:
        fall = dict(e.get("fall") or {})
        if "fall_notiz" in d:
            fall["notiz"] = mehrzeilig(d["fall_notiz"], 600)
        if "fall_datum" in d:
            if leer(d["fall_datum"]):
                fall["datum"] = ""
            else:
                tag = datum_sauber(d["fall_datum"])
                if tag is None:
                    return "Garantiefall: bitte ein Datum eintragen (TT.MM.JJJJ)."
                fall["datum"] = tag
        e["fall"] = _fall_sauber(fall)
    return ""


def _pruefen(e: dict[str, Any]) -> str:
    if not e["artikel"]:
        return "Bitte das Gerät bzw. den Artikel eintragen."
    if e["start"] and e["kaufdatum"] and e["start"] < e["kaufdatum"]:
        return "Der Garantiestart liegt vor dem Kaufdatum."
    beginn = e["start"] or e["kaufdatum"]
    if e["ende_hand"] and beginn and e["ende_hand"] < beginn:
        return "Das Garantieende liegt vor dem Beginn der Garantie."
    return ""


def eintrag_setzen(sp: dict[str, Any], d: dict[str, Any], zeit: str, *, quelle: dict[str, Any] | None = None,
                   belege: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Eintrag anlegen (ohne id) oder ändern (mit id). Nur übergebene Felder ändern sich.
    Antwort {ok, id, text} bzw. {ok: False, fehler}."""
    eid = txt(d.get("id"), 20)
    alt = sp["eintraege"].get(eid) if eid else None
    if eid and alt is None:
        return {"ok": False, "fehler": "Den Eintrag gibt es nicht mehr."}
    if alt is None and len(sp["eintraege"]) >= MAX_EINTRAEGE:
        return {"ok": False, "fehler": f"Höchstens {MAX_EINTRAEGE} Einträge."}
    e = copy.deepcopy(alt) if alt else leerer_eintrag(zeit)
    fehler = _felder_uebernehmen(e, d) or _pruefen(e)
    if fehler:
        return {"ok": False, "fehler": fehler}
    if quelle:
        e["quelle"] = {"art": quelle.get("art") if quelle.get("art") in QUELLEN else "hand",
                       "key": txt(quelle.get("key"), 100), "gruppe": txt(quelle.get("gruppe"), 80),
                       "dok": txt(quelle.get("dok"), 40)}
    for b in belege or []:
        s = beleg_sauber({**b, "zeit": b.get("zeit") or zeit})
        if s and all(x["paperless_id"] != s["paperless_id"] for x in e["belege"]):
            e["belege"].append(s)
    e["belege"] = e["belege"][:MAX_BELEGE]
    e["geaendert"] = zeit
    if alt is None:
        e["id"] = neue_id(sp["eintraege"])
        e["angelegt"] = zeit
    sp["eintraege"][e["id"]] = e
    b = berechnen(e, (zu_datum(zeit) or date.today()), sp["einstellungen"]["bald_tage"])
    bis = f" – Garantie bis {de_datum(b['ende'])}" if b["ende"] else " – Garantieende noch offen"
    return {"ok": True, "id": e["id"], "text": f"{'Gespeichert' if alt else 'Eingetragen'}: „{e['artikel']}“{bis}."}


def eintrag_aktion(sp: dict[str, Any], eid: str, aktion: str, zeit: str) -> dict[str, Any]:
    """Archivieren (Gerät nicht mehr da), zurückholen oder löschen."""
    e = sp["eintraege"].get(eid)
    if e is None:
        return {"ok": False, "fehler": "Den Eintrag gibt es nicht mehr."}
    if aktion == "archivieren":
        e["archiviert"] = zeit
        e["geaendert"] = zeit
        sp["gesehen"].pop(eid, None)
        sp["erwartet"].pop(eid, None)
        return {"ok": True, "text": f"„{e['artikel']}“ ist im Archiv."}
    if aktion == "zurueckholen":
        e["archiviert"] = None
        e["geaendert"] = zeit
        return {"ok": True, "text": f"„{e['artikel']}“ ist wieder in der Liste."}
    if aktion == "loeschen":
        sp["eintraege"].pop(eid, None)
        sp["gesehen"].pop(eid, None)
        sp["erwartet"].pop(eid, None)
        key = (e.get("quelle") or {}).get("key")
        if key:  # ein gelöschter Eintrag aus einem Vorschlag kommt nicht als Vorschlag zurück
            sp["verworfen"][key] = _verworfen_sauber({
                "zeit": zeit, "titel": e["artikel"], "datum": e["kaufdatum"], "betrag": e["kaufpreis"],
                "haendler": e["haendler"], "quelle": e["quelle"]["art"], "geloescht": True})
        return {"ok": True, "text": f"„{e['artikel']}“ gelöscht."}
    return {"ok": False, "fehler": f"Unbekannte Aktion „{aktion}“."}


def beleg_setzen(sp: dict[str, Any], d: dict[str, Any], zeit: str) -> dict[str, Any]:
    """Beleg (Dokument in Paperless) zuordnen, entfernen, zum Haupt-Beleg machen – oder einen Upload erwarten."""
    eid = txt(d.get("id"), 20)
    e = sp["eintraege"].get(eid)
    if e is None:
        return {"ok": False, "fehler": "Den Eintrag gibt es nicht mehr."}
    aktion = txt(d.get("aktion"), 20) or "dazu"
    if aktion == "erwarten":
        sp["erwartet"][eid] = {"seit": zeit, "kandidaten": []}
        return {"ok": True, "text": "Nach dem Hochladen ordnet die Liste den neuen Beleg diesem Eintrag zu."}
    if aktion == "nicht_erwarten":
        sp["erwartet"].pop(eid, None)
        return {"ok": True, "text": "Es wird kein Beleg mehr erwartet."}
    pid = ganz_sauber(d.get("paperless_id"), 1, 10**12)
    if pid is None:
        return {"ok": False, "fehler": "Welches Dokument? (Kennung aus Paperless fehlt)"}
    vorhanden = next((b for b in e["belege"] if b["paperless_id"] == pid), None)
    if aktion == "dazu":
        if vorhanden is None and len(e["belege"]) >= MAX_BELEGE:
            return {"ok": False, "fehler": f"Höchstens {MAX_BELEGE} Belege je Eintrag."}
        neu = beleg_sauber({"paperless_id": pid, "titel": d.get("titel"), "datum": d.get("datum"), "typ": d.get("typ"),
                            "korrespondent": d.get("korrespondent"), "von": d.get("von") or "hand", "zeit": zeit})
        if vorhanden is not None:
            e["belege"].remove(vorhanden)
            neu = {**vorhanden, **{k: v for k, v in neu.items() if v}}
        if d.get("haupt", True):
            e["belege"].insert(0, neu)
        else:
            e["belege"].append(neu)
        if pid in e["beleg_nicht"]:
            e["beleg_nicht"].remove(pid)
        sp["erwartet"].pop(eid, None)
        e["geaendert"] = zeit
        return {"ok": True, "text": f"Beleg zugeordnet: {neu['titel'] or f'Dokument {pid}'}."}
    if vorhanden is None:
        return {"ok": False, "fehler": "Dieser Beleg gehört nicht (mehr) zum Eintrag."}
    if aktion == "weg":
        e["belege"].remove(vorhanden)
        if pid not in e["beleg_nicht"]:
            e["beleg_nicht"].append(pid)  # nicht noch einmal von selbst zuordnen
        e["geaendert"] = zeit
        return {"ok": True, "text": "Beleg entfernt (in Paperless bleibt er)."}
    if aktion == "haupt":
        e["belege"].remove(vorhanden)
        e["belege"].insert(0, vorhanden)
        e["geaendert"] = zeit
        return {"ok": True, "text": "Ist jetzt der erste Beleg."}
    return {"ok": False, "fehler": f"Unbekannte Aktion „{aktion}“."}


def einstellungen_setzen(sp: dict[str, Any], d: dict[str, Any]) -> dict[str, Any]:
    neu = {**sp["einstellungen"]}
    for k in ("nur_admins", "vorschlaege", "erinnern"):
        if k in d:
            neu[k] = bool(d[k])
    if "bald_tage" in d:
        x = ganz_sauber(d["bald_tage"], 1, 730)
        if x is None:
            return {"ok": False, "fehler": "„Läuft bald ab“: bitte Tage von 1 bis 730."}
        neu["bald_tage"] = x
    if "standard_monate" in d:
        x = ganz_sauber(d["standard_monate"], 1, MAX_MONATE)
        if x is None:
            return {"ok": False, "fehler": "Garantiedauer der Vorschläge: bitte ganze Monate."}
        neu["standard_monate"] = x
    if "min_preis" in d:
        x = 0.0 if leer(d["min_preis"]) else zahl_sauber(d["min_preis"])
        if x is None or x < 0 or x > 1_000_000:
            return {"ok": False, "fehler": "Mindestpreis: bitte einen Betrag eintragen."}
        neu["min_preis"] = round(x, 2)
    if "gruppen_aus" in d:
        neu["gruppen_aus"] = _namen_liste(d["gruppen_aus"])
    if "kategorien" in d:
        neu["kategorien"] = _namen_liste(d["kategorien"], 40)
    sp["einstellungen"] = einstellungen_sauber(neu)
    return {"ok": True, "text": "Gespeichert."}


# ---------------------------------------------------------------- Stand je Eintrag

_AMAZON = re.compile(r"^\d{3}-\d{7}-\d{7}$")


def _links(e: dict[str, Any]) -> list[dict[str, str]]:
    o = e.get("bestellnummer") or ""
    if _AMAZON.fullmatch(o) and ("amazon" in (e.get("haendler") or "").lower() or not e.get("haendler")):
        return [{"text": "Bestellung bei Amazon (Rechnung)", "icon": "mdi:open-in-new",
                 "url": f"https://www.amazon.de/gp/your-account/order-details?orderID={o}"}]
    return []


def berechnen(e: dict[str, Any], heute: date, bald_tage: int = BALD_TAGE) -> dict[str, Any]:
    """Eintrag mit Garantieende, Dauer, Stand (aktiv | bald | abgelaufen | offen | archiviert), Rest und Fortschritt."""
    beginn = e.get("start") or e.get("kaufdatum")
    b_tag = zu_datum(beginn)
    ende_tag: date | None = None
    von = ""
    if e.get("ende_hand"):
        ende_tag, von = zu_datum(e["ende_hand"]), "hand"
    elif b_tag and e.get("dauer_monate"):
        ende_tag, von = monate_plus(b_tag, e["dauer_monate"]), "dauer"
    dauer = e.get("dauer_monate") if von != "hand" else (monate_zwischen(b_tag, ende_tag) if b_tag and ende_tag
                                                           else None)
    rest = (ende_tag - heute).days if ende_tag else None
    if e.get("archiviert"):
        status = "archiviert"
    elif ende_tag is None:
        status = "offen"
    elif rest < 0:
        status = "abgelaufen"
    elif rest <= bald_tage:
        status = "bald"
    else:
        status = "aktiv"
    fortschritt = None
    if b_tag and ende_tag and ende_tag > b_tag:
        fortschritt = round(min(1.0, max(0.0, (heute - b_tag).days / (ende_tag - b_tag).days)), 4)
    return {
        **copy.deepcopy(e), "beginn": b_tag.isoformat() if b_tag else None,
        "ende": ende_tag.isoformat() if ende_tag else None, "ende_von": von, "dauer_wirksam": dauer,
        "dauer_text": dauer_text(dauer), "status": status, "rest_tage": rest, "rest_text": rest_text(heute, ende_tag),
        "fortschritt": fortschritt, "links": _links(e), "art_text": ARTEN.get(e.get("art") or "", ""),
        "quelle_text": QUELLEN.get((e.get("quelle") or {}).get("art") or "hand", ""),
    }


_REIHE = {"bald": 0, "aktiv": 1, "offen": 2, "abgelaufen": 3, "archiviert": 4}


def _sortier_schluessel(x: dict[str, Any]) -> tuple[Any, ...]:
    st = x["status"]
    if st in ("bald", "aktiv"):
        return (_REIHE[st], x["ende"] or "", x["artikel"].lower())
    if st == "abgelaufen":  # zuletzt abgelaufen zuerst
        return (_REIHE[st], "".join(chr(0x10FFFF - ord(c)) for c in (x["ende"] or "")), x["artikel"].lower())
    return (_REIHE[st], "".join(chr(0x10FFFF - ord(c)) for c in (x.get("angelegt") or "")), x["artikel"].lower())


# ---------------------------------------------------------------- Ähnlichkeit

_FUELL = {"und", "mit", "der", "die", "das", "für", "fuer", "von", "aus", "inkl", "set", "stück", "stueck", "neu",
          "gmbh", "co", "kg", "ag", "online", "shop", "store", "de", "eu", "markt", "the", "for", "and", "with"}


def woerter(text: Any) -> set[str]:
    t = str(text or "").lower().replace("ß", "ss")
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue")):
        t = t.replace(a, b)
    return {w for w in re.findall(r"[a-z0-9]{3,}", t) if w not in _FUELL}


def aehnlich(a: Any, b: Any) -> float:
    wa, wb = woerter(a), woerter(b)
    if not wa or not wb:
        return 0.0
    return len(wa & wb) / len(wa | wb)


# ---------------------------------------------------------------- Vorschläge

def _gesetzt(wert: Any) -> bool:
    return wert is True or (isinstance(wert, str) and bool(wert.strip()) and wert.strip().lower() not in ("false", "0"))


def _schon_da(v: dict[str, Any], eintraege: list[dict[str, Any]]) -> bool:
    """Steht derselbe Kauf schon in der Liste (aus dem Vorschlag oder von Hand eingetragen)?
    Ein Eintrag aus einer anderen Zeile derselben Quelle (z. B. ein zweiter Artikel derselben Bestellung oder
    desselben Kassenzettels) ist ein anderer Kauf, auch bei gleichem Preis oder ähnlichem Namen – außer die Zeile
    ist wörtlich gleich (z. B. zwei Mails zur selben Bestellung)."""
    vd = zu_datum(v["kaufdatum"])
    for e in eintraege:
        q = e.get("quelle") or {}
        if q.get("key") == v["key"]:
            return True
        ed = zu_datum(e.get("kaufdatum"))
        if not vd or not ed or abs((vd - ed).days) > 5:
            continue
        gleicher_preis = e.get("kaufpreis") is not None and v["kaufpreis"] is not None and (
            abs(e["kaufpreis"] - v["kaufpreis"]) < 0.01 or abs(e["kaufpreis"] - v["einzelpreis"]) < 0.01)
        nah = aehnlich(e["artikel"], v["artikel"])
        if q.get("key") and q.get("art") == v["quelle"]:
            if vd == ed and e.get("kaufpreis") is not None and abs(e["kaufpreis"] - v["kaufpreis"]) < 0.01 \
                    and nah >= 0.8:
                return True
            continue
        if (gleicher_preis and nah >= 0.2) or nah >= 0.5:
            return True
        if v.get("paperless_id") and any(b["paperless_id"] == v["paperless_id"] for b in e.get("belege") or []) \
                and aehnlich(e["artikel"], v["artikel"]) >= 0.3:
            return True
    return False


def _vorschlag(key: str, quelle: str, artikel: str, menge: int, preis: float, datum: str, haendler: str,
               standard: int, heute: date, **mehr: Any) -> dict[str, Any] | None:
    ende = monate_plus(date.fromisoformat(datum), standard)
    if ende < heute:  # gesetzliche Frist schon vorbei – kein Vorschlag mehr
        return None
    return {"key": key, "quelle": quelle, "artikel": artikel, "menge": menge, "kaufpreis": round(preis, 2),
            "einzelpreis": round(preis / menge, 2), "kaufdatum": datum, "haendler": haendler,
            "dauer_monate": standard, "art": ART_VORSCHLAG, "ende": ende.isoformat(),
            "bestellnummer": mehr.get("bestellnummer") or "", "person": mehr.get("person") or "",
            "gruppe": mehr.get("gruppe") or "", "paperless_id": mehr.get("paperless_id"), "dok": mehr.get("dok") or "",
            "links": _links({"bestellnummer": mehr.get("bestellnummer") or "", "haendler": haendler})}


def vorschlaege_bilden(sp: dict[str, Any], bestellungen: list[dict[str, Any]], kassenzettel: list[dict[str, Any]],
                       heute: date, kategorie_namen: dict[str, str] | None = None) -> list[dict[str, Any]]:
    """Käufe, die vermutlich Garantie haben und noch nicht in der Liste stehen: Bestellungen (peBs Bestellliste) und
    Positionen von Kassenzetteln (peBs Assistent) – ab dem Mindestpreis je Stück, ohne die abgewählten Warengruppen
    bzw. nur aus den gewählten Kategorien, solange die gesetzliche Frist ab Kaufdatum noch läuft."""
    e = sp["einstellungen"]
    if not e["vorschlaege"]:
        return []
    namen = {**KATEGORIE_NAMEN, **(kategorie_namen or {})}
    aus_gruppen = {g.casefold() for g in e["gruppen_aus"]}
    kategorien = set(e["kategorien"])
    standard = e["standard_monate"]
    mini = e["min_preis"]
    eintraege = list(sp["eintraege"].values())
    verworfen = sp["verworfen"]
    gesehen: set[tuple[str, str, int]] = set()
    aus: list[dict[str, Any]] = []

    def dazu(v: dict[str, Any] | None) -> None:
        if v is None or v["key"] in verworfen or _schon_da(v, eintraege):
            return
        zeichen = (v["kaufdatum"], " ".join(sorted(woerter(v["artikel"]))), int(round(v["kaufpreis"] * 100)))
        if zeichen in gesehen:  # dieselbe Zeile doppelt (z. B. zwei Mails zur selben Bestellung)
            return
        gesehen.add(zeichen)
        aus.append(v)

    for z in bestellungen or []:
        if not isinstance(z, dict):
            continue
        if any(_gesetzt(z.get(f)) for f in ("x", "r")):  # storniert, zurückgesendet
            continue
        preis = zahl_sauber(z.get("p"))
        if _gesetzt(z.get("e")):  # erstattet – ganz oder fast ganz
            rest = zahl_sauber(z.get("eb"))
            if rest is None or preis is None or rest >= preis - 0.01:
                continue
        gruppe = txt(z.get("g"), 80)
        bestellnr = txt(z.get("o"), 80)
        artikel = txt(z.get("a"), MAX_TEXT)
        datum = datum_sauber(z.get("d"))
        menge = ganz_sauber(z.get("q"), 1, MAX_MENGE) or 1
        if (not artikel or not datum or preis is None or gruppe.casefold() in aus_gruppen
                or bestellnr.lower().startswith(("abo", "vertrag")) or preis / menge < mini or preis <= 0):
            continue
        kennung = z.get("i")
        key = f"b{kennung}" if kennung not in _LEER else f"b:{bestellnr}:{'-'.join(sorted(woerter(artikel)))}"[:100]
        person = txt(z.get("w"), 60)
        dazu(_vorschlag(key, "bestellung", artikel, menge, preis, datum, txt(z.get("s"), 100), standard, heute,
                        bestellnummer=bestellnr, person="" if person.lower() == "familie" else person, gruppe=gruppe))

    for dok in kassenzettel or []:
        if not isinstance(dok, dict) or not isinstance(dok.get("einkauf"), dict):
            continue
        ek = dok["einkauf"]
        datum = datum_sauber(ek.get("datum")) or datum_sauber(dok.get("datum"))
        if not datum:
            continue
        haendler = txt(ek.get("haendler"), 80)
        filiale = txt(ek.get("filiale"), 40)
        pid = ganz_sauber(dok.get("paperless_id"), 1, 10**12)
        dok_id = txt(dok.get("id"), 40)
        for nr, p in enumerate(ek.get("positionen") or []):
            if not isinstance(p, dict) or (p.get("typ") or "ware") != "ware" or p.get("kategorie") not in kategorien:
                continue
            preis = zahl_sauber(p.get("preis"))
            stueck = p.get("einheit") in (None, "", "stk")
            menge = (ganz_sauber(p.get("menge"), 1, MAX_MENGE) or 1) if stueck else 1
            artikel = txt(p.get("name") or p.get("text"), MAX_TEXT)
            if preis is None or preis <= 0 or not artikel or preis / menge < mini:
                continue
            key = f"k{pid or dok_id}:{nr}:{int(round(preis * 100))}"[:100]
            person = txt(p.get("fuer") or dok.get("person"), 60)
            dazu(_vorschlag(key, "kassenzettel", artikel, menge, preis, datum,
                            f"{haendler} {filiale}".strip() if filiale and filiale.lower() not in haendler.lower()
                            else haendler, standard, heute, person=person,
                            gruppe=namen.get(p.get("kategorie") or "", p.get("kategorie") or ""),
                            paperless_id=pid, dok=dok_id))
    aus.sort(key=lambda v: (v["kaufdatum"], v["artikel"].lower()), reverse=True)
    return aus


def vorschlag_eintragen(sp: dict[str, Any], v: dict[str, Any], werte: dict[str, Any], zeit: str) -> dict[str, Any]:
    """Vorschlag als Eintrag übernehmen – die Werte aus dem Formular (falls geändert) gehen vor."""
    daten = {k: v[k] for k in ("artikel", "menge", "kaufpreis", "kaufdatum", "haendler", "bestellnummer", "person",
                               "art", "dauer_monate")}
    erlaubt = ("artikel", "menge", "kaufpreis", "kaufdatum", "haendler", "start", "dauer_monate", "ende", "art",
               "person", "seriennummer", "bestellnummer", "notiz")
    daten.update({k: w for k, w in (werte or {}).items() if k in erlaubt})
    belege = [{"paperless_id": v["paperless_id"], "titel": f"Kassenzettel {v['haendler']}".strip(),
               "datum": v["kaufdatum"], "typ": "Kassenzettel", "von": "vorschlag"}] if v.get("paperless_id") else []
    return eintrag_setzen(sp, daten, zeit, quelle={"art": v["quelle"], "key": v["key"], "gruppe": v["gruppe"],
                                                   "dok": v.get("dok") or ""}, belege=belege)


def vorschlag_verwerfen(sp: dict[str, Any], v: dict[str, Any], zeit: str) -> dict[str, Any]:
    sp["verworfen"][v["key"]] = _verworfen_sauber({
        "zeit": zeit, "titel": v["artikel"], "datum": v["kaufdatum"], "betrag": v["kaufpreis"],
        "haendler": v["haendler"], "quelle": v["quelle"]})
    return {"ok": True, "text": f"Keine Garantie für „{v['artikel']}“ – der Vorschlag kommt nicht wieder."}


# ---------------------------------------------------------------- Zu entscheiden (peBs Assistent)

def _vorschlag_felder(v: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        {"key": "artikel", "name": "Gerät / Artikel", "typ": "text", "pflicht": True, "wert": v["artikel"]},
        {"key": "kaufpreis", "name": "Kaufpreis", "typ": "zahl", "einheit": "€", "schritt": 0.01, "min": 0,
         "wert": v["kaufpreis"]},
        {"key": "kaufdatum", "name": "Kaufdatum", "typ": "datum", "pflicht": True, "wert": v["kaufdatum"]},
        {"key": "haendler", "name": "Gekauft bei", "typ": "text", "wert": v["haendler"]},
        {"key": "dauer_monate", "name": "Garantiedauer", "typ": "zahl", "einheit": "Monate", "schritt": 1, "min": 1,
         "max": MAX_MONATE, "wert": v["dauer_monate"],
         "hinweis": "Gesetzliche Gewährleistung: 24 Monate. Steht auf der Packung oder Rechnung eine längere Garantie, "
                    "hier die Monate eintragen."},
        {"key": "art", "name": "Art", "typ": "auswahl", "wert": v["art"],
         "optionen": [{"wert": k, "name": n} for k, n in ARTEN.items()]},
        {"key": "ende", "name": "Garantieende (leer = aus Kaufdatum und Dauer)", "typ": "datum", "wert": ""},
        {"key": "seriennummer", "name": "Seriennummer (optional)", "typ": "text", "wert": ""},
    ]


def _vorschlag_eintrag(v: dict[str, Any]) -> dict[str, Any]:
    teile = [v["haendler"], v["gruppe"], f"Bestellung {v['bestellnummer']}" if v["bestellnummer"] else "",
             f"für {v['person']}" if v["person"] else ""]
    menge = f" ({v['menge']}×)" if v["menge"] > 1 else ""
    return {
        "id": v["key"], "datum": v["kaufdatum"], "titel": f"{v['artikel']}{menge}",
        "unter": " · ".join(t for t in teile if t), "betrag": v["kaufpreis"],
        "hinweis": f"Vorschlag: {ARTEN[v['art']]} {dauer_text(v['dauer_monate'])} ab Kaufdatum – bis "
                   f"{de_datum(v['ende'])}.",
        **({"paperless_id": v["paperless_id"]} if v.get("paperless_id") else {}),
        "felder": _vorschlag_felder(v),
        "aktionen": [
            {"key": "eintragen", "name": "Eintragen", "icon": "mdi:shield-plus-outline", "haupt": True},
            {"key": "aendern", "name": "Ändern", "icon": "mdi:pencil-outline", "formular": True},
            {"key": "keine", "name": "Keine Garantie", "icon": "mdi:close-circle-outline"},
        ],
    }


def _verworfen_eintrag(key: str, w: dict[str, Any]) -> dict[str, Any]:
    wann = de_datum(w.get("zeit"))
    grund = "Eintrag gelöscht" if w.get("geloescht") else "Keine Garantie"
    return {"id": key, "datum": w.get("datum") or "", "titel": w.get("titel") or key,
            "unter": " · ".join(t for t in (w.get("haendler"), QUELLEN.get(w.get("quelle") or "", "")) if t),
            "betrag": w.get("betrag"), "hinweis": f"{grund}{f' (am {wann})' if wann else ''}.",
            "aktionen": [{"key": "wieder", "name": "Wieder vorschlagen", "icon": "mdi:restore"}]}


def _bald_eintrag(x: dict[str, Any], gesehen: bool = False) -> dict[str, Any]:
    teile = [x["haendler"], f"gekauft {de_datum(x['kaufdatum'])}" if x.get("kaufdatum") else "", x["art_text"]]
    eintrag: dict[str, Any] = {
        "id": x["id"], "datum": x["ende"], "titel": x["artikel"] + (f" ({x['menge']}×)" if x["menge"] > 1 else ""),
        "unter": " · ".join(t for t in teile if t), "betrag": x.get("kaufpreis"),
        "hinweis": (f"Garantie endet am {de_datum(x['ende'])} ({x['rest_text']}). Funktioniert alles? Mängel vor dem "
                    "Ende melden – beim Händler (Gewährleistung) bzw. beim Hersteller (Garantie), mit dem Beleg."
                    + ("" if x["belege"] else " Ein Beleg fehlt noch.")),
    }
    if x["belege"]:
        eintrag["paperless_id"] = x["belege"][0]["paperless_id"]
    if gesehen:
        von = "Von Claude als" if x.get("gesehen_von") == "claude" else "Als"
        eintrag["hinweis"] = f"{von} „Alles in Ordnung“ markiert – Garantie bis {de_datum(x['ende'])}."
        eintrag["aktionen"] = [{"key": "wieder", "name": "Wieder anzeigen", "icon": "mdi:restore"}]
        return eintrag
    eintrag["felder"] = [{"key": "notiz", "name": "Was ist kaputt bzw. was wurde gemeldet?", "typ": "text",
                          "pflicht": True, "wert": ""}]
    eintrag["aktionen"] = [
        {"key": "ok", "name": "Alles in Ordnung", "icon": "mdi:check", "haupt": True},
        {"key": "fall", "name": "Garantiefall", "icon": "mdi:tools", "formular": True},
        {"key": "archivieren", "name": "Gerät nicht mehr da", "icon": "mdi:archive-outline"},
    ]
    return eintrag


def entscheidungen(sp: dict[str, Any], liste: list[dict[str, Any]], vorschlaege: list[dict[str, Any]],
                   heute: date) -> list[dict[str, Any]]:
    e = sp["einstellungen"]
    gruppen: list[dict[str, Any]] = []
    if e["vorschlaege"]:
        weg = sorted(sp["verworfen"].items(), key=lambda kv: kv[1].get("zeit") or "", reverse=True)
        grenze = (heute - timedelta(days=int(e["standard_monate"] * 30.5))).isoformat()
        gruppen.append({
            "key": "vorschlaege", "titel": "Garantie eintragen?", "icon": "mdi:shield-plus-outline",
            "text": (f"Käufe aus peBs Bestellliste und von Kassenzetteln ab {eur(e['min_preis'])} je Stück, die "
                     "vermutlich Garantie haben und noch nicht in der Garantieablaufliste stehen.\n"
                     "„Eintragen“ übernimmt sie mit der gesetzlichen Gewährleistung "
                     f"({dauer_text(e['standard_monate'])} ab Kaufdatum). Hat der Hersteller eine längere Garantie, "
                     "unter „Ändern“ die Monate eintragen. "
                     "„Keine Garantie“ blendet den Vorschlag aus – unter „Verworfen“ lässt er sich zurückholen.\n"
                     "Welche Warengruppen, Kategorien und welcher Mindestpreis zählen, steht im Zahnrad der "
                     "Garantieablaufliste."),
            "leer": "Keine neuen Käufe mit Garantie.",
            "eintraege": [_vorschlag_eintrag(v) for v in vorschlaege],
            "verworfen": [_verworfen_eintrag(k, w) for k, w in weg if not w.get("datum") or w["datum"] >= grenze][:100],
        })
    if e["erinnern"]:
        bald = [x for x in liste if x["status"] == "bald"]
        offen = [x for x in bald if (sp["gesehen"].get(x["id"]) or {}).get("ende") != x["ende"]]
        gesehen = [x for x in bald if x not in offen]
        gruppen.append({
            "key": "bald", "titel": "Garantie läuft bald ab", "icon": "mdi:shield-alert-outline",
            "text": (f"Garantien, die in den nächsten {e['bald_tage']} Tagen enden. Jetzt ist die Zeit, das Gerät zu "
                     "prüfen und Mängel zu melden – danach muss man den Fehler oft selbst bezahlen.\n"
                     "„Alles in Ordnung“ nimmt den Hinweis weg. „Garantiefall“ notiert, was gemeldet wurde (steht dann "
                     "am Eintrag). „Gerät nicht mehr da“ legt den Eintrag ins Archiv."),
            "leer": "Keine Garantie läuft bald ab.",
            "eintraege": [_bald_eintrag(x) for x in sorted(offen, key=lambda x: x["ende"])],
            "verworfen": [_bald_eintrag(x, True) for x in sorted(gesehen, key=lambda x: x["ende"])],
        })
    return gruppen


def entscheiden(sp: dict[str, Any], erg: dict[str, Any], gruppe: str, eid: str, aktion: str, werte: Any, zeit: str
                ) -> dict[str, Any]:
    """Antwort aus dem peBs Assistenten (oder aus der Karte) – {ok, text} bzw. {ok: False, fehler}."""
    werte = werte if isinstance(werte, dict) else {}
    if gruppe == "vorschlaege":
        if aktion == "wieder":
            if sp["verworfen"].pop(eid, None) is None:
                return {"ok": False, "fehler": "Diesen verworfenen Vorschlag gibt es nicht mehr."}
            return {"ok": True, "text": "Wird wieder vorgeschlagen (sofern die Frist noch läuft)."}
        if any((x.get("quelle") or {}).get("key") == eid for x in sp["eintraege"].values()):
            return {"ok": False, "fehler": "Steht schon in der Garantieablaufliste."}
        if eid in sp["verworfen"]:
            return {"ok": False, "fehler": "Dieser Vorschlag ist schon verworfen."}
        v = next((x for x in erg.get("vorschlaege") or [] if x["key"] == eid), None)
        if v is None:
            return {"ok": False, "fehler": "Den Vorschlag gibt es nicht mehr – vielleicht schon eingetragen."}
        if aktion in ("eintragen", "aendern"):
            return vorschlag_eintragen(sp, v, werte if aktion == "aendern" else {}, zeit)
        if aktion == "keine":
            return vorschlag_verwerfen(sp, v, zeit)
        return {"ok": False, "fehler": f"Unbekannte Aktion „{aktion}“."}
    if gruppe == "bald":
        x = next((y for y in erg.get("eintraege") or [] if y["id"] == eid), None)
        e = sp["eintraege"].get(eid)
        if x is None or e is None:
            return {"ok": False, "fehler": "Den Eintrag gibt es nicht mehr."}
        if aktion == "wieder":
            sp["gesehen"].pop(eid, None)
            return {"ok": True, "text": "Der Hinweis steht wieder unter „Zu entscheiden“."}
        if aktion == "ok":
            sp["gesehen"][eid] = {"ende": x["ende"] or "", "zeit": zeit}
            return {"ok": True, "text": f"Alles in Ordnung mit „{e['artikel']}“ – Garantie bis {de_datum(x['ende'])}."}
        if aktion == "fall":
            notiz = mehrzeilig(werte.get("notiz"), 600)
            if not notiz:
                return {"ok": False, "fehler": "Bitte kurz eintragen, was kaputt ist bzw. gemeldet wurde."}
            e["fall"] = {"datum": zeit[:10], "notiz": notiz}
            e["geaendert"] = zeit
            sp["gesehen"][eid] = {"ende": x["ende"] or "", "zeit": zeit}
            return {"ok": True, "text": f"Garantiefall bei „{e['artikel']}“ notiert."}
        if aktion == "archivieren":
            return eintrag_aktion(sp, eid, "archivieren", zeit)
        return {"ok": False, "fehler": f"Unbekannte Aktion „{aktion}“."}
    return {"ok": False, "fehler": f"Unbekannte Gruppe „{gruppe}“."}


def claude_abhaken(sp: dict[str, Any], erg: dict[str, Any], ziel: str, auftrag: str, rueckgaengig: bool,
                   ziele: list[str], zeit: str) -> dict[str, Any]:
    """Dienst ``eintrag_erledigt`` (ab 2.2.0, ruft der peBs Assistent auf): Claude hakt den Hinweis „Garantie läuft bald
    ab“ eines Eintrags ab („Alles in Ordnung“), weil du in der Rückfrage („Claude fragen“) gesagt hast, dass alles in
    Ordnung ist. Andere Einträge haben nichts abzuhaken. rueckgaengig: die damals abgehakten (ziele) wieder zeigen –
    nur, solange sie noch so stehen. {ok, text, ziele} – geaendert: True, wenn etwas geändert wurde."""
    if not ziel.startswith("garantie:"):
        return {"ok": False, "ziele": [], "text": "Diesen Eintrag gibt es in der Garantieablaufliste nicht zum Abhaken."}
    eid = ziel.split(":", 1)[1]
    e = sp["eintraege"].get(eid)
    artikel = (e or {}).get("artikel") or "Garantie"
    if rueckgaengig:
        zurueck = []
        for z in dict.fromkeys(ziele or [ziel]):
            k = str(z).split(":", 1)[1] if str(z).startswith("garantie:") else ""
            g = sp["gesehen"].get(k) or {}
            if g.get("von") == "claude" and (not auftrag or g.get("auftrag") == auftrag):
                sp["gesehen"].pop(k, None)
                zurueck.append(z)
        if not zurueck:
            return {"ok": False, "ziele": [],
                    "text": f"„{artikel}“ wurde inzwischen von Hand geändert – nichts zurückgenommen."}
        return {"ok": True, "ziele": zurueck, "geaendert": True,
                "text": f"Der Hinweis zu „{artikel}“ steht wieder unter „Zu entscheiden“."}
    x = next((y for y in erg.get("eintraege") or [] if y["id"] == eid), None)
    if x is None or e is None:
        return {"ok": False, "ziele": [], "text": "Den Eintrag gibt es nicht mehr."}
    if x["status"] != "bald":
        return {"ok": False, "ziele": [], "text": f"Zu „{artikel}“ ist kein Hinweis offen – nichts abzuhaken."}
    if x.get("gesehen"):
        return {"ok": True, "ziele": [], "text": f"„{artikel}“ war schon als „Alles in Ordnung“ markiert."}
    sp["gesehen"][eid] = {"ende": x["ende"] or "", "zeit": zeit, "von": "claude", "auftrag": auftrag[:40]}
    return {"ok": True, "ziele": [ziel], "geaendert": True,
            "text": f"Alles in Ordnung mit „{artikel}“ – Garantie bis {de_datum(x['ende'])}."}


# ---------------------------------------------------------------- Auswerten

def auswerten(sp: dict[str, Any], bestellungen: list[dict[str, Any]], kassenzettel: list[dict[str, Any]], heute: date,
              kategorie_namen: dict[str, str] | None = None) -> dict[str, Any]:
    e = sp["einstellungen"]
    liste = sorted((berechnen(x, heute, e["bald_tage"]) for x in sp["eintraege"].values()), key=_sortier_schluessel)
    for x in liste:
        g = sp["gesehen"].get(x["id"])
        x["gesehen"] = bool(g and g.get("ende") == x["ende"])
        x["gesehen_von"] = g.get("von") or "" if x["gesehen"] else ""  # ab 2.2.0: „claude“ = von Claude abgehakt
        w = sp["erwartet"].get(x["id"])
        x["erwartet"] = {"seit": w["seit"], "kandidaten": w["kandidaten"]} if w else None
    zaehler = {k: 0 for k in ("aktiv", "bald", "abgelaufen", "offen", "archiviert", "ohne_beleg", "gesamt",
                              "erwartet")}
    wert = 0.0
    for x in liste:
        zaehler[x["status"]] += 1
        if x["status"] != "archiviert":
            zaehler["gesamt"] += 1
            if not x["belege"] and x["status"] != "abgelaufen":
                zaehler["ohne_beleg"] += 1
        if x["status"] in ("aktiv", "bald") and x.get("kaufpreis"):
            wert += x["kaufpreis"]
        if x["erwartet"]:
            zaehler["erwartet"] += 1
    zaehler["aktiv"] += zaehler["bald"]  # „aktiv“ zählt alle laufenden, „bald“ ist ein Teil davon
    vorschlaege = vorschlaege_bilden(sp, bestellungen, kassenzettel, heute, kategorie_namen)
    zaehler["vorschlaege"] = len(vorschlaege)
    zaehler["verworfen"] = len(sp["verworfen"])
    namen = {**KATEGORIE_NAMEN, **(kategorie_namen or {})}
    gruppen: dict[str, int] = {}
    for z in bestellungen or []:
        if isinstance(z, dict) and txt(z.get("g"), 80):
            gruppen[txt(z.get("g"), 80)] = gruppen.get(txt(z.get("g"), 80), 0) + 1
    for g in e["gruppen_aus"]:
        gruppen.setdefault(g, 0)
    aus_gruppen = {g.casefold() for g in e["gruppen_aus"]}
    laufend = [x for x in liste if x["status"] in ("aktiv", "bald")]
    return {
        "eintraege": liste,
        "zaehler": {**zaehler, "wert_aktiv": round(wert, 2)},
        "vorschlaege": vorschlaege,
        "entscheidungen": entscheidungen(sp, liste, vorschlaege, heute),
        "naechste": [{"id": x["id"], "artikel": x["artikel"], "ende": x["ende"], "rest_tage": x["rest_tage"]}
                     for x in sorted(laufend, key=lambda x: x["ende"])[:5]],
        "gruppen": [{"name": g, "anzahl": n, "aus": g.casefold() in aus_gruppen}
                    for g, n in sorted(gruppen.items(), key=lambda kv: kv[0].casefold())],
        "kategorien": [{"id": k, "name": n, "an": k in e["kategorien"]} for k, n in namen.items() if k != "pfand"],
    }


# ---------------------------------------------------------------- Belege in Paperless

def betrag_schreibweisen(betrag: Any) -> list[str]:
    """129.99 → „129,99“, „129.99“; 1299 → „1.299,00“, „1299,00“, „1,299.00“, „1299.00“ (so steht es auf Belegen)."""
    x = zahl_sauber(betrag)
    if x is None or x <= 0:
        return []
    roh = f"{x:.2f}"
    ganz, cent = roh.split(".")
    tausend = f"{int(ganz):,}".replace(",", ".")
    aus = [f"{tausend},{cent}", f"{ganz},{cent}", f"{tausend.replace('.', ',')}.{cent}", f"{ganz}.{cent}"]
    return list(dict.fromkeys(aus))


_BELEG_TYP = re.compile(r"rechnung|kassen|quittung|beleg|\bbon\b|garantie|invoice|lieferschein|kaufvertrag",
                        re.IGNORECASE)


def treffer_bewerten(ziel: dict[str, Any], dokumente: list[dict[str, Any]],
                     belegt: dict[int, str] | None = None) -> list[dict[str, Any]]:
    """Gefundene Dokumente ordnen – Bestellnummer, Betrag, Händler, Datum und Art des Dokuments zählen; „warum“ sagt,
    was passt. ziel: Angaben des Eintrags (bestellnummer, kaufpreis, menge, kaufdatum, haendler, artikel). belegt:
    Dokumente, die schon zu einem anderen Eintrag gehören (Kennung → Artikel) – sie rücken nach hinten."""
    kauf = zu_datum(ziel.get("kaufdatum"))
    haendler = woerter(ziel.get("haendler")) - {"amazon"} if ziel.get("haendler") else set()
    if "amazon" in str(ziel.get("haendler") or "").lower():
        haendler = {"amazon"}
    artikel = woerter(ziel.get("artikel"))
    aus = []
    for d in dokumente:
        wege = set(d.get("gefunden") or [])
        punkte = 0
        warum: list[str] = []
        if "bestellnummer" in wege:
            punkte += 100
            warum.append("Bestellnummer steht drin")
        if "betrag" in wege:
            punkte += 40
            warum.append("Betrag steht drin")
        kopf = woerter(f"{d.get('titel') or ''} {d.get('korrespondent') or ''}")
        if haendler and haendler & kopf:
            punkte += 25
            warum.append("Händler passt")
        if artikel and len(artikel & woerter(d.get("titel"))) >= 1:
            punkte += 12
            warum.append("Artikel im Titel")
        if _BELEG_TYP.search(f"{d.get('typ') or ''} {d.get('titel') or ''}"):
            punkte += 10
        tag = zu_datum(d.get("datum"))
        if kauf and tag:
            abstand = (tag - kauf).days
            if -10 <= abstand <= 60:
                punkte += 20 - min(abs(abstand), 40) // 3
                richtung = "nach" if abstand > 0 else "vor"
                warum.append("Datum passt" if abs(abstand) <= 3 else f"{abs(abstand)} Tage {richtung} dem Kauf")
        if "neu" in wege and not warum:
            warum.append("gerade hinzugefügt")
        anders = (belegt or {}).get(d["paperless_id"])
        if anders:
            punkte -= 30
        aus.append({**d, "punkte": punkte, "warum": " · ".join(warum), **({"gehoert_zu": anders} if anders else {})})
    aus.sort(key=lambda d: (d["punkte"], d.get("hinzugefuegt") or "", d.get("datum") or ""), reverse=True)
    return aus


def verknuepft(sp: dict[str, Any], bestellnummer: Any = "") -> set[int]:
    """Paperless-Kennungen, die schon an einem Eintrag hängen. Mit Bestellnummer nur die an Einträgen einer anderen
    (oder keiner) Bestellung – eine Rechnung gilt für alle Artikel derselben Bestellung."""
    nr = txt(bestellnummer, 80).casefold()
    return {b["paperless_id"] for e in sp["eintraege"].values() for b in e["belege"]
            if not nr or txt(e.get("bestellnummer"), 80).casefold() != nr}


def _zeit(iso: Any) -> datetime | None:
    try:
        return datetime.fromisoformat(str(iso))
    except (TypeError, ValueError):
        return None


def erwartet_zuordnen(sp: dict[str, Any], neue: list[dict[str, Any]], zeit: str) -> list[str]:
    """Nach „Beleg hochladen“: neue Dokumente in Paperless (seit dem Tipp) dem wartenden Eintrag zuordnen – eins allein
    sofort, von mehreren nur ein klar passendes; sonst bleiben sie als Auswahl am Eintrag. Abgelaufenes Warten fällt
    weg. Antwort: Texte, was zugeordnet wurde."""
    jetzt = _zeit(zeit)
    erledigt: list[str] = []
    schon = verknuepft(sp)
    for eid in list(sp["erwartet"]):
        w = sp["erwartet"][eid]
        e = sp["eintraege"].get(eid)
        seit = _zeit(w.get("seit"))
        if e is None or seit is None or (jetzt and jetzt - seit > timedelta(hours=ERWARTET_STUNDEN)):
            sp["erwartet"].pop(eid, None)
            continue
        ab = seit - timedelta(seconds=ERWARTET_VORLAUF_S)
        docs = []
        for d in neue:
            t = _zeit(d.get("hinzugefuegt"))
            if t is None or d["paperless_id"] in schon or d["paperless_id"] in e["beleg_nicht"]:
                continue
            if t.tzinfo is None and ab.tzinfo is not None:
                t = t.replace(tzinfo=ab.tzinfo)
            if t >= ab:
                docs.append(d)
        if not docs:
            continue
        bewertet = treffer_bewerten(e, docs)
        wahl = None
        if len(bewertet) == 1:
            wahl = bewertet[0]
        elif bewertet[0]["punkte"] >= 20 and bewertet[0]["punkte"] - bewertet[1]["punkte"] >= 15:
            wahl = bewertet[0]
        if wahl is None:
            w["kandidaten"] = [d["paperless_id"] for d in bewertet[:10]]
            continue
        beleg_setzen(sp, {"id": eid, "aktion": "dazu", "von": "hochgeladen",
                          **{k: wahl.get(k) for k in ("paperless_id", "titel", "datum", "typ", "korrespondent")}}, zeit)
        schon.add(wahl["paperless_id"])
        erledigt.append(f"Beleg „{wahl.get('titel') or wahl['paperless_id']}“ → „{e['artikel']}“")
    return erledigt


def auto_beleg_waehlen(e: dict[str, Any], docs: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Beleg über die Bestellnummer: nur, wenn es eindeutig ist – ein Dokument, sonst genau eine Rechnung."""
    docs = [d for d in docs if d["paperless_id"] not in e["beleg_nicht"]]
    if len(docs) == 1:
        return docs[0]
    rechnungen = [d for d in docs if re.search(r"rechnung|invoice", f"{d.get('typ') or ''} {d.get('titel') or ''}",
                                               re.IGNORECASE)]
    return rechnungen[0] if len(rechnungen) == 1 else None


# ---------------------------------------------------------------- Diagnose

def diagnose(sp: dict[str, Any], erg: dict[str, Any]) -> dict[str, Any]:
    """Nur Anzahlen."""
    liste = erg.get("eintraege") or []
    quellen: dict[str, int] = {}
    for x in liste:
        q = (x.get("quelle") or {}).get("art") or "hand"
        quellen[q] = quellen.get(q, 0) + 1
    return {
        "eintraege": len(liste), "zaehler": erg.get("zaehler") or {}, "quellen": quellen,
        "mit_beleg": sum(1 for x in liste if x["belege"]),
        "belege_von": {k: sum(1 for x in liste for b in x["belege"] if b["von"] == k) for k in BELEG_VON},
        "ohne_ende": sum(1 for x in liste if not x["ende"]), "vorschlaege": len(erg.get("vorschlaege") or []),
        "vorschlaege_je_quelle": {q: sum(1 for v in erg.get("vorschlaege") or [] if v["quelle"] == q)
                                  for q in ("bestellung", "kassenzettel")},
        "verworfen": len(sp["verworfen"]), "gesehen": len(sp["gesehen"]), "erwartet": len(sp["erwartet"]),
    }


# ---------------------------------------------------------------- peBs-Verbund (ab 1.2.0)

def verbund_bezuege(e: dict[str, Any]) -> list[str]:
    """Bezüge einer Garantie für die Zentrale im peBs Assistenten: Bestellnummer, Paperless-Belege, Dokument im
    Assistenten (Kassenzettel), schwach der Händler."""
    aus: list[str] = []
    nr = re.sub(r"\s+", "", str(e.get("bestellnummer") or "")).upper()
    if len(re.sub(r"[^A-Z0-9]", "", nr)) >= 5:
        aus.append(f"bestellnr:{nr}")
    for b in e.get("belege") or []:
        if b.get("paperless_id"):
            aus.append(f"paperless:{b['paperless_id']}")
    dok = str((e.get("quelle") or {}).get("dok") or "")
    if re.fullmatch(r"d[0-9a-z]{2,39}", dok):
        aus.append(f"dokument:{dok}")
    h = " ".join(str(e.get("haendler") or "").split()).lower()
    if h:
        aus.append(f"haendler:{h[:60]}")
    return list(dict.fromkeys(aus))


def verbund_suchen(liste: list[dict[str, Any]], bezuege: Any, karte: str) -> list[dict[str, Any]]:
    """Garantien zu Bezügen anderer Integrationen (Bestellnummer, Paperless-Beleg, Dokument im Assistenten)."""
    wunsch: dict[str, str] = {}
    for t in bezuege if isinstance(bezuege, list) else []:
        art, _, wert = str(t or "").partition(":")
        art = art.strip().lower()
        if art == "bestellnr":
            k = re.sub(r"[^A-Z0-9]", "", wert.upper())
            if len(k) >= 5:
                wunsch[f"bestellnr:{k}"] = str(t)
        elif art in ("paperless", "dokument") and wert.strip():
            wunsch[f"{art}:{wert.strip().lower()}"] = str(t)
    if not wunsch:
        return []
    aus = []
    for e in liste:
        eigene = {}
        for b in verbund_bezuege(e):
            art, _, wert = b.partition(":")
            k = re.sub(r"[^A-Z0-9]", "", wert.upper()) if art == "bestellnr" else wert.lower()
            eigene[f"{art}:{k}"] = b
        treffer = next((wunsch[k] for k in eigene if k in wunsch), None)
        if not treffer:
            continue
        stand = {"aktiv": "Garantie läuft", "bald": "läuft bald ab", "abgelaufen": "abgelaufen",
                 "offen": "Ende unbekannt", "archiviert": "archiviert"}.get(e.get("status") or "", "")
        ende = str(e.get("ende") or "")
        teile = [f"bis {ende[8:10]}.{ende[5:7]}.{ende[:4]}" if len(ende) >= 10 else "", stand,
                 txt(e.get("haendler"), 60)]
        aus.append({"art": "garantie", "id": e["id"], "titel": f"Garantie: {txt(e.get('artikel'), 120)}",
                    "text": " · ".join(t for t in teile if t), "datum": e.get("kaufdatum") or None,
                    "bezug": treffer, "stark": True, "link": {"karte": karte, "parameter": {"pebs_garantie": e["id"]}}})
        if len(aus) >= 25:
            break
    return aus
