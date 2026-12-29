# <img src="../../docs/figures/logo_mosaic.svg" width="24" align="absmiddle" alt="" /> GMIR Annotation Platform

Five-stage annotation tool for constructing the **Garment Manufacturing Intermediate Representation (GMIR)** dataset, with a built-in **`EN | 中文`** toggle in the top-right corner.

<p align="center">
  <img src="gmir_workflow.jpg" width="100%" alt="GMIR Five-Stage Annotation Workflow" />
</p>

## Five-Stage Workflow

1. **Design Semantics ($\mathcal{D}$)** — Category, scenario, style, body personality, and silhouette.
2. **Component Semantics ($\mathcal{C}$)** — Modular components (collar, sleeve, cuff, etc.).
3. **Pattern Roles ($\mathcal{P}$)** — Front piece, back piece, sleeve, collar, and placket roles.
4. **Line Roles ($\mathcal{L}$)** — Shoulder line, armhole, side seam, hem, and sleeve cap.
5. **Notch Matching ($\mathcal{N}$)** — Alignment notch snapping and seam-chain pairing *(supplementary pass in final dataset release)*.

## Quick Start

```sh
export ANNOTATION_DATA_ROOT=./annotation_data
python3 server.py
```

Open `http://127.0.0.1:18088` and switch between **EN** and **中文** in the top-right corner.
