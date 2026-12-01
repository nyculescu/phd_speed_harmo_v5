"""Training fingerprint (toolchain/remote/fingerprint.py): an unchecked training never passes, and the hash covers what it says.
The training run itself is replaced by files written here; the two release checks at the end need a simulation.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import re
import runpy
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
import torch

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "toolchain/remote/fingerprint.py"
REF = ROOT / "toolchain/remote/fingerprint.ref"
SIM = pytest.mark.skipif(os.environ.get("V5B2_SIM_TESTS") != "1", reason="needs a simulation")
# The run the acceptance makes; the script's default is the recorded run on one env.
ACCEPT_ENVS = int(re.search(r'fingerprint\.py "\$OUT" --envs (\d+) --check', (ROOT / "toolchain/remote/accept.sh").read_text())[1])


def load():
    spec = importlib.util.spec_from_file_location("fingerprint", SCRIPT)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


fp = load()
A, B = "a" * 64, "b" * 64


def steps(n: int) -> int:
    """The trainer's count of gradient steps for n samples: 10 epochs of whole minibatches of 4,096."""
    return 10 * (n // 4096)


def tb_log(d: Path, n: int, k: int | None) -> None:
    """The update's TensorBoard log as the trainer writes it; k None leaves out its count of gradient steps, as trainers before it did."""
    from torch.utils.tensorboard import SummaryWriter
    w = SummaryWriter(str(d / "tb" / "C0"))
    w.add_scalar("ppo/n", n, 0)
    if k is not None:
        w.add_scalar("ppo/minibatches", k, 0)
    w.close()


def names(envs: int = 1, **other) -> str:
    """The lines a reference written here carries after its first: its run, its libraries and its machine."""
    return "".join(f"{k} {v}\n" for k, v in {"envs": envs, **fp.machine(), **other}.items())


@pytest.fixture
def no_run(monkeypatch):
    """Fails the test if the training run starts."""
    def boom(out, envs=None):
        pytest.fail("the training run started") # not an Exception, so main cannot turn it into a status
    monkeypatch.setattr(fp, "fingerprint", boom)


@pytest.fixture
def fake_run(monkeypatch):
    """The training run gives fingerprint A, on this tree's code: 1,860 samples per env, as the stored identity logs show for one."""
    monkeypatch.setattr(fp, "fingerprint", lambda out, envs=1: (A, 1860 * envs, steps(1860 * envs)))
    return fp.code_hash()


def test_check_fails_on_a_missing_reference(tmp_path, no_run, capsys):
    assert fp.main([str(tmp_path), "--check", str(tmp_path / "absent.ref")]) == 2
    assert "NOT CHECKED" in capsys.readouterr().out


def test_check_fails_on_a_reference_for_other_code(tmp_path, no_run, capsys):
    ref = tmp_path / "f.ref"
    ref.write_text(f"{A} {'0' * 16}\n")
    assert fp.main([str(tmp_path), "--check", str(ref)]) == 2
    out = capsys.readouterr().out
    assert "NOT CHECKED" in out and "0" * 16 in out and fp.code_hash() in out


def test_the_tracked_reference_reads_and_is_refused_when_for_other_code(tmp_path, no_run):
    got, code, _ = fp.read_ref(REF)
    assert (len(got), len(code)) == (64, 16)
    if code != fp.code_hash():
        assert fp.main([str(tmp_path), "--check", str(REF)]) == 2


@pytest.mark.parametrize("text", ["", "\n", A, f"{A} {'0' * 16} extra", f"{A[:-1]} {'0' * 16}", f"{A} {'0' * 15}", f"{A} {'g' * 16}",
                                  f"{A} {'0' * 16}\ncpu\n", f"{A} {'0' * 16}\ntorch 1\ntorch 2\n"])
def test_check_fails_on_an_unreadable_reference(tmp_path, no_run, text):
    ref = tmp_path / "f.ref"
    ref.write_text(text)
    with pytest.raises(fp.NotChecked, match="f.ref"):
        fp.read_ref(ref)
    assert fp.main([str(tmp_path), "--check", str(ref)]) == 2


def test_check_fails_on_a_reference_that_is_not_text(tmp_path, no_run, capsys):
    """Before the repair this ended in a traceback and status 1, which is kept for another fingerprint."""
    ref = tmp_path / "f.ref"
    ref.write_bytes(b"\xff\xfe" + f"{A} {'0' * 16}\n".encode())
    with pytest.raises(fp.NotChecked, match="f.ref cannot be read"):
        fp.read_ref(ref)
    assert fp.main([str(tmp_path), "--check", str(ref)]) == 2
    assert "NOT CHECKED" in capsys.readouterr().out


def test_check_fails_on_a_reference_without_read_permission(tmp_path, no_run, monkeypatch, capsys):
    ref = tmp_path / "f.ref"
    ref.write_text(f"{A} {'0' * 16}\n")
    ref.chmod(0)
    if os.access(ref, os.R_OK): # root reads any file, so the refusal is made here
        def denied(self, *a, **kw):
            raise PermissionError(13, "Permission denied", str(self))
        monkeypatch.setattr(Path, "read_text", denied)
    with pytest.raises(fp.NotChecked, match="f.ref cannot be read"):
        fp.read_ref(ref)
    assert fp.main([str(tmp_path), "--check", str(ref)]) == 2
    assert "NOT CHECKED" in capsys.readouterr().out


@pytest.mark.parametrize("gone", ["all", "envs", "python", "torch", "numpy", "libsumo"])
def test_check_fails_on_a_reference_that_does_not_name_its_run_and_libraries(tmp_path, no_run, fake_run, capsys, gone):
    """The tracked reference has only its first line. Before the repair such a reference, once for this code, went on to PASS."""
    ref = tmp_path / "f.ref"
    ref.write_text(f"{A} {fake_run}\n" + ("cpu Some CPU\n" if gone == "all" else "".join(x for x in names().splitlines(True) if not x.startswith(gone))))
    assert fp.main([str(tmp_path), "--check", str(ref)]) == 2
    out = capsys.readouterr().out
    assert "NOT CHECKED the reference does not name its" in out and ("envs, python, torch, numpy, libsumo" if gone == "all" else gone) in out


@pytest.mark.parametrize("key", ["python", "torch", "numpy", "libsumo"])
def test_check_fails_on_a_reference_made_with_other_libraries(tmp_path, no_run, fake_run, capsys, key):
    ref = tmp_path / "f.ref"
    ref.write_text(f"{A} {fake_run}\n" + names(**{key: "0.0.1"}))
    assert fp.main([str(tmp_path), "--check", str(ref)]) == 2
    assert f"{key} 0.0.1 (here {fp.machine()[key]})" in capsys.readouterr().out


def test_check_fails_on_a_reference_of_another_run(tmp_path, no_run, fake_run, capsys):
    """The acceptance asks for three envs; a reference of the recorded run on one env, which took no gradient step, cannot pass it."""
    ref = tmp_path / "f.ref"
    ref.write_text(f"{A} {fake_run}\n" + names(1))
    assert fp.main([str(tmp_path), "--envs", str(ACCEPT_ENVS), "--check", str(ref)]) == 2
    assert f"NOT CHECKED the reference was made with envs 1 (here {ACCEPT_ENVS})" in capsys.readouterr().out
    ref.write_text(f"{A} {fake_run}\n" + names(ACCEPT_ENVS))
    assert fp.main([str(tmp_path), "--check", str(ref)]) == 2


def test_check_passes_only_on_an_equal_fingerprint(tmp_path, fake_run, capsys):
    ref = tmp_path / "f.ref"
    ref.write_text(f"{A} {fake_run}\n" + names(3))
    assert fp.main([str(tmp_path), "--envs", "3", "--check", str(ref)]) == 0
    assert capsys.readouterr().out.splitlines()[-1] == "PASS training fingerprint equals the reference's"
    ref.write_text(f"{B} {fake_run}\n" + names(3, cpu="Some Other CPU"))
    assert fp.main([str(tmp_path), "--envs", "3", "--check", str(ref)]) == 1
    out = capsys.readouterr().out
    assert "FAIL training fingerprint differs" in out and "PASS" not in out
    assert "  reference: envs 3, cpu Some Other CPU, " in out and f"  here: envs 3, cpu {fp.machine()['cpu']}, " in out


def test_the_recorded_run_passes_only_with_its_gap_named(tmp_path, fake_run, capsys):
    """One env is the run recorded in V437: 1,860 samples, no gradient step. It can still be checked, and every line says what it is."""
    ref = tmp_path / "f.ref"
    assert fp.main([str(tmp_path), "--write", str(ref)]) == 0
    assert (fp.read_ref(ref)[2]["envs"], fp.read_ref(ref)[2]["samples"], fp.read_ref(ref)[2]["minibatches"]) == ("1", "1860", "0")
    assert fp.main([str(tmp_path), "--check", str(ref)]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[-1] == "PASS fingerprint without a gradient step equals the reference's"
    assert "took no gradient step" in out[-2] and "does not cover training" in out[-2]
    assert not any("training fingerprint" in x for x in out)


@pytest.mark.parametrize("argv", [[], ["out", "--chek", "ref"], ["out", "--check"], ["out", "--check", "ref", "more"], ["out", "ref"],
                                  ["out", "--envs"], ["out", "--envs", "0"], ["out", "--envs", "three"], ["out", "--envs", "-3"],
                                  ["out", "--envs", "3", "--envs", "3"], ["--check", "ref", "out"], ["--write"]])
def test_a_mistyped_call_is_refused(no_run, argv):
    """At HEAD 07cb891 an unknown mode printed the fingerprint and exited 0."""
    assert fp.main(argv) == 2


@pytest.mark.parametrize("argv,call", [(["out"], ("out", 1, None, None)), (["out", "--envs", "3"], ("out", 3, None, None)),
                                       (["out", "--envs", "3", "--check", "ref"], ("out", 3, "--check", "ref")),
                                       (["--envs", "4", "out", "--write", "ref"], ("out", 4, "--write", "ref")),
                                       (["out", "--check", "ref", "--envs", "3"], ("out", 3, "--check", "ref"))])
def test_a_call_is_read_with_the_recorded_run_as_the_default(argv, call):
    assert fp.parse(argv) == (Path(call[0]), *call[1:])


@pytest.mark.parametrize("envs", [1, 3])
def test_write_then_check(tmp_path, fake_run, envs):
    ref, arg = tmp_path / "f.ref", ["--envs", str(envs)] if envs != 1 else []
    assert fp.main([str(tmp_path), *arg, "--write", str(ref)]) == 0
    got, code, made = fp.read_ref(ref)
    assert (got, code) == (A, fake_run)
    assert made == {"envs": str(envs), **fp.machine(), "samples": str(1860 * envs), "minibatches": str(steps(1860 * envs))}
    assert set(made) == {"envs", "cpu", "python", "torch", "numpy", "libsumo", "samples", "minibatches"}
    assert fp.main([str(tmp_path), *arg, "--check", str(ref)]) == 0


def test_an_error_is_not_a_verdict(tmp_path, monkeypatch, capsys):
    """Status 1 means another fingerprint; an error in the check ends as not checked, with its traceback."""
    def broken(out, envs=1):
        raise RuntimeError("disk full")
    monkeypatch.setattr(fp, "fingerprint", broken)
    assert fp.main([str(tmp_path)]) == 2
    out, err = capsys.readouterr()
    assert "NOT CHECKED" in out and "RuntimeError: disk full" in err


def test_machine_without_a_cpu_table_still_has_a_name(monkeypatch):
    def absent(path):
        raise FileNotFoundError(path)
    monkeypatch.setattr(fp, "open", absent, raising=False)
    m = fp.machine()
    assert m["cpu"] and m["torch"] == torch.__version__


def test_no_mode_only_prints(tmp_path, fake_run, capsys):
    assert fp.main([str(tmp_path), "--envs", "3"]) == 0
    assert capsys.readouterr().out.strip() == f"fingerprint {A} code {fake_run} envs 3 samples 5580 minibatches 10"
    assert fp.main([str(tmp_path)]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0] == f"fingerprint {A} code {fake_run} envs 1 samples 1860 minibatches 0"
    assert out[1].startswith("note: the update took no gradient step (ppo/minibatches 0, 1860 samples)")


def test_command_line_exit_status(tmp_path):
    """The status the bootstrap sees; a missing reference stops before the training run."""
    r = subprocess.run([sys.executable, str(SCRIPT), str(tmp_path), "--check", str(tmp_path / "absent.ref")], capture_output=True, text=True)
    assert r.returncode == 2 and "NOT CHECKED" in r.stdout
    assert not (tmp_path / "fingerprint").exists()


def as_script(monkeypatch, tmp_path: Path, *args: str, weight: float = 1.0) -> int:
    """The unchanged script as the bootstrap calls it, with the training process replaced by the files a run leaves. Returns the exit status."""
    def run(cmd, **kw):
        d, envs = Path(cmd[cmd.index("--out") + 1]), int(cmd[cmd.index("--n-envs") + 1])
        if envs == 1 and "--allow-small-batch" not in cmd: # what today's trainer does with an update under one minibatch
            return SimpleNamespace(returncode=1, stderr="ValueError: 1860 samples are fewer than one minibatch of 4096: no gradient step\n")
        d.mkdir(parents=True)
        torch.save({"net": {"w": torch.full((2, 2), weight)}, "scale": 0.5}, d / "C0_final.pt")
        (d / "C0_pilot.json").write_text(json.dumps({"n": 1858 * envs, "seeds": [7419899]}))
        tb_log(d, 1860 * envs, steps(1860 * envs))
        return SimpleNamespace(returncode=0, stderr="")

    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr(sys, "argv", [str(SCRIPT), str(tmp_path / "out"), *args])
    try:
        runpy.run_path(str(SCRIPT), run_name="__main__")
    except SystemExit as e:
        return e.code if isinstance(e.code, int) else int(e.code is not None)
    return 0


@pytest.mark.parametrize("envs", [[], ["--envs", "3"]])
def test_script_exit_status_through_a_whole_run(monkeypatch, tmp_path, capsys, envs):
    """Every way the check can end, on the script itself, for the recorded run and for the acceptance's. At HEAD 07cb891 the first three ended with status 0."""
    ref = tmp_path / "f.ref"
    assert as_script(monkeypatch, tmp_path, *envs, "--check", str(tmp_path / "absent.ref")) == 2
    ref.write_text(f"{A} {'0' * 16}\n")
    assert as_script(monkeypatch, tmp_path, *envs, "--check", str(ref)) == 2
    assert as_script(monkeypatch, tmp_path, *envs, "--chek", str(ref)) == 2
    ref.write_text(f"{A} {fp.code_hash()}\n") # for this code, but without its run and libraries
    assert as_script(monkeypatch, tmp_path, *envs, "--check", str(ref)) == 2
    assert not (tmp_path / "out").exists() # no run so far
    assert as_script(monkeypatch, tmp_path, *envs, "--write", str(ref)) == 0
    assert as_script(monkeypatch, tmp_path, *envs, "--check", str(ref)) == 0
    assert capsys.readouterr().out.splitlines()[-1] == f"PASS {'training fingerprint' if envs else 'fingerprint without a gradient step'} equals the reference's"
    assert as_script(monkeypatch, tmp_path, *envs, "--check", str(ref), weight=1.0000001) == 1
    assert "FAIL" in capsys.readouterr().out
    other = [] if envs else ["--envs", "3"]
    assert as_script(monkeypatch, tmp_path, *other, "--check", str(ref)) == 2
    assert "NOT CHECKED the reference was made with envs" in capsys.readouterr().out


def digest(x) -> str:
    h = hashlib.sha256()
    fp.feed(h, x)
    return h.hexdigest()


def test_feed_sees_values_types_and_shapes_but_not_key_order():
    t = torch.arange(6, dtype=torch.float32)
    assert digest({"a": t, "b": 1.5}) == digest({"b": 1.5, "a": t.clone()})
    assert digest(t) != digest(t.double())
    assert digest(t) != digest(t.reshape(2, 3))
    u = t.clone()
    u[3] = torch.nextafter(u[3], torch.tensor(9.0)) # one bit
    assert digest(t) != digest(u)
    assert digest([1.0, 2.0]) != digest([2.0, 1.0])
    assert digest({"a": [t, 1]}) == digest({"a": (t, 1)})
    assert digest(t.reshape(2, 3).t()) == digest(t.reshape(2, 3).t().contiguous())


def test_code_hash_covers_every_python_file_under_the_package(tmp_path, monkeypatch):
    monkeypatch.setattr(fp, "ROOT", tmp_path)
    (tmp_path / "v5b2/sub").mkdir(parents=True)
    (tmp_path / "v5b2/a.py").write_text("x = 1\n")
    (tmp_path / "v5b2/sub/b.py").write_text("y = 2\n")
    h0 = fp.code_hash()
    want = hashlib.sha256(b"v5b2/a.py" + b"x = 1\n" + b"v5b2/sub/b.py" + b"y = 2\n").hexdigest()[:16]
    assert h0 == want
    (tmp_path / "v5b2/notes.txt").write_text("not code\n")
    (tmp_path / "other.py").write_text("z = 3\n")
    assert fp.code_hash() == h0
    (tmp_path / "v5b2/sub/b.py").write_text("y = 3\n")
    h1 = fp.code_hash()
    assert h1 != h0
    (tmp_path / "v5b2/sub/b.py").rename(tmp_path / "v5b2/sub/c.py")
    assert fp.code_hash() not in (h0, h1)


TRAINER = object() # the count today's trainer writes for the update


def fake_training(monkeypatch, n: int, k=TRAINER, weight: float = 1.0, scale: float = 0.5, pilot: dict | None = None, rc: int = 0) -> list:
    """Stands in for the training run: writes the files a run leaves, with n samples and k gradient steps in its TensorBoard log."""
    calls = []

    def run(cmd, **kw):
        calls.append((cmd, kw))
        d = Path(cmd[-1])
        if rc == 0:
            d.mkdir(parents=True)
            torch.save({"net": {"w": torch.full((2, 2), weight), "b": torch.zeros(2)}, "scale": scale}, d / "C0_final.pt")
            (d / "C0_pilot.json").write_text(json.dumps(pilot or {"n": 5574, "seeds": [7419899]}))
            tb_log(d, n, steps(n) if k is TRAINER else k)
        return SimpleNamespace(returncode=rc, stderr="Traceback\nValueError: boom\n")

    monkeypatch.setattr(fp, "train_cmd", lambda d, envs: ["train", str(envs), str(d)])
    monkeypatch.setattr(fp, "subprocess", SimpleNamespace(run=run, DEVNULL=subprocess.DEVNULL, PIPE=subprocess.PIPE))
    return calls


def test_fingerprint_hashes_weights_scale_and_pilot(tmp_path, monkeypatch):
    from v5b2.freeway.train_per_cav import BATCH
    calls = fake_training(monkeypatch, BATCH)
    base, n, k = fp.fingerprint(tmp_path, 3)
    assert len(base) == 64 and (base, n, k) == fp.fingerprint(tmp_path, 3) == (base, BATCH, 10)
    assert calls[0][0] == ["train", "3", str(tmp_path / "fingerprint")]
    assert calls[0][1]["env"]["PYTHONPATH"] == str(fp.ROOT)
    for change in ({"weight": 1.0000001}, {"scale": 0.50000001}, {"pilot": {"n": 5575, "seeds": [7419899]}}):
        fake_training(monkeypatch, BATCH, **change)
        assert fp.fingerprint(tmp_path, 3)[0] != base, change


@pytest.mark.parametrize("envs", [2, 3, 8])
def test_a_run_without_a_gradient_step_is_not_a_fingerprint(tmp_path, monkeypatch, capsys, envs):
    """One env gave 1,860 samples, under one minibatch: the update changed no weight and the check still said PASS."""
    from v5b2.freeway.train_per_cav import BATCH
    fake_training(monkeypatch, BATCH - 1)
    with pytest.raises(fp.NotChecked, match="gradient step"):
        fp.fingerprint(tmp_path, envs)
    assert fp.main([str(tmp_path), "--envs", str(envs)]) == 2
    assert "NOT CHECKED" in capsys.readouterr().out


def test_the_recorded_run_is_made_as_it_was_and_reports_its_missing_gradient_step(tmp_path, monkeypatch, capsys):
    """Rule 3 of the audit: the run behind the recorded value 2b512cb0 stays available, with what it lacks said aloud."""
    from v5b2.freeway.train_per_cav import BATCH
    calls = fake_training(monkeypatch, 1860)
    got, n, k = fp.fingerprint(tmp_path)
    assert (len(got), n, k) == (64, 1860, 0) and BATCH == 4096
    assert calls[0][0] == ["train", "1", str(tmp_path / "fingerprint")]
    assert fp.fingerprint(tmp_path, fp.RECORDED_ENVS) == (got, 1860, 0)
    assert fp.main([str(tmp_path)]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0].endswith("envs 1 samples 1860 minibatches 0") and "took no gradient step" in out[1]


def test_a_failed_run_shows_its_error(tmp_path, monkeypatch):
    fake_training(monkeypatch, 5000, rc=1)
    with pytest.raises(fp.NotChecked, match="ValueError: boom"):
        fp.fingerprint(tmp_path, 3)


def test_update_size_reads_samples_and_gradient_steps_from_the_event_file(tmp_path):
    from torch.utils.tensorboard import SummaryWriter
    w = SummaryWriter(str(tmp_path / "tb" / "C0"))
    w.add_scalar("ppo/n", 5580, 0)
    w.add_scalar("ppo/entropy", 1.09, 0)
    w.add_scalar("ppo/minibatches", 10, 0)
    w.close()
    assert fp.update_size(tmp_path) == (5580, 10)


@pytest.mark.parametrize("n,k", [(5000, 0), (4095, 1)])
def test_the_gradient_step_is_the_trainers_own_count(tmp_path, monkeypatch, capsys, n, k):
    """The script reads the trainer's ppo/minibatches; before, it compared ppo/n with BATCH, a copy of the trainer's loop rule."""
    fake_training(monkeypatch, n, k)
    if k:
        assert fp.fingerprint(tmp_path, 3)[1:] == (n, k)
        return
    with pytest.raises(fp.NotChecked, match=f"no gradient step \\(ppo/minibatches 0, {n} samples on 3 envs\\)"):
        fp.fingerprint(tmp_path, 3)
    assert fp.main([str(tmp_path)]) == 0 # the recorded run on one env is let through, and says what it lacks
    assert "note: the update took no gradient step" in capsys.readouterr().out


def test_a_log_without_the_trainers_count_is_not_checked(tmp_path, monkeypatch, capsys):
    """Only this tree's trainer is run, and it always writes ppo/minibatches; a log without it is not that trainer's."""
    fake_training(monkeypatch, 5580, None)
    with pytest.raises(fp.NotChecked, match="no ppo/minibatches"):
        fp.fingerprint(tmp_path, 3)
    assert fp.main([str(tmp_path), "--envs", "3"]) == 2
    assert "NOT CHECKED" in capsys.readouterr().out


def head_cmd(d: Path) -> list:
    """The training command of fingerprint.py at 07cb891 (its lines 44-46), with round 1's settings as they are now."""
    sys.path.insert(0, str(ROOT / "analysis/round1"))
    from checks1 import ENV_V3, GAMMA, LAM, NET_SEED, PY, Q, SHORT
    return [PY, "-m", "v5b2.freeway.train_per_cav", "train", "--out", str(d), "--learner", "0", "--updates", "1", "--n-envs", "1",
            "--env", json.dumps({**ENV_V3, **SHORT}), "--levels", json.dumps([Q]), "--gamma", str(GAMMA), "--lam", str(LAM),
            "--net-seed", str(NET_SEED)]


def test_the_default_run_is_the_recorded_one(tmp_path):
    """Without --envs the trainer is called as at 07cb891. Today's trainer refuses an update under one minibatch unless told, so it is told."""
    assert fp.RECORDED_ENVS == 1
    assert "--allow-small-batch" in (ROOT / "v5b2/freeway/train_per_cav.py").read_text()
    assert fp.train_cmd(tmp_path, fp.RECORDED_ENVS) == head_cmd(tmp_path) + ["--allow-small-batch"]


def test_a_trainer_without_the_small_batch_option_is_not_checked(tmp_path, monkeypatch):
    """A trainer from before the refusal rejects the option, so its recorded run stops as a failed run; its log would lack ppo/minibatches too."""
    (tmp_path / "v5b2/freeway").mkdir(parents=True)
    (tmp_path / "v5b2/freeway/train_per_cav.py").write_text("ap.add_argument('--n-envs')\n")
    monkeypatch.setattr(fp, "ROOT", tmp_path)

    def run(cmd, **kw):
        if "--allow-small-batch" in cmd:
            return SimpleNamespace(returncode=2, stderr="train_per_cav.py: error: unrecognized arguments: --allow-small-batch\n")
        d = Path(cmd[cmd.index("--out") + 1])
        d.mkdir(parents=True)
        tb_log(d, 1860, None)
        return SimpleNamespace(returncode=0, stderr="")

    monkeypatch.setattr(subprocess, "run", run)
    with pytest.raises(fp.NotChecked, match=r"the training run failed \(exit 2\):\n.*unrecognized arguments: --allow-small-batch"):
        fp.fingerprint(tmp_path / "out")


def test_the_acceptance_run_is_round_1s_identity_run_on_three_envs(tmp_path):
    """Three envs so that one update holds at least one minibatch; the seed stays the approved smoke seed, and a small update stays refused."""
    sys.path.insert(0, str(ROOT / "analysis/round1"))
    import checks1
    assert ACCEPT_ENVS == 3
    cmd = fp.train_cmd(tmp_path, ACCEPT_ENVS)
    assert "--allow-small-batch" not in cmd
    assert [("3" if x == "1" and cmd[i - 1] == "--n-envs" else x) for i, x in enumerate(head_cmd(tmp_path))] == cmd
    opt = dict(zip(cmd[4::2], cmd[5::2]))
    assert cmd[1:4] == ["-m", "v5b2.freeway.train_per_cav", "train"]
    assert (opt["--out"], opt["--updates"], opt["--n-envs"], opt["--learner"]) == (str(tmp_path), "1", "3", "0")
    env = json.loads(opt["--env"])
    assert (env["episode"], env["warm"], env["seeds"]) == (150.0, 120.0, [7_419_899])
    assert env == {**checks1.ENV_V3, **checks1.SHORT}
    assert json.loads(opt["--levels"]) == [checks1.Q]
    assert (float(opt["--gamma"]), float(opt["--lam"]), int(opt["--net-seed"])) == (checks1.GAMMA, checks1.LAM, checks1.NET_SEED)


# The fingerprint recorded in V437 and tracked in fingerprint.ref up to 07cb891, and the stored runs with the recorded run's arguments.
# round1_remote/out/checks is not listed: it is a byte copy of round1/out/checks (why it was copied is not traced).
RECORDED = "2b512cb007b1fc01f3508abd4c273eae17b6aec7aa82eedeec6fefab01358197"
RUNS = Path("/home/catalin/work/phd/v5b1_runs")
STORED = [RUNS / d for d in ("round1/out/checks/identity_new", "round1/out/checks/identity_old", "round1_dev/checks/identity_new",
                             "round1_dev/checks/identity_old")]


def test_the_recorded_value_is_made_again_from_the_stored_runs(tmp_path, monkeypatch, capsys):
    """Rule 3 of the audit, without a new run: round 1's stored identity runs (one env, on the laptop, old and new code) are the recorded
    run, and this script gives the recorded value for each. Their update had 1,860 samples, so that value holds no gradient step.
    Their trainer did not log its count of gradient steps, so the script refuses their log as it is; the copy is then given the count
    that trainer's loop gives for 1,860 samples, 0, which its stored statistics confirm."""
    from tensorboard.backend.event_processing.event_accumulator import EventAccumulator
    stored = [d for d in STORED if (d / "C0_final.pt").is_file()]
    if not stored:
        pytest.skip("round 1's stored identity runs are not on this machine")
    for src in stored:
        assert json.loads((src / "C0_config.json").read_text())["n_envs"] == 1 and json.loads((src / "C0_pilot.json").read_text())["n"] == 1858
        ck, h = torch.load(src / "C0_final.pt", map_location="cpu"), hashlib.sha256()
        for x in (ck["net"], ck["scale"], json.loads((src / "C0_pilot.json").read_text())):
            fp.feed(h, x)
        assert h.hexdigest() == RECORDED, src
        if not (src / "tb/C0").is_dir(): # the frozen older trainer logged to JSON lines
            assert json.loads((src / "C0_updates.jsonl").read_text().splitlines()[0])["n"] == 1860
            continue
        acc = EventAccumulator(str(src / "tb/C0"), size_guidance={"scalars": 0})
        acc.Reload()
        # 1,860 samples are under one minibatch, so that trainer's loop ran none, and each statistic (a sum divided by max(k, 1)) is 0.
        assert "ppo/minibatches" not in acc.Tags()["scalars"]
        assert [acc.Scalars(t)[0].value for t in ("ppo/n", "ppo/value_loss", "ppo/entropy")] == [1860.0, 0.0, 0.0], src

        def run(cmd, src=src, count=None, **kw): # the training process, replaced by the files that run left
            assert cmd[cmd.index("--n-envs") + 1] == "1"
            d = Path(cmd[cmd.index("--out") + 1])
            shutil.copytree(src, d, ignore=shutil.ignore_patterns("rd"))
            if count is not None:
                tb_log(d, 1860, count) # a second event file beside the stored one, in the copy
            return SimpleNamespace(returncode=0, stderr="")
        monkeypatch.setattr(fp, "subprocess", SimpleNamespace(run=run, DEVNULL=subprocess.DEVNULL, PIPE=subprocess.PIPE))
        with pytest.raises(fp.NotChecked, match="no ppo/minibatches"):
            fp.fingerprint(tmp_path)
        monkeypatch.setattr(fp, "subprocess", SimpleNamespace(run=lambda cmd, **kw: run(cmd, count=0), DEVNULL=subprocess.DEVNULL, PIPE=subprocess.PIPE))
        assert fp.fingerprint(tmp_path) == (RECORDED, 1860, 0), src
        ref = tmp_path / "f.ref"
        ref.write_text(f"{RECORDED} {fp.code_hash()}\n" + names(1))
        assert fp.main([str(tmp_path), "--check", str(ref)]) == 0
        assert capsys.readouterr().out.splitlines()[-1] == "PASS fingerprint without a gradient step equals the reference's"
        assert fp.main([str(tmp_path), "--envs", str(ACCEPT_ENVS), "--check", str(ref)]) == 2 # never the acceptance's run


@SIM
def test_reference_is_for_this_tree():
    """Release check; it reads two files and starts no run. Passing needs a reference remade by a training run on this tree."""
    _, code, made = fp.read_ref(REF)
    assert code == fp.code_hash(), f"the reference is for other code; {fp.REMAKE}"
    _, made = fp.decides(REF, fp.code_hash(), {"envs": str(ACCEPT_ENVS), **fp.machine()}) # the acceptance's run, and the libraries of this environment
    assert made.get("cpu"), "the reference does not name the machine that wrote it"
    assert int(made.get("minibatches", 0)) > 0, "the reference's update took no gradient step, or the reference does not say"


@SIM
def test_fingerprint_repeats_on_this_machine(tmp_path):
    a = fp.fingerprint(tmp_path / "a", ACCEPT_ENVS)
    assert a == fp.fingerprint(tmp_path / "b", ACCEPT_ENVS) and a[2], a


@SIM
def test_the_recorded_run_is_still_the_stored_identity_run(tmp_path):
    """Today's trainer, given the recorded run's arguments, must still give the recorded value, 1,860 samples and no gradient step."""
    a = fp.fingerprint(tmp_path / "a")
    assert a == (RECORDED, 1860, 0) and a == fp.fingerprint(tmp_path / "b"), a
