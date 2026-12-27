#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
jar="${TLA_TOOLS_JAR:-$work/tla2tools.jar}"
if [[ ! -f "$jar" ]]; then
  if [[ "${TLA_DOWNLOAD:-0}" != 1 ]]; then
    echo "TLC JAR unavailable; set TLA_TOOLS_JAR or TLA_DOWNLOAD=1" >&2
    exit 2
  fi
  curl --fail --location --retry 2 --max-time 90 \
    https://github.com/tlaplus/tlaplus/releases/download/v1.7.4/tla2tools.jar --output "$jar"
fi
# Match the existing Embers revocation research's pinned TLC release.
printf '%s  %s\n' 936a262061c914694dfd669a543be24573c45d5aa0ff20a8b96b23d01e050e88 "$jar" | sha256sum --check --status
python3 integrated_reference.py | tee "$work/python.log"
run_tlc() {
  local metadata
  metadata="$(mktemp -d "$work/tlc.XXXXXXXX")"
  java -Xmx512m -jar "$jar" -workers 1 -metadir "$metadata" -config "$1" DarhIntegrated.tla
}
run_tlc DarhIntegrated.cfg | tee "$work/checked.log"
grep -Fxq 'Model checking completed. No error has been found.' "$work/checked.log"
python3 - "$work/python.log" "$work/checked.log" <<'PY'
import re, sys
from pathlib import Path
p, t = (Path(x).read_text() for x in sys.argv[1:])
expected = int(re.search(r"CHECKED_STATE_COUNT=(\d+)", p).group(1))
actual = int(re.search(r"([\d,]+) distinct states found, 0 states left on queue", t).group(1).replace(",", ""))
assert expected == actual, (expected, actual)
print(f"PASS: TLC and Python agree on {actual} distinct states")
PY
expect_trace() {
  local policy="$1" invariant="$2" status=0 cfg="$work/$1-$2.cfg" log="$work/$1-$2.log"
  sed "s/^CONSTANT Policy = \"checked\"$/CONSTANT Policy = \"$policy\"/" DarhIntegrated.cfg > "$cfg"
  grep -Fxq "CONSTANT Policy = \"$policy\"" "$cfg"
  if [[ "$invariant" != IntegratedSound ]]; then
    printf '\nINVARIANT %s\n' "$invariant" >> "$cfg"
  fi
  run_tlc "$cfg" > "$log" 2>&1 || status=$?
  if [[ "$status" != 12 ]] || ! grep -Fxq "Error: Invariant $invariant is violated." "$log"; then
    echo "Unexpected TLC result for $policy/$invariant (exit $status)" >&2
    cat "$log" >&2
    exit 1
  fi
  echo "PASS: $policy produced $invariant counterexample"
  cat "$log"
}
for fault in cached noInvalidate omitRoot ignoreSecond wrapped lateAdmission; do
  expect_trace "$fault" IntegratedSound
done
expect_trace checked NoReviewWitness
expect_trace checked NoDualActiveWitness
expect_trace checked NoABAWitness

