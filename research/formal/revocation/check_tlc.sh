#!/usr/bin/env bash
set -euo pipefail

# Stable TLC 1.7.4; verify the binary before executing it.
EXPECTED_SHA256=936a262061c914694dfd669a543be24573c45d5aa0ff20a8b96b23d01e050e88
RELEASE_URL=https://github.com/tlaplus/tlaplus/releases/download/v1.7.4/tla2tools.jar
MODEL_DIR="$(cd "$(dirname "$0")" && pwd)"
JAR="$MODEL_DIR/.tools/tla2tools-1.7.4.jar"
if printenv TLA_TOOLS_JAR >/dev/null 2>&1; then JAR="$(printenv TLA_TOOLS_JAR)"; fi

if ! command -v java >/dev/null 2>&1; then
  echo "Java 11+ is required" >&2
  exit 1
fi
if [[ ! -f "$JAR" ]]; then
  if [[ "$(printenv TLA_DOWNLOAD || true)" != "1" ]]; then
    echo "No TLC JAR found at $JAR. Run: TLA_DOWNLOAD=1 bash check_tlc.sh" >&2
    exit 1
  fi
  mkdir -p "$(dirname "$JAR")"
  curl --fail --location --retry 2 --max-time 90 "$RELEASE_URL" --output "$JAR"
fi
printf '%s  %s\n' "$EXPECTED_SHA256" "$JAR" | sha256sum --check --status || {
  echo "TLC JAR SHA-256 mismatch: aborting" >&2
  exit 1
}
cd "$MODEL_DIR"
mkdir -p .check-logs
java -Xmx512m -jar "$JAR" -deadlock -workers 1 -config RevocationSafe.cfg RevocationSafe.tla | tee .check-logs/safe.log
if java -Xmx512m -jar "$JAR" -deadlock -workers 1 -config RevocationBuggy.cfg RevocationBuggy.tla >.check-logs/buggy.log 2>&1; then
  echo "Unexpectedly passed: vulnerable model produced no violation" >&2
  exit 1
fi
if ! grep -q 'Invariant NoLateCommit is violated' .check-logs/buggy.log; then
  echo "Buggy model errored without the expected NoLateCommit violation" >&2
  cat .check-logs/buggy.log
  exit 1
fi
python3 check_mutations.py --self-test
python3 check_mutations.py "$JAR"
echo "PASS: corrected TLA+ invariants; broken model and three guard mutants produced expected counterexamples"

# The section model explicitly stutters at full reuse. Keep deadlock checking on.
section_tlc() {
  java -Xmx512m -jar "$JAR" -workers 1 -config "$1" SectionRelease.tla
}
section_tlc SectionRelease.cfg | tee .check-logs/section-safe.log

# Exit 12 is an invariant violation in the pinned TLC. A parse failure,
# another invariant or a missing witness must fail the entire check.
expect_section_trace() {
  local fault="$1" expected="$2" label="$3" status=0
  local cfg=".check-logs/section-$label.cfg" log=".check-logs/section-$label.log"
  sed "s/^CONSTANT Fault = \"none\"$/CONSTANT Fault = \"$fault\"/" SectionRelease.cfg > "$cfg"
  grep -Fxq "CONSTANT Fault = \"$fault\"" "$cfg"
  if [[ "$fault" == none ]]; then
    printf '\nINVARIANT %s\n' "$expected" >> "$cfg"
  fi
  section_tlc "$cfg" > "$log" 2>&1 || status=$?
  if [[ "$status" != 12 ]] || ! grep -Fxq "Error: Invariant $expected is violated." "$log"; then
    echo "Unexpected TLC result for $label (exit $status, expected $expected)" >&2
    cat "$log" >&2
    exit 1
  fi
  echo "PASS: section $label produced $expected trace"
}

for fault in localOnly cancelIsDrain skipCopy staleAck; do
  expect_section_trace "$fault" NoOldEffect "$fault"
done
expect_section_trace none NoPartialWitness partial
expect_section_trace none NoSharedWitness shared
