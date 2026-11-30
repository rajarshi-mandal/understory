#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
py() { uv run --project research python "$@"; }

py research/invasion/01_fetch_sources.py "$@"
py research/invasion/02_build_towns.py
py research/invasion/03_build_networks.py
py research/invasion/04_build_panel.py
Rscript research/invasion/05_fit_models.R
Rscript research/invasion/06_evaluate.R
Rscript research/invasion/07_figures.R
py research/invasion/08_export_outputs.py
