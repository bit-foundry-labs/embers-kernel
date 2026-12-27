#!/bin/sh
set -eu
cd "$(dirname "$0")"
python3 darh_reference.py
python3 frame_reference.py
python3 export_cases.py
if ! command -v rustc >/dev/null 2>&1; then
  echo "BLOCKED: Rust compiler not installed; no Rust result claimed." >&2
  exit 2
fi
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT HUP INT TERM
rustc --version
rustc --edition=2021 -D warnings frame_reference.rs -o "$tmp/frame_reference"
"$tmp/frame_reference" frame_cases.tsv
