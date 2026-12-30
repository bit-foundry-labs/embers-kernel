# M06: QMP launch continuity rehearsal (host-only)

Refs #110, #164. Complements (does not replace or modify) the contributor's
same-launch reconciliation in #163. This experiment studies the collector
assumption upstream of ownership reconciliation, not the numeric oracle itself.

## Gap

The existing QMP wrapper checks response IDs but skips asynchronous events.
The inherited capture collector observes one UUID and several paused samples;
a reset can preserve the VM UUID. Agreement among reports is insufficient
to establish a single boot. QMP event delivery is asynchronous and some events
can be coalesced or delayed; see the [QMP specification](https://www.qemu.org/docs/master/interop/qmp-spec.html)
and [QMP reference](https://www.qemu.org/docs/master/interop/qemu-qmp-ref.html).

## Proposed collector protocol (not yet executed on QEMU)

1. A trusted supervisor creates a new private QEMU process, VM UUID and
   private exclusive QMP/serial channels. Start from a fresh ISO with
   no restored state or migration, `-S` and no automatic reboot. The host
   fixes the expected identity before observing any guest output. QEMU's
   [managed startup documentation](https://www.qemu.org/docs/master/system/managed-startup.html)
   describes the before-guest-execution pause; pin and verify the actual
   CI QEMU version before relying on its commands/events.
2. Subscribe to events during negotiation and verify the expected UUID and
   initial nonrunning prelaunch state. Expect exactly one RESUME in a
   supervisor-authorized start phase and a running status.
3. Collect serial only from that process. Before performing the paused
   read-only observations, expect exactly one STOP in the requested stop
   phase and verify paused status. Keep observing the same QMP connection
   and check UUID and nonrunning state again at the final boundary.
4. Treat resets, extra starts/stops, other unexpected lifecycle events,
   missing responses, malformed or mismatched state, connection loss and
   ambiguous continuity as failure. On failure no valid capture is issued;
   relaunch from a fresh independent identity instead of relabeling data.
5. A later increment must bind raw map, original claims, temporary ledger,
   retained registry and protected inventory to this independently fixed
   process/boot identity. Count the temporary slots within their backing.

The prototype rehearses only the QMP event and command observation sequence
with a scripted in-memory transport. It reuses actual QMP framing and response
ID checks; the new optional event handler preserves legacy behavior, is
installed before negotiation, and propagates refusal. It has no production
caller, does not change the current inherited capture, and does not create
a QEMU process or perform guest reads, writes or privileged transitions.

## Evidence and limits

Run from the repository root:

```sh
python3 -B -S -E research/darh/m06_qmp_continuity.py --self-test
python3 -B -S -E -O research/darh/m06_qmp_continuity.py --self-test
python3 -B -S -E scripts/check_active_pte_qmp.py --self-test
```

Local Python 3.12: two positive event-order cases, 27 reason-specific
negative controls and a legacy framing test passed in both modes. Three
temporary defects (discard events, ignore RESET, ignore UUID mismatch)
caused the test to fail. The existing active-PTE checker self-test passed.
The executor cannot create UNIX sockets and QEMU is unavailable locally;
therefore this is an in-memory transport experiment, not a live QMP test.

Remaining: check event delivery/order on pinned QEMU with a real private
process and deliberately injected lifecycle disruptions in emulator-only
testing. A final query response is not proof that no delayed or unseen
event exists. QMP observations alone cannot authenticate the host, establish
exclusive process/channel control, prove boot continuity across a reconnect,
or rule out an unobserved reset. Real process/transport continuity,
event-barrier assumptions, serial loss detection, per-observation identity
binding, and actual capture provenance require separate evidence and review.
No physical ownership, full live owner inventory, candidate-root survival,
stack last use, hardware assurance or reclamation is established.
#110 Section D remains blocked.
