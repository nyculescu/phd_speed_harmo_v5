"""Wave 4 of the v5b2 audit (2026-11-30), the author's decisions V740 (a job refused for a fatal health code is not retried) and
V737 (new configurations set the "built" keys). No simulation: the batch runners get a stand-in pool."""
import re
import sys
from concurrent.futures.process import BrokenProcessPool
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT / "analysis/planb", ROOT / "analysis/round1", ROOT / "analysis/round2"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))
import cma2 # noqa: E402
import cmab # noqa: E402
import common1 # noqa: E402
import mpcf # noqa: E402
import pb # noqa: E402

Q = 5300.0


def refusal(name: str, seed: int) -> RuntimeError:
    """The error with which common1.healthy refuses a row that has a fatal health code."""
    health = {"status": "FAIL", "fatal": ["H-R1"], "first_fail": [["H-R1", 600.0, "vehicles lost"]], "log": f"/rd/r_{seed}.sumo.log"}
    with pytest.raises(RuntimeError) as e:
        common1.healthy({"name": name, "q": Q, "seed": seed, "health": health})
    return e.value


def metrics(seed: int) -> dict:
    return {"q": Q, "seed": seed, "all_delay": 1.0, "ctrl_log": [{"x": [0.0], "a": 0, "y": 1.0, "t": 400}]}


class Runner:
    """A batch runner that plays one script per call: a run's row is yielded, an exception is raised in its place."""

    def __init__(self, *scripts):
        self.scripts, self.calls = list(scripts), []

    def __call__(self, jobs: list, workers: int):
        self.calls.append([(j[0], j[2], j[3]) for j in jobs])
        script = self.scripts.pop(0) if self.scripts else {}
        for j in jobs:
            x = script.get(j[0])
            if isinstance(x, BaseException):
                raise x
            if x != "lost":
                yield (j[0], j[2], j[3]), metrics(j[3])
        if "end" in script:
            raise script["end"]


SEEDS = (7_480_001, 7_480_002)


def fill(tmp_path, runner) -> dict:
    cache = {}
    cma2.fill({"a": {}, "b": {}, "c": {}}, [(Q, s) for s in SEEDS], cache, tmp_path / "runs.jsonl", "rd", 2, runner)
    return cache


def test_a_refusal_is_told_from_every_other_failure():
    assert cma2.refused(refusal("b", 7_480_001))
    assert not cma2.refused(RuntimeError("1 of 6 runs failed, first b")) and not cma2.refused(BrokenProcessPool("a worker died"))
    assert not cma2.refused(ValueError("HEALTH FAIL b")) # only the refusal's own error type
    cma2.stop_refused(RuntimeError("1 of 6 runs failed, first b"))


def test_fill_stops_at_once_on_a_job_refused_for_its_health_and_names_it(tmp_path):
    """V740: before, the refused job ran ATTEMPTS times and the search ended with "runs still missing"."""
    runner = Runner({"b": refusal("b", SEEDS[0])})
    with pytest.raises(SystemExit) as e:
        fill(tmp_path, runner)
    assert re.fullmatch(r"stopped, not retried: HEALTH FAIL b 5300\.0 7480001: \['H-R1'\], first failures .*r_7480001\.sumo\.log", str(e.value))
    assert len(runner.calls) == 1
    kept = [(r["name"], r["seed"]) for r in cma2.load(tmp_path / "runs.jsonl")]
    assert kept == [("a", s) for s in SEEDS] # the runs finished before it stay for the restart


def test_fill_still_retries_a_broken_pool_and_a_failed_run(tmp_path):
    runner = Runner({"b": BrokenProcessPool("a worker died")}, {"c": "lost", "end": RuntimeError("2 of 4 runs failed, first c")})
    cache = fill(tmp_path, runner)
    assert [len(c) for c in runner.calls] == [6, 4, 2] and runner.calls[2] == [("c", Q, s) for s in SEEDS]
    assert len(cache) == 6 == len(cma2.load(tmp_path / "runs.jsonl"))


