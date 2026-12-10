# Running v5b1 on a rented machine

Three scripts take a fresh Ubuntu CLI machine to a working, checked copy of the project:
- `remote.sh` runs on the laptop;
- `bootstrap.sh` builds the toolchain on the remote;
- `accept.sh` runs the acceptance checks on the remote, as the last step of `bootstrap.sh`.

No GitHub key or other secret goes to the remote. The code travels as a `git archive` of HEAD, and results come back with rsync.

Status: in use on rented machines since 2026-11-06 (V437). The changes of 2026-11-27 (`accept.sh`, the pinned Python patch version, the MANIFEST checks, the installed-files record, the stricter training check) are tested on the laptop with stand-ins for ssh, tmux, apt-get, uv and the interpreter, and have not run on a remote. Neither has the hash-checked install of 2026-11-30 (the hashed lock, the seal, the smaller `onstart.sh`). The next deploy is their test; what it must show is listed under "The hashed lock".

## Minimum machine

| | Minimum (one training slot or evaluation, like the laptop) | For four training slots at once |
|---|---|---|
| CPU | x86-64, 16 cores / 32 threads, boost ≥ 5 GHz (e.g. Ryzen 9 7950X or 9950X) | x86-64, 64+ cores / 128 threads |
| RAM | 32 GB | 64 GB |
| Disk | 30 GB | 50 GB |
| GPU | none (SUMO and the small policy nets run on the CPU) | none |
| OS | Ubuntu 22.04 (vast.ai's base) or later. Python is the patch version in `python_version.txt`: the distribution's `python3.14` if it is that version, otherwise uv's standalone build. | same |

The sizes come from the laptop (i9-13980HX, 32 threads):
- **Training slot:** 5 learners × 3 SUMO envs is about 20 processes and 5 GB of memory, peaking at 6.5 GB (measured 2026-11-06).
- **Evaluation:** fastest at threads − 1 workers (31 on 32; V425-V426).
- **Disk:** the venv takes 2.1 GB, and round 1's outputs 64 MB.

One PPO update waits for its slowest SUMO episode and then a single-thread update, which takes 29.5 s on the laptop. Clock speed therefore sets the time per update, and core count sets how many slots and evaluation workers run at once. A many-core server CPU at about 3.5 GHz is likely to update more slowly than the laptop. That is an estimate, not a measurement.

ARM is untested. The pinned libsumo and torch CPU wheels are x86-64 builds.

## One command

From nothing to a running job, from the repo on the laptop:
```
bash toolchain/remote/remote.sh launch NAME 'python ...'
```
This:
1. picks the cheapest vast.ai offer that fits one training, and shows it;
2. rents it after you type `yes`;
3. waits for SSH, deploys and runs the acceptance checks;
4. starts the job only if the checks pass.

If you have already rented in the console, paste the instance's SSH command instead:
```
bash toolchain/remote/remote.sh up "ssh -p 41234 root@ssh5.vast.ai" NAME 'python ...'
```
Every command below also takes the pasted SSH command in place of `HOST PORT`.

Renting goes through `vast.py`, which wraps the vastai CLI 1.11.0. The CLI lives in its own venv at `/home/catalin/work/phd/vastai_venv`, apart from the locked toolchain.
- `vast.py offers [N]`: list the cheapest fitting offers. Spends nothing.
- `vast.py rent [OFFER_ID]`: rent that offer, or the cheapest.
- `vast.py list`: your instances.
- `vast.py destroy ID`: stop the instance and its billing. Fetch results first.

The fit is:
- x86-64;
- ≥ 24 threads allocated;
- ≥ 32 GB RAM;
- ≥ 40 GB disk;
- reliability > 0.99;
- ≥ 2 days maximum duration;
- ≥ 100 Mbps download;
- no Xeon E5/E7, Xeon Phi or first-generation EPYC (2014–2017, far slower per core than the laptop).

Renting and destroying ask for a typed `yes`. `--yes` skips the prompt and is only for an offer the author approved in writing.

Once per laptop:
- `vastai set api-key KEY`;
- the laptop's public SSH key added to the vast.ai account.

Template settings:
- base it on "NVIDIA CUDA" (`vastai/base-image`), a container. The "Ubuntu 22.04 VM" template (`vastai/kvm`) only runs on hosts with `vms_enabled=true`, which leaves far fewer offers;
- launch mode: interactive shell server, SSH, with direct SSH on;
- no ports and no Docker options;
- disk 40 GB;
- Private;
- extra filters `cpu_arch in ['amd64'] cpu_cores_effective>=24 cpu_ram>=32 reliability>0.99`;
- On-start Script: the whole of `onstart.sh`. It installs the system packages and the pinned Python in the background during boot, then runs the stock `entrypoint.sh`. It installs no Python package and makes no venv. `bootstrap.sh` waits for it and reuses what it installed. A template that still holds the on-start script from before 2026-11-30 builds a venv without hash checks; `bootstrap.sh` then stops and names it (see "The hashed lock"), so paste the new script before the next rental.

The machine's image comes from a saved console template. Make it from "NVIDIA CUDA" (`vastai/base-image`): launch type SSH, 40 GB disk, no on-start script. Put its hash in `toolchain/remote/vast_template`, or in `VAST_TEMPLATE`. Without a template, the launch uses `VAST_IMAGE`, which defaults to `ubuntu:22.04`; whether that image has SSH ready is untested.

## Acceptance checks

Before these checks, `bootstrap.sh` runs the trainer's unit tests (`tests/test_train_per_cav.py`, `tests/test_train_merge_coordinator.py`, `tests/test_input_norm.py`; no simulation). A failure stops the deploy with `ACCEPT FAIL: trainer tests`.

Every deploy ends with `accept.sh`. A job starts only after `ACCEPT PASS`. A check that fails, or that could not be made, stops the deploy with `ACCEPT FAIL: <check>`:
1. the shipped files equal `MANIFEST` (`manifest.py`: every listed file has its SHA-256, and no Python file was added). Only a git checkout (it has `.git`, and neither `COMMIT` nor `MANIFEST`) is exempt; a copy that lost one of the two files fails;
2. imports and the netconvert version;
3. `tests/test_toolchain.py` and `tests/test_round1.py`. The first checks every pin of `toolchain/requirements_lock.txt`, that nothing else is installed, the Python patch version, that the installed library files equal the laptop's, byte for byte (below), that the hashed lock names the lock's pins, and, on a shipped snapshot, that the venv carries the seal of that hashed lock;
4. `checks1.py rows`: rows stored on the laptop (simulation, rules and a trained policy) must reproduce on every key;
5. `fingerprint.py --envs 3 --check`: one fixed-seed training update must give the reference's weight fingerprint.

`remote.sh run` checks the MANIFEST again before each job starts, and the job's log begins with the result.

Checks 4 and 5 show only that this machine gives the laptop's stored rows and the reference's training update. They do not show that every later run is equal across machines: a policy-network diagnostic differed between a Xeon 8163 and an EPYC 7702 (V519). Trainings may run one per machine only if checks 4 and 5 pass on every machine, and every arm of one comparison is evaluated on one machine type (V436, V519).

## The installed-files record

The laptop's venv was installed without hashes, and a hash check at install says nothing about a later change, so the installed files are compared too. `installed_files.txt` holds, per pin, one SHA-256 over the files that pin has in the laptop's site-packages; `installed.py` computes the same on any machine, and `tests/test_toolchain.py` compares the two (check 3).
- Left out: byte-code caches, launchers under `bin/`, and the installer's own notes in `*.dist-info`. What is left is the wheel's content, so two installs of one wheel file give one value. For the 19 pins whose wheel is in the laptop's pip cache this was confirmed from the wheel files themselves (2026-11-27).
- All 46 pins on the laptop are wheels tagged `manylinux_2_31` or lower, or pure Python, so a machine with glibc 2.31 or later (Ubuntu 22.04 has 2.35) is offered the same wheel files. That is an inference from the tags, not yet seen on a remote.
- After any change of the lock, on the laptop: `python toolchain/remote/installed.py --write`, and commit the record. A record for another lock is refused (`NOT CHECKED`).

## The hashed lock

`toolchain/requirements_lock.txt` stays the readable list of the 46 pins. `toolchain/requirements_hashed.txt` is the same 46 pins with the SHA-256 hashes uv took from the index it chose for each pin (803 hashes, 1 to 141 per pin), and is what a deploy installs (V725, V746). It was made on the laptop on 2026-11-30 with uv 0.12.24, from the repository root:
```
uv pip compile toolchain/requirements_lock.txt --generate-hashes --extra-index-url https://download.pytorch.org/whl/cpu --index-strategy unsafe-best-match --python-version 3.14 -o toolchain/requirements_hashed.txt
```
Remake it with this command after any change of the lock; `tests/test_toolchain.py` fails while the two files differ in a name or a version, or a pin has no hash.

How a deploy uses it:
- `bootstrap.sh` makes the venv itself and installs with `pip install --require-hashes -r requirements_hashed.txt`. pip then refuses a file whose SHA-256 is not listed for its pin, and a package the file does not list.
- After the install it writes the seal `venv/hashed_lock.sha256`, the SHA-256 of the hashed lock.
- A venv with that seal is reused on a re-run. A venv without it, or with the seal of another hashed lock, was not built this way: `bootstrap.sh` stops, names it and changes nothing. Installing over it would check no file, because pip skips a pin that is already installed. Move that venv away when no job runs from it (`mv venv venv.old`) and deploy again.
- If the install fails in a venv made in that run, the partial venv is moved to `venv.failed.<time>`, so the next deploy starts from nothing.
- `onstart.sh` installs no Python package, so the template carries no copy of the pins.
- Check 3 fails on a shipped snapshot whose venv lacks the seal of the shipped hashed lock.

What is checked on the laptop, and what is not:
- 35 pins take their hashes from PyPI and 11 from the PyTorch index (`torch`, and `filelock`, `fsspec`, `jinja2`, `markupsafe`, `mpmath`, `networkx`, `numpy`, `pillow`, `sympy`, `typing-extensions`, which that index also holds at the pinned version). Whether the PyTorch index's files of those 10 equal PyPI's was not checked.
- The hashes are not those of every file the two indexes hold: each pin has the hashes of one index only. Three pins have one accepted file each: `markupsafe` (the CPython 3.14 manylinux x86-64 wheel; for that version uv's cached page of the PyTorch index names 28 files and PyPI's 89), `jinja2` (the wheel; PyPI also holds the source archive) and `tensorboard` (the wheel, the only file uv's cached page of PyPI names for that version). So `markupsafe` installs from this file only on CPython 3.14 on x86-64 Linux with glibc; on another platform no listed file fits and the install must stop (not tried). Why uv gave one hash for `markupsafe` was not established.
- 19 of the 46 pins have their wheel file in the laptop's pip cache. All 19 files are in the hashed lock. A dry run of pip 26.2.1 with `--require-hashes` on those 19 accepts them, and refuses one with a changed byte. The other 27 files, `torch`, `numpy`, `libsumo` and `eclipse-sumo` among them, are not on the laptop as wheel files.
- The laptop's own venv was installed without hashes, before the hashed lock existed.

What the first deploy must still show:
1. pip on the remote (the version that comes with the pinned Python, not pinned) reads the file uv wrote and installs all 46 pins with `--require-hashes` and both indexes, each from a wheel. For the 10 packages above it must pick a file whose hash is listed when both indexes offer the version.
2. Check 3 passes: the installed files equal the laptop's record for all 46 pins, and the seal is there.
3. The time the install adds to a deploy, now that the venv is no longer built during boot. Not measured.
4. The template's On-start Script field holds the new `onstart.sh` (1.1 kB; the old one was 2.1 kB).

## Two snapshots on one machine

The benchmark worktree (`/home/catalin/work/phd/wt/t1116`) has its own, older kit. It uses the same venv path, reuses a venv it finds, and installs `requirements_lock.txt` without hashes. Its lock is byte-equal to this one (SHA-256 `51f011ac...`, compared 2026-11-30; compare again before a deploy). The two snapshots therefore share one venv, and the order decides who builds it:
1. Deploy the v5b2 snapshot first. Its `bootstrap.sh` builds the venv from the hashed lock and seals it.
2. Deploy the benchmark snapshot. Its kit finds the venv, and its install changes nothing, because every pin is already installed at the pinned version. Its acceptance runs on the hash-checked venv.
3. Run this kit's acceptance once more (`remote.sh deploy` again). Check 3 fails if a version, a library file or the seal changed.

Each deploy points `code/current` at its own snapshot, so with two snapshots a job names its own: `CODE=<short sha> remote.sh run ...`.

In the other order `bootstrap.sh` stops at the benchmark kit's venv, which has no seal. Wait until no benchmark job runs, move that venv away, deploy v5b2, then deploy the benchmark snapshot again so that its acceptance runs on the new venv.

## The training reference

`fingerprint.ref` holds the fingerprint and the code hash on its first line. The lines after it name the run (`envs`, `samples`, and `minibatches`, the trainer's count of gradient steps), the libraries (Python, torch, numpy, libsumo) and the CPU model of the machine that wrote it. The tracked file still has only its first line, from before these were recorded, and is for other code: it is refused until remade.

What the fingerprint covers:
- the run is round 1's identity run (smoke seed 7,419,899, level 5300, a 150-s episode after a 120-s warm-up): one pilot and one PPO update;
- `--envs N` sets the number of envs. Without it the run has one env. That is the recorded run (V437), kept so that the recorded value can be made again: it gave 1,860 samples, fewer than one minibatch of 4,096, so its update took no gradient step and its fingerprint covers rollouts, input statistics and the critic scale. The script says so on every line it prints for that run;
- the acceptance passes `--envs 3`. Every env runs the same seed and level, so three should give about 5,580 samples; this is an estimate until the first run. With any `--envs` other than 1, a run whose update took no gradient step is refused. The script reads that from the trainer's own count (TensorBoard `ppo/minibatches`), and refuses a log without it;
- the hash takes the weights and input statistics after the update, the critic scale and the pilot statistics, bit for bit.

When the reference is valid:
- for one version of `v5b2/`: the code hash is a SHA-256 over every `v5b2/**/*.py` file, path and content;
- for one run (`envs`) and one set of numeric libraries, which it must name;
- `--check` refuses a missing or unreadable reference, one for other code, one that does not name its run and libraries, and one of another run or other libraries, before the training run (`NOT CHECKED`, exit 2). Another fingerprint than the reference's gives `FAIL` (exit 1). An error ends as `NOT CHECKED` too;
- across machines, equality is what the check measures, not something the reference promises. A machine that gives other weights fails check 5 and takes no training of a comparison whose other arms ran elsewhere (V436).

Remake the reference whenever `v5b2/` or the lock changes, on a rented machine (V483), when no other job runs there:
```
bash toolchain/remote/remote.sh deploy TARGET
bash toolchain/remote/remote.sh run TARGET fpref 'python toolchain/remote/fingerprint.py /home/catalin/work/phd/v5b1_runs/fpref --envs 3 --write /home/catalin/work/phd/v5b1_runs/fpref/fingerprint.ref'
bash toolchain/remote/remote.sh fetch TARGET fpref
cp /home/catalin/work/phd/v5b1_runs/fpref_remote/fingerprint.ref toolchain/remote/fingerprint.ref
```
The first command stops at check 5 with `NOT CHECKED`, after checks 1 to 4 have passed; the toolchain and the code are then in place. Commit the new reference, then deploy again: check 5 must now pass on the machine that wrote it.

Until the reference is remade, `remote.sh up` and `launch` also stop at check 5 and start no job. The machine they deployed to is then ready for the remake above.

## Steps

1. **Rent.** Pick an Ubuntu image with SSH access. Add the laptop's public key (`~/.ssh/id_ed25519.pub`) to the provider's account. Note the host and port from its SSH command, e.g. `ssh -p 41234 root@ssh5.vast.ai`. These are vast.ai-style details; check them in the provider's console.
2. **Deploy**, from the repo on the laptop:
   ```
   bash toolchain/remote/remote.sh deploy HOST PORT
   ```
   This runs:
   - apt packages;
   - the pinned Python;
   - the venv at the laptop's path `/home/catalin/work/phd/phd_speed_harmo_v5b1_toolchain/venv`, from `toolchain/requirements_hashed.txt`, every file checked against its hash;
   - the trainer's unit tests;
   - the acceptance checks above.

   It ends with `ACCEPT PASS`, or with `ACCEPT FAIL` and a non-zero exit status.

   If apt-get stops with "Unable to connect to archive.ubuntu.com" (seen on one host on 2026-12-01, while PyPI and the PyTorch index answered), point the machine at a country mirror by hand and deploy again. Which mirror is used is a choice for the operator, recorded in the decision log; apt still checks every package's signature:
   ```
   ssh -p PORT root@HOST 'cp /etc/apt/sources.list /etc/apt/sources.list.orig && sed -i -E "s#http://(archive|security)\.ubuntu\.com/ubuntu/#http://no.archive.ubuntu.com/ubuntu/#" /etc/apt/sources.list && apt-get update -qq'
   ```
3. **Run** a job in tmux. It survives logout and stays pinned to the snapshot it started from:
   ```
   bash toolchain/remote/remote.sh run HOST PORT NAME 'python -m v5b2.freeway.train_per_cav ...'
   ```
   `python` is the venv's, because `env.sh` puts the venv first on PATH. It also unsets `SUMO_HOME` and sets `OMP_NUM_THREADS=1`.
4. **Watch** with `remote.sh status HOST PORT`.
5. **Fetch** with `remote.sh fetch HOST PORT RUN`. Results land in `/home/catalin/work/phd/v5b1_runs/RUN_remote` on the laptop.
6. **Stop the rental** once the results are fetched.

## Rules that change on a remote

- **Paths.** The remote mirrors the laptop's paths under `/home/catalin/work/phd`. Scripts with hard-coded paths, such as `chain1.sh` and `common1.py`, therefore run unchanged.
- **Workers.** `chain1.sh` fixes `W=31`. A vast.ai container sees every host thread but is limited to its cgroup quota (`/sys/fs/cgroup/cpu.max` on cgroup v2; `cpu/cpu.cfs_quota_us` over `cpu/cpu.cfs_period_us` on v1; e.g. 24.6 of 128 on the first test machine, 61.4 of 256 on a v1 host). `accept.sh` prints it in its last line. Future scripts take the worker count from that quota, minus one.
- **CPU and fans.** The CPU guard, the night cap (V432) and the health monitor's coretemp reading serve the laptop's fans and heat. They are not deployed here. Containers usually have no systemd and no coretemp. Whether the 90 % rule applies on a rented machine is the author's call.
- **Numbers across machines.** A different CPU or build can change results in the last digits, and trajectories can then diverge. The `rows` check shows whether that happens. Every arm of one comparison is trained and evaluated on one platform. A move in the middle of a round is a protocol deviation and goes in the ledger.
- **Seeds.** Seeds follow the same approval rule as on the laptop.
