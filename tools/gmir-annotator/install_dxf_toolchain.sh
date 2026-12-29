#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

python_bin="${PYTHON_BIN:-}"
if [[ -z "${python_bin}" ]]; then
  if [[ -x /root/miniconda3/bin/python3.12 ]]; then
    python_bin="/root/miniconda3/bin/python3.12"
  elif command -v python3 >/dev/null 2>&1; then
    python_bin="python3"
  elif command -v python >/dev/null 2>&1; then
    python_bin="python"
  fi
fi

if [[ -z "${python_bin}" ]]; then
  echo "No Python interpreter found. Set PYTHON_BIN=/path/to/python." >&2
  exit 1
fi

"${python_bin}" -m pip install --upgrade pip
"${python_bin}" -m pip install --upgrade ezdxf shapely networkx

cat <<'TEXT'

DXF parser packages installed.

Recommended optional headless tools:
- ODA File Converter: CAD version conversion / compatibility repair
- QCAD CLI or FreeCAD headless: fallback DXF conversion and screenshots
- Blender: 3D simulation/rendering from Pattern IR, not DXF semantic parsing

After installing optional binaries, run:

  ./healthcheck.sh

and inspect /api/dxf-toolchain in the platform.
TEXT
