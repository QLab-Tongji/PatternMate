# <img src="docs/figures/logo_mosaic.svg" width="28" align="absmiddle" alt="" /> PatternMate

An end-to-end manufacturing-oriented garment personalization platform that translates high-level design intent into manufacturing-feasible, editable 2D DXF patterns.

*Beyond Simulation: Making Tacit Knowledge Computable for Manufacturing-Oriented Apparel Personalization* (ACM CHI 2027)

[![Project Page](https://img.shields.io/badge/Project%20Page-Live-2563EB?style=flat-square)](https://qlab-tongji.github.io/PatternMate/)
[![Field Study Report](https://img.shields.io/badge/Field%20Study-PDF-0D9488?style=flat-square)](https://qlab-tongji.github.io/PatternMate/assets/docs/Field_Study_Report.pdf)
[![Dataset](https://img.shields.io/badge/Hugging%20Face-PatternMate--GMIR-F59E0B?style=flat-square)](https://huggingface.co/datasets/Primavvvvv/PatternMate-GMIR)
[![License](https://img.shields.io/badge/License-MITNC--1.0-7C3AED?style=flat-square)](LICENSE)

<p align="center">
  <img src="docs/figures/teaser.jpg" width="100%" alt="PatternMate Overview" />
</p>

## <img src="docs/figures/swatch-02.svg" width="18" align="absmiddle" alt="" /> 🧩 GMIR (Garment Manufacturing Intermediate Representation)

At the core of PatternMate is **GMIR**, a five-layer computable representation $G = \langle \mathcal{D}, \mathcal{C}, \mathcal{P}, \mathcal{L}, \mathcal{N} \rangle$ that externalizes tacit pattern-making knowledge across **93 factory-verified DXF blocks** ($N=62$ knit T-shirts, $N=31$ woven shirts):

- **Design Semantics ($\mathcal{D}$):** Garment category, silhouette, scenario, and fabric family.
- **Component Types ($\mathcal{C}$):** Interchangeable structural modules and topological coupling rules.
- **Pattern-Piece Roles ($\mathcal{P}$):** Cut-piece identities and reference dimensions.
- **Localized Line Roles ($\mathcal{L}$):** Typed boundary segments (e.g., shoulder, armhole, side seam, hem).
- **Assembly Notches ($\mathcal{N}$):** Sewing alignment anchors preserved across adaptation and export.

> Build or inspect your own GMIR annotations with our bilingual (**`EN | 中文`**) five-stage annotation tool in [`tools/gmir-annotator/`](tools/gmir-annotator/).

## <img src="docs/figures/swatch-03.svg" width="18" align="absmiddle" alt="" /> 🚀 Quick Start (Offline Geometry Demo)

Requires **Python 3.11+** (standard library only):

```sh
python3 scripts/demo_dxf.py
python3 -m unittest discover -s apps/geometry-service/tests -p 'test_dxf_export.py'
python3 -m unittest discover -s apps/geometry-service/tests -p 'test_piece_topology.py'
```

## <img src="docs/figures/swatch-05.svg" width="18" align="absmiddle" alt="" /> 🛠️ Full Setup

1. **Runtime dataset & garment reference images**: Download [`Primavvvvv/PatternMate-GMIR`](https://huggingface.co/datasets/Primavvvvv/PatternMate-GMIR) from Hugging Face:
   - Place `data/` (`data/ir/` and `data/seed/dxf/`) at the repository root.
   - Unzip `reference_images_v2.zip` at the repository root so cover photos live under `public/reference-images/v2/`.
2. **Configure LLM / Model APIs (optional for conversational intent parsing & image previews)**:
   Copy `.env.example` to `.env` and fill in your OpenAI-compatible endpoints and keys (do **not** commit `.env` or expose keys in `VITE_*` variables):
   ```sh
   cp -n .env.example .env
   ```
   ```env
   # Dialogue / GMIR intent-parsing LLM
   MODEL_BASE_URL=https://api.openai.com/v1
   MODEL_NAME=gpt-4o-mini
   MODEL_API_KEY=your-api-key

   # Optional image / surface-print generation models
   IMAGE_MODEL_BASE_URL=
   IMAGE_MODEL_NAME=
   IMAGE_MODEL_API_KEY=

   # Optional garment design preview model
   DESIGN_MODEL_BASE_URL=
   DESIGN_MODEL_NAME=
   DESIGN_MODEL_API_KEY=
   ```
3. **Geometry service**:
   ```sh
   python3 -m venv apps/geometry-service/.venv
   apps/geometry-service/.venv/bin/python -m pip install -r apps/geometry-service/requirements-dev.txt
   bash scripts/run-geometry.sh
   ```
4. **Frontend** (Node 22, pnpm 11):
   ```sh
   pnpm install --frozen-lockfile && pnpm run build
   pnpm exec vite --host 127.0.0.1
   ```

## <img src="docs/figures/swatch-07.svg" width="18" align="absmiddle" alt="" /> 🗂️ Repository Structure

| Path | Description |
| :--- | :--- |
| `src/`, `packages/catalogs/` | React + TypeScript UI and garment/fabric catalogs |
| `apps/geometry-service/` | GMIR retrieval, composition, grading, validation & DXF export |
| `scripts/` | Core geometry, morphing, DXF export & runner scripts |
| `apps/ai-service/`, `workers/api/` | Optional LLM intent parsing & preview integrations |
| `tools/gmir-annotator/` | Bilingual (`EN / 中文`) five-stage GMIR annotation platform |
| `research/` | Statistical verification & figure scripts for Section 7 |

## ⚖️ License

Released under the **MIT + NO CLAUDE License (MITNC-1.0)**. See [LICENSE](LICENSE).

## 📝 Citation

```bibtex
@inproceedings{li2027patternmate,
  author    = {Li, Xuechen and Yin, Ming and Xie, Xiyu and Wu, Jianuo and Liu, Jiayue and Chen, Yanzhen and Liu, Guanhong and Chen, Qing},
  title     = {Beyond Simulation: Making Tacit Knowledge Computable for Manufacturing-Oriented Apparel Personalization},
  booktitle = {Proceedings of the 2027 CHI Conference on Human Factors in Computing Systems (CHI '27)},
  year      = {2027}
}
```
