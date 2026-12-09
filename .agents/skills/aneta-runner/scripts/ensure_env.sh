#!/usr/bin/env bash
# ensure_env.sh — resolve a working Python interpreter for Aneta and print its path.
#
# Usage:   PY="$(bash .agents/skills/aneta-runner/scripts/ensure_env.sh "$PWD")"
# Output:  the interpreter path on stdout (only). Diagnostics go to stderr.
# Env:     ANETA_VENV     venv location (default: ~/.cache/aneta-run-venv).
#          ANETA_PYTHON   Python 3.12.7+ used to create the venv (path without spaces).
#          PI_BIN         pi CLI binary (default: pi). PI_NPM_PACKAGE: npm package to install it.
#          PI_FAST_CONFIG_PATH  pi_fast.yaml location (default: config/pi_fast.yaml).
# Exit:    0 ok | 2 dependency install failed | 3 still missing key deps after bootstrap.
#          A failed pi install is a WARN only; it never changes the exit code.
set -euo pipefail

REPO="${1:-$PWD}"
VENV="${ANETA_VENV:-$HOME/.cache/aneta-run-venv}"

# Venv layout differs by OS: POSIX venvs use bin/python, Windows venvs use Scripts/python.exe.
venv_python() {
  if [ -x "$VENV/bin/python" ]; then echo "$VENV/bin/python"
  elif [ -x "$VENV/Scripts/python.exe" ]; then echo "$VENV/Scripts/python.exe"
  else echo "$VENV/bin/python"; fi
}

# Print a command that really runs a supported Python 3, or fail. Order: ANETA_PYTHON (explicit
# override), then 3.12 (the version the pinned numpy<2 has wheels for; 3.14 fails to build it),
# then any other Python >= 3.12.7 (pyproject requires-python). "python3" on Windows is often the
# Microsoft Store stub, which is on PATH but does not run, so every candidate is probed before use.
python_ok() {  # $1.. = command; exit 0 only if it runs and is >= 3.12.7
  "$@" -c "import sys; sys.exit(0 if sys.version_info >= (3,12,7) else 1)" >/dev/null 2>&1
}
base_python() {
  local cand
  local -a parts
  if [ -n "${ANETA_PYTHON:-}" ]; then
    if python_ok $ANETA_PYTHON; then echo "$ANETA_PYTHON"; return 0; fi
    echo "aneta-runner: WARN ANETA_PYTHON='$ANETA_PYTHON' is not a Python >= 3.12.7 that runs; ignoring it." >&2
  fi
  for cand in python3.12 "py -3.12" python3 python "py -3"; do
    read -r -a parts <<< "$cand"
    if command -v "${parts[0]}" >/dev/null 2>&1 && python_ok "${parts[@]}"; then echo "$cand"; return 0; fi
  done
  return 1
}

PYBIN="$(venv_python)"

# Key modules that must import for the core pipeline (screening/consolidation/filter).
# NB: import importlib.util explicitly — "import importlib" alone does NOT bind the .util
# submodule on a clean interpreter, which would make find_spec raise AttributeError.
CORE_CHECK='import importlib.util,sys
mods=("openai","pydantic","dotenv","yaml","bibtexparser","openpyxl","fitz","lancedb","duckdb","pandas","requests")
missing=[m for m in mods if importlib.util.find_spec(m) is None]
sys.exit(1 if missing else 0)'

import_ok() { "$1" -c "$CORE_CHECK" >/dev/null 2>&1; }

need_bootstrap=1
if [ -x "$PYBIN" ] && import_ok "$PYBIN"; then
  need_bootstrap=0
fi

if [ "$need_bootstrap" = "1" ]; then
  echo "aneta-runner: no working interpreter at $PYBIN — bootstrapping..." >&2
  if [ ! -x "$PYBIN" ]; then
    BASE_CMD="$(base_python || true)"
    if [ -z "$BASE_CMD" ]; then
      echo "aneta-runner: ERROR no Python >= 3.12.7 that runs (tried python3.12, py -3.12, python3, python, py -3; the Windows Store stub does not count). Set ANETA_PYTHON." >&2
      exit 2
    fi
    read -r -a BASE <<< "$BASE_CMD"
    "${BASE[@]}" -m venv "$VENV" >&2 || { echo "aneta-runner: ERROR could not create venv at $VENV." >&2; exit 2; }
    PYBIN="$(venv_python)"
  fi
  "$PYBIN" -m pip install --quiet --upgrade pip >&2 || true
  if [ -f "$REPO/requirements.txt" ]; then
    "$PYBIN" -m pip install --quiet -r "$REPO/requirements.txt" >&2 \
      || echo "aneta-runner: WARN requirements.txt install had issues; continuing with explicit deps." >&2
  fi
  # Known core deps (LLM clients, parsing, excel, pdf text, data stack). Heavy/optional
  # stacks (docling, playwright, undetected_chromedriver) are installed on demand, not here.
  "$PYBIN" -m pip install --quiet \
      openai google-genai google-generativeai pydantic aiohttp python-dotenv pyyaml \
      bibtexparser chardet openpyxl markdownify scholarly json-repair pymupdf \
      "lancedb>=0.19.0,<0.21.0" duckdb "pandas>=2.2.3,<3.0.0" "numpy>=1.20.1,<2.0.0" requests \
      "wrapt>=1.16" "setuptools<81" >&2 \
    || { echo "aneta-runner: ERROR installing core dependencies (see pip output above)." >&2; exit 2; }
fi

# pi CLI for the pi_fast harness. Only needed when config/pi_fast.yaml declares clients.
# The npm package is @earendil-works/pi-coding-agent (the older @mariozechner/* name is deprecated).
# A failed install is a warning, not a bootstrap failure: the Python core still works without pi.
PI_NPM_PACKAGE="${PI_NPM_PACKAGE:-@earendil-works/pi-coding-agent}"
pi_in_use() {
  local cfg="${PI_FAST_CONFIG_PATH:-$REPO/config/pi_fast.yaml}"
  [ -f "$cfg" ] && grep -qE '^[[:space:]]*-[[:space:]]*id:' "$cfg"
}
ensure_pi() {
  local pi_bin="${PI_BIN:-pi}"
  if command -v "$pi_bin" >/dev/null 2>&1; then return 0; fi
  if ! command -v npm >/dev/null 2>&1; then
    echo "aneta-runner: WARN pi CLI missing and npm not found. Install Node.js, then: npm install -g $PI_NPM_PACKAGE" >&2
    return 0
  fi
  echo "aneta-runner: installing pi CLI ($PI_NPM_PACKAGE) for the pi_fast harness..." >&2
  npm install -g "$PI_NPM_PACKAGE" >&2 \
    || echo "aneta-runner: WARN pi install failed. Retry: npm install -g $PI_NPM_PACKAGE" >&2
}
if ! import_ok "$PYBIN"; then
  echo "aneta-runner: ERROR — $PYBIN still missing key deps after bootstrap (see CORE_CHECK in this script)." >&2
  exit 3
fi

# Runs after the Python check, so a broken venv never leaves a half-set-up pi behind.
# Known gap: enabled: false in a pi_fast.yaml client still counts as "in use" here.
if pi_in_use; then ensure_pi; fi

echo "$PYBIN"
