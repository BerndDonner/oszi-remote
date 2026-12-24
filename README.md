# oszi-remote

Kleines Tool zum Auslesen der **Memory-Waveform** vom GW Instek **GDS-1000B** (oder kompatibel)
und Anzeigen von:

- Zeitreihe (Samples)
- Histogramm inkl. Gauss-Fit (µ/σ aus Messdaten)

## Bedienung (Windows)

Nach dem Entpacken:

- `Start_oszi-remote.bat` doppelklicken (empfohlen)

### Ports finden

```bat
oszi-remote --list-ports
```

### Plot anzeigen

```bat
oszi-remote --port COM5 --channel 1 --bins 60
```

Tasten im Plot-Fenster:

- `1/2/3` oder `n/p`: Ansichten umschalten
- `q` oder `Esc`: schließen

## CSV export

CSV-Spalten: `index,value,raw_int16`

```bat
oszi-remote --port COM5 --csv messung.csv
```

Nach erfolgreichem Schreiben meldet das Programm z.B.:

```
Wrote CSV: messung.csv (N=10000)
```

## PNG export (optional)

```bat
oszi-remote --port COM5 --png plot.png
```

Nur Dateien schreiben, **ohne** Plot-Fenster:

```bat
oszi-remote --port COM5 --csv messung.csv --png plot.png --no-show
```

## Regressionstests (ohne Oszilloskop)

```bash
nix run --no-update-lock-file .#smoke-test
```

Der Smoke-Test führt die Python-Regressionstests mit dem headless
Matplotlib-Backend `Agg` aus. Ein Serial-Port oder grafischer Desktop ist
nicht erforderlich. Die Tests können auch einzeln in der DevShell laufen:

```bash
nix develop --no-update-lock-file -c bash -c \
  'PYTHONPATH="$PWD/src" MPLBACKEND=Agg python -m unittest discover -s tests -v'
```

Unter `tests/fixtures/gds1000b/` liegen zwei originale GDS-1054B-Messungen
mit jeweils 1000 Samples aus dem Vorgängerprojekt `Projekt_Normalverteilung`.
Die zugehörigen historischen CSV-Dateien (eine Spannung pro Zeile, ohne
Header) sind die unabhängigen numerischen Referenzen. Rohdaten und
Referenzwerte nicht automatisch regenerieren.

Die Tests prüfen unter anderem fragmentierte serielle Transfers, signed
16-bit Big Endian, zwei unterschiedliche Vertical Scales, die statistische
Auswertung und den vollständigen CSV-/PNG-Export mit simuliertem Serial-Port.
