# GMIR Four-Round Annotation Platform

Lightweight web tool used to construct the **Garment Manufacturing Intermediate Representation (GMIR)** dataset for *PatternMate* (*Beyond Simulation: Making Tacit Knowledge Computable for Manufacturing-Oriented Apparel Personalization*, ACM CHI 2027).

The interface includes a built-in **`EN | 中文`** language toggle in the top-right corner (defaults to **English** and remembers your choice in `localStorage`) so annotators can work in either English or Chinese without changing the underlying GMIR schema values.

## Four-Round Annotation Workflow

1. **Design Semantics (`D`)** — Confirm garment category, style, scenario, silhouette, and target wearer (with optional VLM pre-fill).
2. **Pattern-Piece Roles (`P`)** — Label front bodice, back bodice, sleeve, collar, placket, cuff, and other cut-piece instances.
3. **Line Roles (`L`)** — Classify boundary segments (neckline, armhole, shoulder seam, side seam, hem, seam allowance, grainlines).
4. **Assembly Notches (`N`)** — Snap alignment notches onto edge chains and verify cross-piece sewing pairings.

## Quick Start

Requires **Python 3.10+** (optional DXF toolchain and Qwen2.5-VL server for automated pre-annotation):

```sh
# Point ANNOTATION_DATA_ROOT to your local case directory (defaults to ./annotation_data)
export ANNOTATION_DATA_ROOT=./annotation_data
python3 server.py
```

Open `http://127.0.0.1:18088` in your browser and switch between **EN** and **中文** in the top-right corner.

## Files

| Path | Description |
| :--- | :--- |
| `server.py` | Annotation HTTP API, DXF parsing, layer writeback & IR export |
| `schema.json` | Five-layer GMIR annotation taxonomy and field definitions |
| `qwen_vl_server.py` | Optional VLM pre-annotation service |
| `static/guided.html` / `guided.css` / `guided.js` | Four-round guided annotation web UI |
| `static/i18n.js` | Runtime **`EN | 中文`** toggle & translation dictionary |
| `schema/pattern_ir_v1.schema.json` | Formal JSON Schema for exported GMIR files |
| `schema/taxonomy_v1.md` | Taxonomy specification |