def test_fill_gives_up_after_its_attempts_on_failures_that_are_not_refusals(tmp_path):
    runner = Runner(*[{"c": "lost", "end": RuntimeError("2 of 2 runs failed, first c")}] * cma2.ATTEMPTS)
    with pytest.raises(SystemExit, match=f"2 runs still missing after {cma2.ATTEMPTS} attempts"):
        fill(tmp_path, runner)
    assert len(runner.calls) == cma2.ATTEMPTS


def test_a_refusal_in_a_later_attempt_stops_too(tmp_path):
    runner = Runner({"b": BrokenProcessPool("a worker died")}, {"c": refusal("c", SEEDS[1])})
    with pytest.raises(SystemExit, match=r"stopped, not retried: HEALTH FAIL c 5300\.0 7480002: \['H-R1'\]"):
        fill(tmp_path, runner)
    assert len(runner.calls) == 2


@pytest.fixture
def data_run(tmp_path, monkeypatch):
    """MPC-F's data step on one condition: 4 schedules on each of the 40 fitting seeds."""
    monkeypatch.setattr(pb, "rule_cfg", lambda ctrl, cond: {"ctrl": ctrl, "cond": cond})
    return lambda runner: mpcf.run_data(tmp_path, [{"lv": 0}, {"lv": 5}], ["S"], 2, runner)


def test_the_data_runs_stop_at_once_on_a_job_refused_for_its_health_and_name_it(data_run, tmp_path):
    """V740, the second path: mpcf.run_data has its own retry loop."""
    bad = f"S|data0|{mpcf.FIT[3]}"
    runner = Runner({bad: refusal(bad, mpcf.FIT[3])})
    with pytest.raises(SystemExit) as e:
        data_run(runner)
    assert str(e.value).startswith(f"stopped, not retried: HEALTH FAIL {bad} 5300.0 {mpcf.FIT[3]}: ['H-R1']")
    assert len(runner.calls) == 1 and len(runner.calls[0]) == mpcf.SCHEDULES * len(mpcf.FIT)
    assert [r["seed"] for r in cma2.load(tmp_path / "data_runs.jsonl")] == mpcf.FIT[:3]


def test_the_data_runs_still_retry_a_broken_pool_and_a_failed_run(data_run, tmp_path):
    lost = f"S|data1|{mpcf.FIT[0]}"
    runner = Runner({f"S|data0|{mpcf.FIT[5]}": BrokenProcessPool("a worker died")}, {lost: "lost", "end": RuntimeError(f"1 of 155 runs failed, first {lost}")})
    samples = data_run(runner)
    n = mpcf.SCHEDULES * len(mpcf.FIT)
    assert [len(c) for c in runner.calls] == [n, n - 5, 1] and runner.calls[2] == [(lost, Q, mpcf.FIT[0])]
    assert len(samples) == n and len(cma2.load(tmp_path / "data_runs.jsonl")) == n


def test_the_data_runs_give_up_after_their_attempts_on_failures_that_are_not_refusals(data_run):
    lost = f"S|data1|{mpcf.FIT[0]}"
    runner = Runner(*[{lost: "lost", "end": RuntimeError(f"1 of 160 runs failed, first {lost}")}] * cma2.ATTEMPTS)
    with pytest.raises(SystemExit, match="1 data runs missing"):
        data_run(runner)
    assert len(runner.calls) == cma2.ATTEMPTS


class Future:
    def __init__(self, out):
        self.out = out

    def result(self):
        if isinstance(self.out, BaseException):
            raise self.out
        return self.out


class Pool:
    """Stands in for the process pool: a job's future holds the outcome planned for its name."""

    def __init__(self, outcomes: dict):
        self.outcomes, self.made, self.down = outcomes, 0, None

    def __call__(self, workers, **kw):
        self.made += 1
        return self

    def submit(self, fn, job: tuple) -> Future:
        return Future(self.outcomes.get(job[0], metrics(job[3])))

    def shutdown(self, wait: bool, cancel_futures: bool) -> None:
        self.down = (wait, cancel_futures)


