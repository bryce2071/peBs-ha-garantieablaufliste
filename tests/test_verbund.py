"""peBs-Verbund (ab 1.2.0): Garantien zu Bezügen anderer Integrationen – erfundene Daten."""

from custom_components.pebs_garantieablaufliste import logik


def test_bezuege_und_suchen():
    e = {"id": "g1234abcd", "artikel": "Muster Wasserkocher", "bestellnummer": "302-0000000-0000001",
         "belege": [{"paperless_id": 41}], "quelle": {"dok": "d1a2b3"}, "haendler": "Musterhandel",
         "kaufdatum": "2026-03-01", "ende": "2028-03-01", "status": "aktiv"}
    assert logik.verbund_bezuege(e) == ["bestellnr:302-0000000-0000001", "paperless:41", "dokument:d1a2b3",
                                        "haendler:musterhandel"]
    t = logik.verbund_suchen([e], ["bestellnr:302-0000000-0000001", "buchung:x"], "custom:k")
    assert [x["id"] for x in t] == ["g1234abcd"] and t[0]["text"].startswith("bis 01.03.2028 · Garantie läuft")
    assert t[0]["link"] == {"karte": "custom:k", "parameter": {"pebs_garantie": "g1234abcd"}}
    assert logik.verbund_suchen([e], ["paperless:41"], "custom:k")[0]["bezug"] == "paperless:41"
    assert logik.verbund_suchen([e], ["dokument:D1A2B3"], "custom:k")  # Groß/klein egal
    assert not logik.verbund_suchen([e], ["paperless:42", "bestellnr:1"], "custom:k")
