"""Paket: Versionsnummern gleich, Dienste übersetzt, Übersetzungen gleich, Karte passt, nichts Echtes im Repo."""

import json
import re
from pathlib import Path

import yaml
from conftest import PAKET

from custom_components.pebs_garantieablaufliste.const import DIENSTE, KARTE_DATEI, NUR_ANTWORT


def test_versionen_gleich():
    manifest = json.loads((PAKET / "manifest.json").read_text())["version"]
    const = re.search(r'^VERSION = "([^"]+)"', (PAKET / "const.py").read_text(), re.M).group(1)
    js = re.search(r'const VERSION = "([^"]+)"', (PAKET / "frontend" / KARTE_DATEI).read_text()).group(1)
    assert manifest == const == js


def test_release_findet_die_richtige_nummer_in_der_karte():
    """Die Action „Release“ nimmt die erste Zuweisung …VERSION = "x.y.z" der Karte – das muss VERSION sein."""
    js = (PAKET / "frontend" / KARTE_DATEI).read_text()
    erste = re.search(r"""\b([A-Z_]*VERSION)\s*=\s*["'](\d+\.\d+\.\d+[^"']*)["']""", js)
    assert erste.group(1) == "VERSION"


def test_karte_und_pdfjs():
    js = (PAKET / "frontend" / KARTE_DATEI).read_text()
    assert 'const TAG = "pebs-garantieablaufliste-karte";' in js
    stand = re.search(r'const PDFJS_STAND = "([^"]+)"', js).group(1)
    assert stand in (PAKET / "frontend" / "pdfjs" / "README.md").read_text()
    for datei in ("pdf.min.js", "pdf.worker.min.js", "wasm/openjpeg.wasm", "LICENSE"):
        assert (PAKET / "frontend" / "pdfjs" / datei).is_file(), datei
    # gemeinsame Bausteine aller peBs-Karten sind drin
    for baustein in ("class PebsPosition", "class PebsSpeichern", "class PebsAktualisieren", "class PebsLeeren",
                     "class PebsMarkieren", "class PebsWeitergeben"):
        assert baustein in js, baustein


def test_dienste_vollstaendig_und_uebersetzt():
    dienste = yaml.safe_load((PAKET / "services.yaml").read_text())
    assert set(dienste) == set(DIENSTE) and set(NUR_ANTWORT) <= set(DIENSTE)
    for sprache in ("de", "en"):
        t = json.loads((PAKET / "translations" / f"{sprache}.json").read_text())
        for name, inhalt in dienste.items():
            assert name in t["services"], (sprache, name)
            for feld in ((inhalt or {}).get("fields") or {}):
                assert feld in t["services"][name]["fields"], (sprache, name, feld)


def test_uebersetzungen_gleiche_schluessel_ohne_klammern():
    def schluessel(d, p=""):
        aus = set()
        for k, v in d.items():
            aus.add(p + k)
            if isinstance(v, dict):
                aus |= schluessel(v, p + k + ".")
        return aus

    def texte(x):
        if isinstance(x, dict):
            for v in x.values():
                yield from texte(v)
        elif isinstance(x, str):
            yield x

    de = json.loads((PAKET / "translations" / "de.json").read_text())
    en = json.loads((PAKET / "translations" / "en.json").read_text())
    assert schluessel(de) == schluessel(en)
    for t in (de, en):
        assert not [s for s in texte(t) if "{" in s or "}" in s]


def test_keine_echten_dateien_im_repo():
    wurzel = Path(__file__).resolve().parents[1]
    verboten = [p for p in wurzel.rglob("*") if p.suffix.lower() in (".pdf", ".xlsx", ".csv", ".jpg", ".jpeg")
                and ".git" not in p.parts]
    assert not verboten
