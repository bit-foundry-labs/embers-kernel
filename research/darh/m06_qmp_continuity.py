#!/usr/bin/env python3
"""Mocked-QMP single-launch lifecycle experiment. No QEMU or guest is run."""
import argparse
from dataclasses import dataclass, replace
import json
from pathlib import Path
import sys
from collections import deque
from unittest.mock import patch
from uuid import UUID

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
try:
    import check_active_pte_qmp as qmp_module
    from check_active_pte_qmp import Qmp
finally:
    sys.path.pop(0)


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


class Continuity:
    """Conservative observation policy, not an authenticated boot identity."""

    def __init__(self, expected):
        require(type(expected) is UUID and expected.int != 0, "unknown expected UUID")
        self.expected = str(expected)
        self.phase = "prelaunch"
        self.events = []

    def verify(self, ok, reason):
        if not ok:
            self.phase = "invalid"
            raise ValueError(reason)

    def event(self, record):
        name = record["event"]
        self.events.append(name)
        allowed = {"starting": "RESUME", "stopping": "STOP"}
        self.verify(self.phase in allowed and name == allowed[self.phase], "unexpected lifecycle event")
        # Each expected transition must be observed exactly once.
        self.phase = {"starting": "resumed", "stopping": "stopped"}[self.phase]

    def uuid(self, value):
        self.verify(value == {"UUID": self.expected}, "UUID mismatch")

    def status(self, value, running, state):
        self.verify(type(value) is dict and value.get("running") is running and value.get("status") == state,
                    "unexpected run state")

    def start(self, status):
        self.verify(self.phase == "prelaunch", "unexpected start phase")
        self.status(status, False, "prelaunch")
        self.phase = "starting"

    def running(self, status):
        self.verify(self.phase == "resumed", "missing RESUME")
        self.status(status, True, "running")
        self.phase = "running"

    def stop(self):
        self.verify(self.phase == "running", "unexpected stop phase")
        self.phase = "stopping"

    def paused(self, status):
        self.verify(self.phase == "stopped", "missing STOP")
        self.status(status, False, "paused")
        self.phase = "capturing"

    def finish(self, status, final_uuid):
        self.verify(self.phase == "capturing", "unexpected finish phase")
        self.status(status, False, "paused")
        self.uuid(final_uuid)
        self.verify(self.events == ["RESUME", "STOP"], "unexpected event history")
        self.phase = "observed"
        return tuple(self.events)


def observe_mock(path, expected):
    """Protocol rehearsal; no serial, physical reads or actual launch binding."""
    guard = Continuity(expected)
    qmp = Qmp(path, event_handler=guard.event)
    try:
        guard.uuid(qmp.execute("query-uuid"))
        guard.start(qmp.execute("query-status"))
        qmp.execute("cont")
        guard.running(qmp.execute("query-status"))
        guard.stop()
        qmp.execute("stop")
        guard.paused(qmp.execute("query-status"))
        # A pair of read-only queries stands in for the observation interval.
        guard.uuid(qmp.execute("query-uuid"))
        final_status = qmp.execute("query-status")
        final_uuid = qmp.execute("query-uuid")
        return guard.finish(final_status, final_uuid)
    finally:
        qmp.close()


@dataclass(frozen=True)
class Step:
    command: str
    result: object
    before: tuple = ()
    after: tuple = ()
    disconnect: bool = False
    bad_id: bool = False


class ScriptedSocket:
    """In-memory QMP peer: exercises real JSON framing, no network socket."""

    def __init__(self, steps):
        self.steps = deque(steps)
        self.pending = deque()
        self.closed = False
        self.file_closed = False
        self.stream = self.Stream(self)
        self.send({"QMP": {"version": {}, "capabilities": []}})

    def send(self, value):
        self.pending.append(json.dumps(value).encode("ascii") + b"\r\n")

    def settimeout(self, timeout):
        require(timeout == 5.0, "unexpected socket timeout")

    def connect(self, path):
        require(path == "mock-qmp", "unexpected mock path")

    def makefile(self, mode, buffering):
        require(mode == "rwb" and buffering == 0, "unexpected stream settings")
        return self.stream

    def close(self):
        self.closed = True

    class Stream:
        def __init__(self, peer):
            self.peer = peer

        def close(self):
            self.peer.file_closed = True

        def readline(self):
            return self.peer.pending.popleft() if self.peer.pending else b""

        def write(self, raw):
            require(raw.endswith(b"\r\n"), "invalid QMP request framing")
            request = json.loads(raw)
            require(self.peer.steps, "unexpected mock request")
            step = self.peer.steps.popleft()
            require(request["execute"] == step.command, "unexpected mock command")
            if not step.disconnect:
                self.events(step.before)
                self.peer.send({"return": step.result,
                                "id": request["id"] + int(step.bad_id)})
                self.events(step.after)
            return len(raw)

        def events(self, names):
            for event in names:
                self.peer.send({"event": event,
                                "timestamp": {"seconds": 0, "microseconds": 0}})


