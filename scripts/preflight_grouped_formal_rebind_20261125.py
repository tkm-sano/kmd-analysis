#!/usr/bin/env python3
"""Read-only scientific registration checks and an isolated no-worker lease probe."""
import argparse
from collections import Counter
from contextlib import contextmanager
import csv
import fcntl
from hashlib import file_digest
import json
from io import StringIO
import os
from pathlib import Path
import stat
import subprocess
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
DEFAULT = ROOT / "output/iterative_d3/formal_J30_grouped_v2_rebind_20261125"
MANAGED = ROOT / "output/iterative_d3/formal_J30_grouped_v2"


def sha(path):
    with Path(path).open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def read(path):
    return json.loads(Path(path).read_bytes())


def verify_pins(pins):
    for path, expected in pins.items():
        if sha(path) != expected:
            raise ValueError(f"SHA256_MISMATCH:{path}")


def environment(executable):
    snippet = """
import hashlib, importlib.metadata as meta, json, pathlib, platform, sys
installed = {d.metadata['Name'].lower(): d.version for d in meta.distributions()}
exe = pathlib.Path(sys.executable).resolve()
with exe.open('rb') as stream:
    digest = hashlib.file_digest(stream, 'sha256').hexdigest()
print(json.dumps(dict(executable=sys.executable, resolved_executable=str(exe),
    executable_sha256=digest, version=sys.version, platform=platform.platform(),
    packages={k:installed.get(k) for k in (
        'numpy','scipy','ortools','qiskit','qiskit-aer','pandas','matplotlib')})))
"""
    env = dict(os.environ)
    for key in ("LD_LIBRARY_PATH", "PYTHONHOME", "PYTHONPATH", "CONDA_PREFIX"):
        env.pop(key, None)
    return json.loads(subprocess.check_output([executable, "-I", "-B", "-c", snippet], env=env, timeout=60))


def no_start(out):
    if any((out / name).exists() for name in (
            "EXECUTION_STARTED.json", "EXECUTION.lock", "trials", "COMPLETE.json")):
        raise ValueError(f"FORMAL_EXECUTION_ARTIFACT_PRESENT:{out}")


def private_registry(path):
    path = Path(path)
    if not path.is_relative_to(ROOT.parent) or path != path.resolve():
        raise ValueError("REGISTRY_MUST_BE_A_REAL_HOME_PATH")
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise ValueError("UNSAFE_HOME_REGISTRY")
    return path


@contextmanager
def bound_registry(resources, path):
    """Override the archived registry locator only in the designated controller."""
    registry = private_registry(path)
    with patch.object(resources, "registry_path", lambda: registry):
        yield registry


