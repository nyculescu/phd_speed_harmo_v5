"""External CPU guard (v5b2/ops/cpu_watch.py): the /proc readers on real child processes, and the pause and resume order on a scripted machine.
No SUMO; main() runs against stand-ins for its clock, process table and signals, so nothing outside the test is signalled.
"""
from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
import uuid
from types import SimpleNamespace

import pytest

from v5b2.ops import cpu_watch as cw

STOP, CONT = signal.SIGSTOP, signal.SIGCONT


class Machine:
    """One utilisation per 5-s reading, a process table (oldest first), and every signal main() sends."""

    def __init__(self, monkeypatch, util, procs, stopped=(), unit=True, events=None):
        self.t, self.util, self.procs, self.stopped, self.unit = 0.0, list(util), list(procs), set(stopped), unit
        self.events = events or {} # time -> function(self), run before that reading
        self.sent, self.handlers = [], []
        monkeypatch.setattr(cw, "cpu_util", self.read)
        monkeypatch.setattr(cw, "jobs", lambda pattern: list(self.procs))
        monkeypatch.setattr(cw, "_stopped", lambda pid: pid in self.stopped)
        monkeypatch.setattr(cw, "unit_active", lambda unit: self.unit)
        monkeypatch.setattr(cw, "time", SimpleNamespace(time=lambda: self.t, strftime=lambda fmt: f"t={self.t:.0f}"))
        monkeypatch.setattr(cw, "os", SimpleNamespace(kill=self.kill, getpid=os.getpid))
        monkeypatch.setattr(cw, "signal", SimpleNamespace(SIGSTOP=STOP, SIGCONT=CONT, SIGTERM=signal.SIGTERM,
                                                           signal=lambda sig, fn: self.handlers.append((sig, fn))))

    def read(self) -> float:
        self.t += 5.0
        if self.t in self.events:
            self.events[self.t](self)
        if not self.util:
            raise KeyboardInterrupt # what _stop raises on SIGTERM
        return self.util.pop(0)

    def kill(self, pid: int, sig) -> None:
        if pid not in self.procs:
            raise ProcessLookupError(pid)
        self.sent.append((self.t, pid, sig))
        (self.stopped.add if sig == STOP else self.stopped.discard)(pid)


def end(m: Machine) -> None:
    m.procs, m.unit = [], False


def run(argv=()) -> int:
    return cw.main(["--pattern", "x", "--unit", "u", *argv])


def test_newest_paused_first_and_earliest_paused_resumed_first(monkeypatch):
    """CPU above 90 % for 2 min pauses the newest job, then one more every 30 s; 30 s at or below 87 % resumes one per 30 s."""
    m = Machine(monkeypatch, [0.95] * 37 + [0.50] * 30, [11, 12, 13], events={300.0: end})
    assert run() == 0
    assert m.sent == [(125.0, 13, STOP), (155.0, 12, STOP), (185.0, 11, STOP), (220.0, 13, CONT), (250.0, 12, CONT), (280.0, 11, CONT)]
    assert m.t == 300.0


def test_no_pause_before_two_minutes_or_at_the_limit(monkeypatch):
    m = Machine(monkeypatch, [0.95] * 23 + [0.90] * 40, [11, 12], events={300.0: end})
    assert run() == 0
    assert m.sent == []


def test_no_resume_inside_the_margin(monkeypatch):
    """0.88 is under the limit but above limit - margin, so a paused job stays paused until the guard exits."""
    m = Machine(monkeypatch, [0.95] * 25 + [0.88] * 30, [11, 12])
    assert run() == 0
    assert m.sent == [(125.0, 12, STOP), (280.0, 12, CONT)] # the second is the resume on exit


def test_exit_resumes_everything_it_paused(monkeypatch):
    m = Machine(monkeypatch, [0.95] * 31, [11, 12, 13])
    assert run() == 0
    assert m.sent == [(125.0, 13, STOP), (155.0, 12, STOP), (160.0, 13, CONT), (160.0, 12, CONT)]
    assert m.stopped == set()
    assert m.handlers == [(signal.SIGTERM, cw._stop)]
    with pytest.raises(KeyboardInterrupt):
        cw._stop()


def test_jobs_left_paused_by_an_earlier_guard_are_adopted(monkeypatch):
    m = Machine(monkeypatch, [0.50] * 20, [21, 22], stopped={22}, events={60.0: end})
    assert run() == 0
    assert m.sent == [(35.0, 22, CONT)]


def test_cpu_limit_option_lowers_the_limit(monkeypatch):
    util = [0.50] * 26
    m = Machine(monkeypatch, list(util), [11, 12])
    run(["--cpu-limit", "0.4"])
    assert m.sent[0] == (125.0, 12, STOP)
    m = Machine(monkeypatch, list(util), [11, 12])
    run()
    assert m.sent == []


