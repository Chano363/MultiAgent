# ICCAR 2027 paper (English, IEEEtran)

- **Conference**: 2027 13th International Conference on Control, Automation and Robotics (ICCAR 2027), Nanchang, China, April 23–25, 2027.
- **Deadline**: December 25, 2026 (submission); notification January 25, 2027.
- **Format** (official site, checked 2026-11-30): IEEE conference format; 4–10 pages; Word or LaTeX template; blind review; registration covers up to 6 pages, extra pages 70 USD / 510 RMB each.
- **Template**: `IEEEtran.cls` from the ICCAR LaTeX template; `main.tex` uses `\documentclass[conference]{IEEEtran}`.
- **Build**: `tectonic main.tex` (local binary: `C:\Users\chano\.local\tectonic\tectonic.exe`, v0.15.0; or `pdflatex main && bibtex main && pdflatex main && pdflatex main`). Under XeTeX the default text font is Latin Modern, so `\usepackage{newtxtext,newtxmath}` is loaded to get a Times clone (TeX Gyre Termes) closer to the IEEE template.
- **Current PDF**: `main.pdf` (6 pages).
- **Sources**: `main.tex`, `references.bib`, `IEEEtran.cls`.
- **Note**: the author block is anonymized for blind review (`Anonymous Author(s)`, `Paper ID: ICCAR2027-XXXX`). Replace it with the final author/affiliation block at camera-ready.
