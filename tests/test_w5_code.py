"""Wave 5 of the v5b2 audit (2026-11-30): what the integration review of wave 4 left in the code. V740 on the three batch runners and
on the other callers of pb.run_jobs, and V737's rule naming the dict of each key. No simulation: the batch runners get a stand-in pool."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT / "analysis/planb", ROOT / "analysis/round1", ROOT / "analysis/round2"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))
import asch # noqa: E402
import cma2 # noqa: E402
import cmab # noqa: E402
import common1 # noqa: E402
import mpcf # noqa: E402
import pb # noqa: E402
import repick # noqa: E402

RUNNERS = {"cma2": cma2, "cmab": cmab, "pb": pb}
FATAL = {"status": "FAIL", "fatal": ["H-R1"], "first_fail": [["H-R1", 600.0, "vehicles lost"]], "log": "/rd/r.sumo.log"}


def refusal(job: tuple) -> RuntimeError:
    """The error with which common1.healthy refuses the row of that job."""
    with pytest.raises(RuntimeError) as e:
        common1.healthy({"name": job[0], "q": job[2], "seed": job[3], "health": FATAL})
    return e.value


def row(job: tuple) -> dict:
    return {"q": job[2], "seed": job[3], "all_delay": 1000.0, "delay_s": 1000.0, "ttc_net": 100.0, "collisions": 0.0, "passed": 3000.0,
            "alks_full_moving": 0.0, "finished_pct": 99.0, "ctrl_log": []}


class Future:
    def __init__(self, out):
        self.out = out

    def result(self):
        if isinstance(self.out, BaseException):
            raise self.out
        return self.out


class Pool:
    """Stands in for the process pool. The second job of the first pool fails with fault(job), and so does that job in every later pool."""

    def __init__(self, fault):
        self.fault, self.bad, self.sizes, self.n, self.down = fault, None, [], 0, None

    def __call__(self, workers, **kw):
        self.sizes.append(0)
        return self

    def submit(self, fn, job: tuple) -> Future:
        self.sizes[-1] += 1
        self.n += 1
        if self.n == 2:
            self.bad = (job[0], job[3])
        return Future(self.fault(job) if (job[0], job[3]) == self.bad else row(job))

    def shutdown(self, wait: bool, cancel_futures: bool) -> None:
        self.down = (wait, cancel_futures)


def pooled(monkeypatch, mod, fault) -> Pool:
    pool = Pool(fault)
    monkeypatch.setattr(mod, "ProcessPoolExecutor", pool)
    monkeypatch.setattr(mod, "as_completed", lambda futs: list(futs))
    return pool


JOBS = [(n, {}, 5300.0, 7_480_001, "rd") for n in "abc"]


@pytest.mark.parametrize("name", RUNNERS)
def test_a_failure_that_only_reads_like_a_refusal_is_still_skipped_and_retried(name, monkeypatch, tmp_path):
    """Only common1.healthy's RuntimeError is a refusal (cma2.refused). Another error with the same first words is a failed run: the
    batch goes on, and fill runs the job again up to its attempts."""
    mod = RUNNERS[name]
    pool = pooled(monkeypatch, mod, lambda job: ValueError(f"HEALTH FAIL {job[0]} is what a worker printed"))
    got = []
    with pytest.raises(RuntimeError, match="1 of 3 runs failed, first b"):
        for key, _ in mod.run_jobs(JOBS, 2):
            got.append(key[0])
    assert got == ["a", "c"]
    pool = pooled(monkeypatch, mod, lambda job: ValueError(f"HEALTH FAIL {job[0]} is what a worker printed"))
    with pytest.raises(SystemExit, match="1 runs still missing after 3 attempts"):
        cma2.fill({n: {} for n in "abc"}, [(5300.0, 7_480_001)], {}, tmp_path / "runs.jsonl", "rd", 2, mod.run_jobs)
    assert pool.sizes == [3, 1, 1]


def through_pb(jobs: list, workers: int):
    """pb.run_jobs under another name, so that the callers' guard does not ask for a clean, detached worktree."""
    yield from pb.run_jobs(jobs, workers)


def call_batch(out: Path) -> None:
    pb.batch({n: {} for n in "abc"}, [7_480_001, 7_480_002], out / "runs.jsonl", out / "rd", 2, through_pb)


def call_tune(out: Path) -> None:
    asch.tune(out, {"lv": 1}, {"T3E": {"lv": 2}}, ["S", "SURGE"], 2, runner=through_pb)


def call_repick(out: Path) -> None:
    repick.run(out, ["S", "SURGE", "TRUCK"], 2, runner=through_pb)


def call_all_steps(out: Path) -> None:
    mpcf.all_steps(out, [{"lv": 0}, {"lv": 5}], ["S", "TRUCK"], 2, runner=through_pb)


CALLERS = {"pb.batch": (call_batch, "runs.jsonl"), "asch.tune": (call_tune, "tune_runs.jsonl"), "repick.run": (call_repick, "repick_runs.jsonl"),
           "mpcf.all_steps": (call_all_steps, "data_runs.jsonl")}


@pytest.mark.parametrize("name", CALLERS)
def test_every_caller_of_the_plan_b_runner_stops_at_once_on_a_health_refusal(name, monkeypatch, tmp_path):
    """V740 reaches the other callers of pb.run_jobs too. Before, each of them ran the refused job in three pools and then stopped with
    'runs still missing' ('data runs missing' for MPC-F's data); now each stops after one pool and names the job, its seed and its codes."""
    monkeypatch.setattr(pb, "rule_cfg", lambda ctrl, cond: {"ctrl": ctrl, "cond": cond})
    pool = pooled(monkeypatch, pb, refusal)
    call, runs = CALLERS[name]
    with pytest.raises(SystemExit) as e:
        call(tmp_path)
    job, seed = pool.bad
    assert str(e.value).startswith(f"stopped, not retried: HEALTH FAIL {job} 5300.0 {seed}: ['H-R1']")
    assert len(pool.sizes) == 1 and pool.down == (True, True)
    assert len(cma2.load(tmp_path / runs)) == 1 # the run that finished before the refusal is kept


def test_the_rule_for_new_configurations_names_the_dict_of_each_key():
    """V737: x_built is a plant key and geometry a key of the perturbation spec. The code refuses geometry at the top level but not
    x_built inside a spec, so the rule has to say where each one goes."""
    from v5b2.freeway import disturbances, evaluate
    assert "x_built" in evaluate.PLANT_KEYS and "geometry" not in evaluate.PLANT_KEYS | evaluate.RUN_KEYS
    with pytest.raises(ValueError, match=r"unknown configuration key\(s\) \['geometry'\]"):
        evaluate.check_cfg({"geometry": "built"}, "n")
    evaluate.check_cfg({"x_built": True, "ctrl": {"env": {"perturb": {"kind": "brake", "geometry": "built"}}}}, "n")
    assert disturbances.Perturb.__init__.__code__.co_varnames[:3] == ("self", "env", "spec")
    if not (ROOT / "CLAUDE.md").is_file():
        pytest.skip("CLAUDE.md is not in this copy")
    rule = [x for x in (ROOT / "CLAUDE.md").read_text().splitlines() if "V737" in x]
    assert len(rule) == 1
    plant, spec = rule[0].split(" and, where it has a perturbation, ")
    assert "the plant key `x_built`" in plant and "`evaluate.PLANT_KEYS`" in plant and "geometry" not in plant
    assert '`geometry: "built"` inside that perturbation\'s spec (`ctrl["env"]["perturb"]`, read by `disturbances.Perturb`)' in spec
