<div align="center">

# PatternMate

**Beyond Simulation: Making Tacit Knowledge Computable for Manufacturing-Oriented Apparel Personalization**

*ACM CHI 2027*

[![Project Page](https://img.shields.io/badge/Project%20Page-Live-2563EB?style=flat-square)](https://qlab-tongji.github.io/PatternMate/)
[![Field Study Report](https://img.shields.io/badge/Field%20Study-PDF-0D9488?style=flat-square)](https://qlab-tongji.github.io/PatternMate/assets/docs/Field_Study_Report.pdf)
[![Dataset](https://img.shields.io/badge/Hugging%20Face-GMIR%20Dataset-F59E0B?style=flat-square)](https://huggingface.co/)
[![License](https://img.shields.io/badge/License-MITNC--1.0-7C3AED?style=flat-square)](LICENSE)

</div>

<p align="center">
  <img src="docs/figures/teaser.jpg" width="100%" alt="PatternMate Overview" />
</p>

PatternMate translates high-level apparel design intent into editable, AAMA-compliant 2D DXF patterns grounded in the **Garment Manufacturing Intermediate Representation (GMIR)** and factory-verified CAD blocks.

---

## Quick Start (Offline Geometry Demo)

Requires **Python 3.11+** (standard library only):

```sh
python3 scripts/demo_dxf.py
python3 -m unittest discover -s apps/geometry-service/tests -p 'test_dxf_export.py'
python3 -m unittest discover -s apps/geometry-service/tests -p 'test_piece_topology.py'
```

## Full Setup

1. **Runtime dataset**: Download the GMIR dataset (`data/ir/` and `data/seed/dxf/`) from Hugging Face and place `data/` at the repository root.
2. **Geometry service**:
   ```sh
   cp -n .env.example .env
   python3 -m venv apps/geometry-service/.venv
   apps/geometry-service/.venv/bin/python -m pip install -r apps/geometry-service/requirements-dev.txt
   bash scripts/run-geometry.sh
   ```
3. **Frontend** (Node 22, pnpm 11):
   ```sh
   pnpm install --frozen-lockfile && pnpm run build
   pnpm exec vite --host 127.0.0.1
   ```

## Repository Structure

| Path | Description |
| :--- | :--- |
| `src/`, `packages/catalogs/` | React + TypeScript UI and garment/fabric catalogs |
| `apps/geometry-service/` | GMIR retrieval, composition, grading, validation & DXF export |
| `_handoff_pack/scripts/` | Core geometry, morphing & R12 AAMA DXF routines |
| `apps/ai-service/`, `workers/api/` | Optional LLM intent parsing & preview integrations |
| `research/` | Sanitized study app & statistical verification scripts |

## License

Released under the **MIT + NO CLAUDE License (MITNC-1.0)**. See [LICENSE](LICENSE).

## Citation

```bibtex
@inproceedings{li2027patternmate,
  author    = {Li, Xuechen and Yin, Ming and Xie, Xiyu and Wu, Jianuo and Liu, Jiayue and Chen, Yanzhen and Liu, Guanhong and Chen, Qing},
  title     = {Beyond Simulation: Making Tacit Knowledge Computable for Manufacturing-Oriented Apparel Personalization},
  booktitle = {Proceedings of the 2027 CHI Conference on Human Factors in Computing Systems (CHI '27)},
  year      = {2027}
}
```