def pooled(monkeypatch, mod, outcomes: dict) -> Pool:
    pool = Pool(outcomes)
    monkeypatch.setattr(mod, "ProcessPoolExecutor", pool)
    monkeypatch.setattr(mod, "as_completed", lambda futs: list(futs))
    return pool


JOBS = [(n, {}, Q, SEEDS[0], "rd") for n in "abc"]
RUNNERS = {"cma2": cma2, "cmab": cmab, "pb": pb}


@pytest.mark.parametrize("name", RUNNERS)
def test_a_batch_runner_skips_a_failed_run_and_raises_at_the_end(name, monkeypatch, capsys):
    """Unchanged by V740: a run that fails for another reason does not stop the batch, and a broken pool is passed on at once."""
    mod = RUNNERS[name]
    pool = pooled(monkeypatch, mod, {"b": ValueError("all_delay is None")})
    got = []
    with pytest.raises(RuntimeError, match="1 of 3 runs failed, first b"):
        for key, _ in mod.run_jobs(JOBS, 2):
            got.append(key[0])
    assert got == ["a", "c"] and pool.down == (True, True) and "FAILED b 5300.0 7480001" in capsys.readouterr().out
    pool = pooled(monkeypatch, mod, {"b": BrokenProcessPool("a worker died")})
    with pytest.raises(BrokenProcessPool):
        list(mod.run_jobs(JOBS, 2))
    assert pool.down == (True, True)


@pytest.mark.parametrize("name", RUNNERS)
def test_a_batch_runner_passes_a_health_refusal_on_at_once(name, monkeypatch, tmp_path):
    """V740 on the real runners: the refusal leaves run_jobs when its job finishes, the pool is shut down with its waiting jobs
    cancelled, and fill stops the search after one pool."""
    mod = RUNNERS[name]
    pool = pooled(monkeypatch, mod, {"b": refusal("b", SEEDS[0])})
    got = []
    with pytest.raises(RuntimeError, match=r"HEALTH FAIL b 5300\.0 7480001: \['H-R1'\]"):
        for key, _ in mod.run_jobs(JOBS, 2):
            got.append(key[0])
    assert got == ["a"] and pool.down == (True, True)
    pool = pooled(monkeypatch, mod, {"b": refusal("b", SEEDS[0])})
    with pytest.raises(SystemExit, match=r"stopped, not retried: HEALTH FAIL b 5300\.0 7480001: \['H-R1'\]"):
        cma2.fill({n: {} for n in "abc"}, [(Q, SEEDS[0])], {}, tmp_path / "runs.jsonl", "rd", 2, mod.run_jobs)
    assert pool.made == 1 and [r["name"] for r in cma2.load(tmp_path / "runs.jsonl")] == ["a"]


def test_the_rule_for_new_configurations_stands_under_method():
    """V737: every new configuration sets the "built" keys. CLAUDE.md is git-ignored, so a clone does not hold it."""
    if not (ROOT / "CLAUDE.md").is_file():
        pytest.skip("CLAUDE.md is not in this copy")
    text = (ROOT / "CLAUDE.md").read_text()
    method = text[text.index("## Method (binding)"):text.index("## Toolchain")]
    rule = [x for x in method.splitlines() if "V737" in x]
    assert len(rule) == 1 and rule[0].startswith("- ") and '`geometry: "built"`' in rule[0] and "`x_built`" in rule[0] and "`fixed`" in rule[0]


def test_the_code_defaults_of_the_built_keys_stay_fixed():
    """V737: a stored configuration has neither key and still gets the positions of 07cb891."""
    import inspect
    from v5b2.freeway import disturbances, evaluate
    assert disturbances.GEOMETRY == ("fixed", "built") and 'spec.get("geometry", "fixed")' in inspect.getsource(disturbances)
    assert "x_built" not in evaluate.to_plant({}) and evaluate.to_plant({"x_built": True})["x_built"] is True