def replay(steps, expected, reason=None):
    peer = ScriptedSocket(steps)
    with patch.object(qmp_module.socket, "socket", return_value=peer):
        try:
            result = observe_mock("mock-qmp", expected)
        except ValueError as exc:
            require(reason is not None and str(exc) == reason, f"wrong rejection: {exc}")
        else:
            require(reason is None and result == ("RESUME", "STOP") and not peer.steps,
                    f"negative control accepted: {reason}")
    require(peer.closed and peer.file_closed, "mock connection not closed")


def self_test():
    expected = UUID("f9bef9e7-4df3-4a03-a590-a80e8fe540cb")
    same = {"UUID": str(expected)}
    wrong = {"UUID": str(UUID(int=2))}
    before = {"running": False, "status": "prelaunch"}
    running = {"running": True, "status": "running"}
    paused = {"running": False, "status": "paused"}
    steps = [
        Step("qmp_capabilities", {}), Step("query-uuid", same),
        Step("query-status", before), Step("cont", {}, before=("RESUME",)),
        Step("query-status", running), Step("stop", {}, before=("STOP",)),
        Step("query-status", paused), Step("query-uuid", same),
        Step("query-status", paused), Step("query-uuid", same),
    ]

    def change(index, **changes):
        copy = list(steps)
        copy[index] = replace(copy[index], **changes)
        return copy

    replay(steps, expected)
    late = change(3, before=(), after=("RESUME",))
    late[5] = replace(late[5], before=(), after=("STOP",))
    replay(late, expected)
    controls = [
        (change(0, before=("RESET",)), "unexpected lifecycle event"),
        (change(1, result=wrong), "UUID mismatch"),
        (change(2, result=paused), "unexpected run state"),
        (change(3, before=()), "missing RESUME"),
        (change(3, before=("RESUME", "RESUME")), "unexpected lifecycle event"),
        (change(3, before=("RESET", "RESUME")), "unexpected lifecycle event"),
        (change(4, before=("RESET",)), "unexpected lifecycle event"),
        (change(4, before=("STOP",)), "unexpected lifecycle event"),
        (change(4, before=(None,)), "unexpected lifecycle event"),
        (change(4, result=paused), "unexpected run state"),
        (change(4, result={"running": 1, "status": "running"}), "unexpected run state"),
        (change(5, before=()), "missing STOP"),
        (change(5, before=("STOP", "STOP")), "unexpected lifecycle event"),
        (change(6, result=running), "unexpected run state"),
        (change(7, before=("RESUME",)), "unexpected lifecycle event"),
        (change(7, result=wrong), "UUID mismatch"),
        (change(8, before=("SHUTDOWN",)), "unexpected lifecycle event"),
        (change(8, before=("GUEST_PANICKED",)), "unexpected lifecycle event"),
        (change(8, before=("UNRECOGNIZED",)), "unexpected lifecycle event"),
        (change(8, result=running), "unexpected run state"),
        (change(9, before=("RESET",)), "unexpected lifecycle event"),
        (change(9, result=wrong), "UUID mismatch"),
        (change(9, disconnect=True), "QMP socket closed"),
    ]
    for transcript, reason in controls:
        replay(transcript, expected, reason)
    # A bad response id is an independent refusal from reused QMP framing.
    replay(change(7, bad_id=True), expected, "QMP response ID mismatch")
    for invalid in (None, UUID(int=0), str(expected)):
        try:
            Continuity(invalid)
        except ValueError as exc:
            require(str(exc) == "unknown expected UUID", "wrong identity rejection")
        else:
            raise AssertionError("invalid expected UUID accepted")
    # The optional observer must not change existing callers' behavior.
    peer = ScriptedSocket([Step("qmp_capabilities", {}, before=("RESET",)),
                           Step("query-uuid", same)])
    with patch.object(qmp_module.socket, "socket", return_value=peer):
        legacy = Qmp("mock-qmp")
        try:
            require(legacy.execute("query-uuid") == same, "legacy framing changed")
        finally:
            legacy.close()
    require(peer.closed and peer.file_closed and not peer.steps, "legacy mock cleanup")
    print(f"QMP continuity: 2 positive, {len(controls)+4} rejected; legacy framing passed (mock transport only)")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test", action="store_true", required=True)
    parser.parse_args()
    self_test()


if __name__ == "__main__":
    main()
