<div align="center">

# PatternMate: Beyond Simulation

### Making Tacit Knowledge Computable for Manufacturing-Oriented Apparel Personalization

**ACM CHI 2027**

Xuechen Li<sup>1</sup> · Ming Yin<sup>2</sup> · Xiyu Xie<sup>1</sup> · Jianuo Wu<sup>3</sup> · Jiayue Liu<sup>1</sup> · Yanzhen Chen<sup>1</sup> · Guanhong Liu<sup>1†</sup> · Qing Chen<sup>1†</sup>

<sup>1</sup>College of Design and Innovation, Tongji University &nbsp;·&nbsp; <sup>2</sup>School of Design, Jiangnan University &nbsp;·&nbsp; <sup>3</sup>College of Textiles and Clothing, Qingdao University<br/>
<sub>†Corresponding authors</sub>

<br/>

[![Venue](https://img.shields.io/badge/ACM%20CHI-2027-111111?style=for-the-badge)](https://chi2027.acm.org/)
[![Project Page](https://img.shields.io/badge/Project%20Page-Live%20Gallery-2563EB?style=for-the-badge)](https://qlab-tongji.github.io/PatternMate/)
[![Field Study Report](https://img.shields.io/badge/Field%20Study-Report%20PDF-0D9488?style=for-the-badge)](https://qlab-tongji.github.io/PatternMate/assets/docs/Field_Study_Report.pdf)
[![Dataset](https://img.shields.io/badge/Hugging%20Face-GMIR%20Dataset-F59E0B?style=for-the-badge)](https://huggingface.co/)
[![License](https://img.shields.io/badge/License-MITNC--1.0-7C3AED?style=for-the-badge)](LICENSE)

</div>

---

<p align="center">
  <img src="docs/figures/teaser.jpg" width="100%" alt="PatternMate & GMIR Overview Teaser" />
</p>

> **Overview.** Since the Industrial Revolution, centralized mass apparel manufacturing has often overlooked individual differences; while AI promises to reverse this production relationship, current generative models lack the manufacturing semantics required for physical fabrication beyond simulation. Informed by a two-phase field study across apparel supply chains, we introduce the **Garment Manufacturing Intermediate Representation (GMIR)** and instantiate it in **PatternMate**—translating personalized user intent into deterministic queries that retrieve, recompose, and locally adapt production-verified CAD blocks into editable, AAMA-compliant 2D DXF patterns.

---

## ✨ Key Highlights

- **🧩 Computable Tacit Knowledge (`GMIR`)**: A five-layer representation $G = \langle \mathcal{D}, \mathcal{C}, \mathcal{P}, \mathcal{L}, \mathcal{N} \rangle$ indexing **93 factory-verified DXF pattern blocks** ($N=62$ knit T-shirts, $N=31$ woven shirts) across design semantics, component topology, pattern-piece roles, localized line roles, and assembly notches.
- **📐 Deterministic 4-Stage Parameter Transfer**: Decouples LLM intent interpretation from strict CAD geometry via *Composition → Grading → Sleeve–Armhole Adaptation → Shrinkage Compensation*, with automatic rollback upon any topological constraint violation.
- **🖥️ Interactive Co-Creation & AAMA DXF Export**: Synchronizes conversational/widget design exploration with real-time 2D pattern previews, exporting closed, AAMA-layered (`R12`) DXF files with grainlines, seam allowances, and notches ready for expert CAD review.
- **🧵 End-to-End Physical Validation**: Evaluated across a **27-participant user study**, **paired expert patternmaker reviews**, and **two rounds of physical garment production** (five personalized garments).

---

## 🧩 Garment Manufacturing Intermediate Representation (GMIR)

<p align="center">
  <img src="docs/figures/gmir_workflow.jpg" width="96%" alt="GMIR Data Collection, Five-Stage Annotation, and Verification Workflow" />
</p>

| Layer | Symbol | Manufacturing Role | Examples |
| :--- | :---: | :--- | :--- |
| **1. Design Semantics** | $\mathcal{D}$ | Garment-level style, scenario, silhouette & textile family | `knit_tshirt`, `regular_relaxed`, `cotton_jersey` |
| **2. Component Types** | $\mathcal{C}$ | Interchangeable structural modules & coupling rules | `high_crew`, `flutter_sleeve`, `raglan`, `placket_set` |
| **3. Pattern-Piece Roles** | $\mathcal{P}$ | Individual 2D cut-piece identities & reference sizes ($\mathcal{P}_A$) | `front_bodice`, `back_bodice`, `sleeve`, `collar`, `yoke` |
| **4. Localized Line Roles** | $\mathcal{L}$ | Semantically typed boundary segments for parametric operators | `shoulder_line`, `armhole`, `side_seam`, `hem`, `sleeve_cap` |
| **5. Assembly Notches** | $\mathcal{N}$ | Sewing alignment anchors preserved across morphing & grading | Front/back armhole pitch notches, center-line markers |

---

## 📐 Four-Stage Rule-Based Parameter Transfer

<p align="center">
  <img src="docs/figures/parameter_transfer.jpg" width="84%" alt="Four-Stage Deterministic Rule-Based Parameter Transfer" />
</p>

1. **Stage 1 · Topological Composition**: Retrieves, swaps, or locally edits GMIR-indexed pieces under structural coupling rules (independent set-in sleeves vs. bodice-coupled raglan/batwing sleeves and cohesive woven placket–yoke sets).
2. **Stage 2 · Landmark-Anchored Grading**: Computes target circumference $\mathcal{P}_P \approx \text{Net Body} + E$ from user measurements and category/fit ease tables, scaling structural landmarks by $s = \mathcal{P}_P / \mathcal{P}_A$ (holding armhole scale $s=1$ on knit T-shirts; proportional grading on woven shirts).
3. **Stage 3 · Sleeve–Armhole Adaptation & Notch Remapping**: Fits knit low-cap arcs $A_{\mathrm{cap}}(W, H_{\mathrm{cap}}) \approx A_f + A_b$ constrained by armhole depth $D$, or preserves woven sleeve-cap morphology via $W_{\mathrm{bicep}} = g(A_f + A_b)$ and $H_{\mathrm{slv}} = f(D_f, D_b)$ while remapping notches $\mathcal{N}$.
4. **Stage 4 · Fabric Shrinkage Compensation**: Applies textile-specific pre-scaling $s_{\mathrm{sh}} = 1 / (1 - \rho)$ prior to AAMA DXF export without altering piece topology (e.g., Tencel cotton $\rho=0.08$, cotton jersey $\rho=0.04$).

---

## 🖥️ PatternMate Interactive Interface

<p align="center">
  <img src="docs/figures/user_interface.jpg" width="96%" alt="PatternMate Four-Stage User Interface" />
</p>

PatternMate maintains a unified **design recipe** across four progressive stages—**(a) Body Parameterization**, **(b) Personal Preference**, **(c) Pattern Composition**, and **(d) Process Design**—allowing users to iterate seamlessly via natural-language dialogue or direct UI widgets while grounding every geometric operation in deterministic backend operators.

---

## 🚀 Quickstart: Try the Geometry & DXF Engine Offline

Requires **Python 3.11+** from the repository root (standard library only—zero external dependencies needed for the offline geometry & R12 DXF demo):

```sh
python3 scripts/demo_dxf.py
python3 -m unittest discover -s apps/geometry-service/tests -p 'test_dxf_export.py'
python3 -m unittest discover -s apps/geometry-service/tests -p 'test_piece_topology.py'
```

> [!TIP]
> `scripts/demo_dxf.py` validates synthetic panel closure and writes an AAMA-layered outline + grainline to `outputs/demo.dxf` via PatternMate's R12 DXF writer.

---

## 🗂️ Repository Architecture

| Directory | Description |
| :--- | :--- |
| `src/`, `packages/catalogs/src/` | React + TypeScript interactive interface, pattern & textile catalogs |
| `apps/geometry-service/` | GMIR retrieval, topological composition, grading, armhole adaptation, review ledger & DXF export |
| `_handoff_pack/scripts/` | Core computational geometry, boundary morphing & R12 AAMA DXF routines |
| `apps/ai-service/`, `workers/api/src/` | Optional LLM intent parsing & generative preview integrations |
| `apps/tryon-service/` | Optional 3D avatar & cloth simulation utilities |
| `research/study/` | User-study web application (sanitized; excludes participant records & secrets) |
| `research/reports/`, `research/check_appendix.py` | Statistical verification scripts & aggregate reference (`section7_summary.json`) for Section 7 |

---

## 🛠️ Build the Frontend & Optional Runtime Stack

### 1. Frontend Compilation Check
Tested with **Node 22** and **pnpm 11**:

```sh
pnpm install --frozen-lockfile
pnpm test
pnpm run build
```

### 2. Full Geometry Service + Runtime GMIR Library
Download the runtime GMIR dataset (`data/ir/{v1_rule_ready,shirt_v2,tshirt_v2}` and `data/seed/dxf/`) and place `data/` at the repository root:

```sh
cp -n .env.example .env
python3 -m venv apps/geometry-service/.venv
apps/geometry-service/.venv/bin/python -m pip install -r apps/geometry-service/requirements-dev.txt
bash scripts/run-geometry.sh
```

Verify `http://127.0.0.1:8788/health` and `/catalog`, then launch the frontend in a second terminal with `pnpm exec vite --host 127.0.0.1`.

> [!IMPORTANT]
> Keep all API keys out of `VITE_*` client variables. The optional AI preview service connects to an external LLM endpoint / ComfyUI instance, and `research/study/` uses a local development secret by default—always set a fresh `CHI27_SECRET_KEY` before any non-local deployment.

---

## 📊 Reproducing Paper Statistics (Section 7)

To verify the statistical analyses reported in Section 7 against [research/section7_summary.json](research/section7_summary.json):

```sh
python3 research/check_appendix.py /path/to/8_Evaluation_Data
```

The script recomputes SUS, checks paired participant IDs, averages the six expert dimensions within each expert–case pair, applies the paper weights, and summarizes both physical wear rounds.

---

## 📦 Runtime GMIR Dataset (Hugging Face)

The runtime GMIR dataset—comprising **198 sanitized five-layer `pattern-ir` JSON specifications** and **144 production-verified `.dxf` / `.annotated.dxf` CAD pattern files**—is distributed under the same **MITNC-1.0** license on Hugging Face. Unpack its `data/` folder directly into the root of this repository.

---

## ⚖️ License

Released under the **MIT + NO CLAUDE License (MITNC-1.0)** (`SPDX-License-Identifier: LicenseRef-MITNC-1.0`). See [LICENSE](LICENSE) and [the-shop/mitnc](https://github.com/the-shop/mitnc) for full terms.

---

## 📝 Citation

If you find **PatternMate** or **GMIR** useful in your research, please cite our CHI 2027 paper:

```bibtex
@inproceedings{li2027patternmate,
  author    = {Li, Xuechen and Yin, Ming and Xie, Xiyu and Wu, Jianuo and Liu, Jiayue and Chen, Yanzhen and Liu, Guanhong and Chen, Qing},
  title     = {Beyond Simulation: Making Tacit Knowledge Computable for Manufacturing-Oriented Apparel Personalization},
  booktitle = {Proceedings of the 2027 CHI Conference on Human Factors in Computing Systems (CHI '27)},
  year      = {2027}
}
```
