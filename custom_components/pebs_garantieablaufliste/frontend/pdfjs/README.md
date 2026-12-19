# pdf.js (Mozilla)

Unveränderte Dateien aus `pdfjs-dist` 6.2.108 (Apache-2.0, siehe `LICENSE`; Lizenzen der Bildbibliotheken in `wasm/`) –
dieselben wie im peBs Assistenten:

- `pdf.min.js` = `legacy/build/pdf.min.mjs`
- `pdf.worker.min.js` = `legacy/build/pdf.worker.min.mjs`
- `wasm/` = `wasm/jbig2.wasm`, `wasm/openjpeg.wasm`, `wasm/qcms_bg.wasm` (gescannte Seiten mit JBIG2/JPEG 2000, Farbprofile)

Die Karte lädt sie erst, wenn ein Beleg angezeigt wird (`_pdfLib` in der Karte) – nur zum Zeichnen der Seiten auf ein
Canvas, ohne Skripte und ohne Textebene. Endung `.js`, damit Home Assistant sie sicher als JavaScript ausliefert. Zum
Aktualisieren die Dateien gleich benennen und `PDFJS_STAND` in der Karte anpassen.