def lease_probe(entry, resources, out, root, test_root, manifest_hash):
    if not test_root.is_relative_to(ROOT.parent) or test_root == root or test_root.is_relative_to(root):
        raise ValueError("LEASE_TEST_REQUIRES_SEPARATE_HOME_SCRATCH")
    if test_root == out or test_root.is_relative_to(out):
        raise ValueError("LEASE_TEST_MUST_STAY_OUTSIDE_REGISTRATION")
    actual = private_registry(root)
    # Probe the registered location for exclusion without initializing a formal run.
    with os.fdopen(os.open(actual / "LEASE.lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600), "rb+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        sibling = """
import fcntl, os, sys
fd = int(sys.argv[1])
fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
with open(sys.argv[2],'rb+') as independent:
    try: fcntl.flock(independent,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError: sys.exit(0)
raise SystemExit(3)
"""
        subprocess.run(
            [sys.executable, "-I", "-B", "-c", sibling, str(lock.fileno()), str(actual / "LEASE.lock")],
            pass_fds=(lock.fileno(),), check=True, timeout=10,
        )
        if (actual / "ACTIVE.json").exists():
            raise ValueError("FORMAL_LEASE_ACTIVE_OR_REQUIRES_REVIEW")
    # Exercise preserved acquire/release and the run/resume mismatch guards with empty mock registrations.
    registry = test_root / "mock-registry"
    trial = test_root / "mock-output"
    trial.mkdir(parents=True)
    mock = {"version": "PRECHECK_ONLY", "cases": []}
    (trial / "MANIFEST.json").write_text(json.dumps(mock))
    with bound_registry(resources, registry):
        with resources.acquire(trial, manifest_hash, entry.pilot.POLICY, "PRECHECK_ONLY", "probe") as lease:
            if set(os.sched_getaffinity(0)) != {entry.pilot.POLICY["controller_cpu"]}:
                raise ValueError("MOCK_CONTROLLER_AFFINITY_MISMATCH")
            run = lease.run
            try:
                with resources.acquire(trial, manifest_hash, entry.pilot.POLICY, "PRECHECK_ONLY", "duplicate"):
                    raise ValueError("DOUBLE_LEASE_ACQUIRED")
            except resources.Unavailable as exc:
                if str(exc) != "COOPERATIVE_LEASE_BUSY":
                    raise
        if not (run / "RELEASE.json").is_file() or (registry / "ACTIVE.json").exists():
            raise ValueError("MOCK_LEASE_RELEASE_MISMATCH")
        with patch.object(entry, "execution_preflight", return_value=(mock, {})):
            for resume, marker in ((True, False), (False, True)):
                if marker:
                    (trial / "EXECUTION_STARTED.json").write_text("{}")
                try:
                    entry.execute(trial, resume)
                except ValueError as exc:
                    if str(exc) != "MATCH_RUN_OR_RESUME_TO_FORMAL_STATE":
                        raise
                else:
                    raise ValueError("MOCK_START_RESUME_MISMATCH_ACCEPTED")
    return {"registry": str(actual), "inherited_flock": "PASS", "independent_lock_exclusion": "PASS",
            "archived_acquire_release_and_competition": "PASS", "invalid_start_resume_guards": "PASS",
            "mock_registry": str(registry), "workers_submitted": 0}


def validate(out):
    m, freeze = (read(out / key) for key in ("MANIFEST.json", "FREEZE_RECORD.json"))
    if (out != DEFAULT or freeze["status"] != "HOLD" or freeze["registration_status"] != "FROZEN"
            or freeze["manifest_sha256"] != sha(out / "MANIFEST.json") or m["formal_activation"]
            or m["launch_authorized"] or m["formal_observations"] or m["formal_workers"]):
        raise ValueError("FORMAL_PRECHECK_REQUIRES_FROZEN_NONEXECUTABLE_REGISTRATION")
    verify_pins({out / k: v for k, v in m["registration_hashes"].items()})
    verify_pins(m["input_hashes"])
    verify_pins(m["evidence_hashes"])
    no_start(out)
    no_start(MANAGED)
    mirror = read(out / "MIRROR_BINDING.json")
    archived = Path(mirror["mirror"])
    runtime = Path(mirror["execution_view"])
    pinned = m["code_hashes"]
    demand = mirror["additional_dependencies"]
    if len(pinned) != 249 or len(demand) != 9 or set(pinned) & set(demand):
        raise ValueError("INVALID_EXECUTION_VIEW_INVENTORY")
    for tree, pins in ((archived, pinned), (runtime, pinned | demand)):
        files = {str(p.relative_to(tree)) for p in tree.rglob("*") if p.is_file()}
        if files != set(pins) or any(p.is_symlink() for p in tree.rglob("*")):
            raise ValueError(f"MIRROR_FILE_INVENTORY:{tree}")
        verify_pins({tree / p: h for p, h in pins.items()})
    old = read(MANAGED / "MANIFEST.json")
    for key in ("cases", "input_hashes", "fixed_initials", "grouped_conditions",
                "classical_configuration", "comparison_keys", "seed_table", "code_hashes"):
        if m[key] != old[key]:
            raise ValueError(f"UNAPPROVED_SCIENTIFIC_CHANGE:{key}")
    changeable = {"classical_python", "branch_python"}
    if ({k: v for k, v in m["configuration"].items() if k not in changeable}
            != {k: v for k, v in old["configuration"].items() if k not in changeable}):
        raise ValueError("UNAPPROVED_CONFIG_CHANGE")
    config = m["configuration"]
    search = config["search"]
    if (search["local_order_size"], config["p"], config["optimization_shots"], config["final_shots"],
            search["quantum"]["optimizer_max_evaluations"], search["quantum"]["initial_angles"],
            config["physical_cores"], search["outer_iterations"], search["physical_completion_budget"]) != (
                12, 2, 1000, 10000, 24, [0.3, 0.2, 0.3, 0.2], 4, 10, 70):
        raise ValueError("APPROVED_SETTINGS_MISMATCH")
    stats = read(m["statistics_freeze"]["path"])
    if stats["formal_J_status"] != "FROZEN" or stats["formal_J"] != m["formal_J"] or m["formal_J"] != 30:
        raise ValueError("FORMAL_J_BINDING")
    cases = m["cases"]
    if len({c["trial_id"] for c in cases}) != 90 or Counter(c["scale"] for c in cases) != {"S1":30,"S2":30,"S3":30}:
        raise ValueError("TRIAL_INVENTORY_MISMATCH")
    sys.path[:0] = [str(runtime / "scripts"), str(runtime / "src")]
    import run_grouped_formal_v2 as entry
    from kmd_toc.frozen_demand import load_frozen_demand
    from kmd_toc.iterative_d3 import rng_v2
    with (out / "SEEDS.csv").open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    if len(rows) != 108438 or sha(out / "SEEDS.csv") != m["seed_table"]["sha256"]:
        raise ValueError("SEED_TABLE_INTEGRITY")
    contexts = list(dict.fromkeys((r["stage"], r["scale"], int(r["trial"])) for r in rows))
    expected, _ = rng_v2.build([rng_v2.context(*c) for c in contexts], excluded=config["excluded_pilot_seeds"])
    if rows != list(csv.DictReader(StringIO(expected, newline=""))) or Counter(r["stage"] for r in rows) != {"pilot":3498,"formal":104940}:
        raise ValueError("SEED_TABLE_DERIVATION_MISMATCH")
    row_map = {(r["scale"], int(r["trial"]), r["group"], int(r["branch"])): int(r["effective_seed"])
               for r in rows if r["stage"] == "formal" and r["purpose"] in (
                   "trial-identity", "routing-and-cp", "branch-identity")}
    for c in cases:
        scale, index = c["scale"], c["outer_index"]
        if (row_map[scale,index,"trial",-1], row_map[scale,index,"C_Idual",-1],
                [row_map[scale,index,"D_shared",b] for b in range(4)]) != (c["seed"], c["C_seed"], c["branch_seeds"]):
            raise ValueError("TRIAL_SEED_BINDING")
    for scale,n in (("S1",1000),("S2",2000),("S3",4000)):
        c = next(x for x in cases if x["scale"] == scale)
        problem = entry.pilot.load_problem(c["input"], config["rest_options"])
        fixed = m["fixed_initials"][scale]
        if (len(problem.stops) != n or load_frozen_demand(scale,method_id="B").N != n
                or problem.fingerprint != c["problem_hash"] or problem.od.fingerprint != c["od_hash"]
                or sha(out / scale / "B/plan.json") != fixed["plan_sha256"]):
            raise ValueError("FROZEN_INPUT_BINDING")
    for role, recorded in m["environment"].items():
        if environment(recorded["executable"]) != recorded:
            raise ValueError(f"RUNTIME_FINGERPRINT_CHANGED:{role}")
    try:
        entry.load_registration(out)
    except ValueError as exc:
        if str(exc) != "GROUPED_FORMAL_FREEZE_BINDING":
            raise
    else:
        raise ValueError("LEGACY_EXECUTION_GATE_ACCEPTED_NEW_REGISTRATION")
    return entry, m


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--output", type=lambda v: Path(v).resolve(), default=DEFAULT)
    cli.add_argument("--lease-test-scratch", type=lambda v: Path(v).resolve())
    args = cli.parse_args()
    entry, m = validate(args.output)
    visible = entry.resources.budget(entry.pilot.POLICY)
    lease = None
    if args.lease_test_scratch:
        lease = lease_probe(entry, entry.resources, args.output, Path(m["execution_management"]["registry"]),
                            args.lease_test_scratch, sha(args.output / "MANIFEST.json"))
    print(json.dumps({"preflight": "PASS", "registration": "FROZEN", "formal_execution": "HOLD",
                      "cases": 90, "seed_rows": 108438, "workers_submitted": 0, "formal_observations": 0,
                      "visible_resources": visible, "lease_validation": lease}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