def test_cpu_limit_zero_is_refused(monkeypatch):
    """At HEAD 07cb891 a zero limit read as "not given" and the guard ran at 0.90."""
    m = Machine(monkeypatch, [0.95] * 40, [11, 12])
    with pytest.raises(ValueError, match="cpu_limit"):
        run(["--cpu-limit", "0"])
    assert m.sent == [] and m.handlers == []
    assert m.t == 0.0 # refused before the first 5-s reading


def test_a_paused_job_that_ended_is_forgotten(monkeypatch):
    m = Machine(monkeypatch, [0.95] * 26 + [0.89] * 4, [11, 12], events={130.0: lambda m: m.procs.remove(12)})
    assert run() == 0
    assert m.sent == [(125.0, 12, STOP)] # no signal to the dead pid, at resume or at exit


def test_a_paused_job_that_ends_just_before_the_exit_does_not_stop_the_exit(monkeypatch):
    m = Machine(monkeypatch, [0.95] * 25, [11, 12], events={130.0: lambda m: m.procs.remove(12)})
    assert run() == 0
    assert m.sent == [(125.0, 12, STOP)]


def test_unit_active_asks_systemd(monkeypatch):
    asked = []

    def systemctl(cmd, **kw):
        asked.append(cmd)
        return SimpleNamespace(returncode=0 if cmd[-1] == "r1-chain" else 3)

    monkeypatch.setattr(cw, "subprocess", SimpleNamespace(run=systemctl))
    assert cw.unit_active("r1-chain") and not cw.unit_active("ended")
    assert asked[0] == ["systemctl", "--user", "is-active", "-q", "r1-chain"]


def test_runs_until_the_unit_is_inactive_and_no_job_is_left(monkeypatch):
    def jobs_end(m):
        m.procs = []

    def unit_ends(m):
        m.unit = False

    m = Machine(monkeypatch, [0.50] * 40, [11], events={50.0: jobs_end, 100.0: unit_ends})
    assert run() == 0
    assert m.t == 100.0
    m = Machine(monkeypatch, [0.50] * 40, [11], events={50.0: unit_ends, 100.0: jobs_end})
    assert run() == 0
    assert m.t == 100.0


def test_cpu_util_is_the_busy_share_between_two_readings(monkeypatch):
    lines = iter(["cpu  100 0 100 700 100 0 0 0 0 0\n", "cpu  190 0 100 705 105 0 0 0 0 0\n"])
    slept = []

    class Stat:
        def __init__(self, path):
            assert path == "/proc/stat"

        def __enter__(self):
            return SimpleNamespace(readline=lambda: next(lines))

        def __exit__(self, *a):
            return False

    monkeypatch.setattr(cw, "open", Stat, raising=False)
    monkeypatch.setattr(cw, "time", SimpleNamespace(sleep=slept.append))
    assert cw.cpu_util(5.0) == pytest.approx(0.9) # idle + iowait rose by 10 of 100 ticks
    assert slept == [5.0]


def sleeper(marker: str) -> subprocess.Popen:
    return subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)", marker])


def wait_for(cond, limit: float = 5.0) -> bool:
    end_at = time.monotonic() + limit
    while time.monotonic() < end_at:
        if cond():
            return True
        time.sleep(0.01)
    return cond()


def test_jobs_lists_matching_processes_oldest_first():
    marker = f"cpu_watch_test_{uuid.uuid4().hex}"
    procs = []
    try:
        for _ in range(3):
            procs.append(sleeper(marker))
            time.sleep(0.05) # start times have a 10-ms tick
        assert cw.jobs(marker) == [p.pid for p in procs]
        assert cw.jobs(f"cpu_watch_test_{uuid.uuid4().hex}") == []
    finally:
        for p in procs:
            p.kill()
            p.wait()


def test_jobs_leaves_out_itself_and_processes_that_ended(monkeypatch):
    p = sleeper("x")
    try:
        out = f"{os.getpid()}\n{p.pid}\n999999999\n"
        monkeypatch.setattr(cw, "subprocess", SimpleNamespace(run=lambda *a, **k: SimpleNamespace(stdout=out)))
        assert cw.jobs("anything") == [p.pid]
    finally:
        p.kill()
        p.wait()


def test_stopped_reads_the_process_state():
    p = sleeper("x")
    try:
        assert not cw._stopped(p.pid)
        os.kill(p.pid, STOP)
        assert wait_for(lambda: cw._stopped(p.pid))
        os.kill(p.pid, CONT)
        assert wait_for(lambda: not cw._stopped(p.pid))
    finally:
        p.kill()
        p.wait()
    assert not cw._stopped(p.pid) # gone
