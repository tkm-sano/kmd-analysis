#!/usr/bin/env python3
"""Run the frozen 90-trial comparison of the OD-ranked p=2 / 12-stop design."""
import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
from fractions import Fraction
import multiprocessing as mp
from pathlib import Path
from statistics import mean
import sys
from time import monotonic, time_ns

sys.path.insert(0, str(Path(__file__).resolve().parent))
import compare_ranked_sizes as ranked

batch, pilot, aggregate = ranked.batch, ranked.pilot, ranked.summary
read, dump, sha = ranked.read, ranked.dump, ranked.sha
DEPTH = 2
VERSION = "qaoa-od-ranked-p2-n12-formal-20261201-v1"
METHOD = "D_quantum_postrouting_ranked_p2"
BASELINE = "D_quantum_postrouting_p2"
PILOT = batch.GROUP / "qaoa_rank_route_windows_s3_p2_p8_20261201_v1"


def checked_references():
    prior = batch.load_frozen(pilot.ORIGINAL)
    proof = read(PILOT / "VERIFICATION.json")
    batch.require(proof["status"] == "PASS" and proof["p2_new_trials"] == 5
                  and proof["branches_per_trial"] == 4, "Required p=2 ranked pilot")
    for name, digest in proof["checksums"].items():
        batch.require(sha(PILOT / name) == digest, f"Pilot checksum: {name}")
    original_index = {parts[1]: parts[0] for line in (pilot.ORIGINAL / "SHA256SUMS").read_text().splitlines()
                      if (parts := line.split(maxsplit=1))}
    for name in ("REGISTRATION.json", "OBSERVATIONS.csv", "VERIFICATION.json"):
        batch.require(sha(pilot.ORIGINAL / name) == original_index[name], f"Formal reference checksum: {name}")
    for name, digest in read(pilot.ORIGINAL / "VERIFICATION.json")["depths"]["2"]["hashes"].items():
        batch.require(sha(pilot.ORIGINAL / "p2" / name) == digest, f"Prior p=2 checksum: {name}")
    for text, digest in read(PILOT / "REGISTRATION.json")["sha256"].items():
        batch.require(sha(Path(text)) == digest, f"Ranked pilot source/input: {text}")
    return prior


def registration(prior):
    cfg = next(d for d in prior["depths"] if d["depth"] == DEPTH)
    sources = [Path(__file__).resolve(), Path(ranked.__file__), Path(pilot.__file__),
               pilot.ORIGINAL / "REGISTRATION.json", pilot.ORIGINAL / "SHA256SUMS",
               pilot.ORIGINAL / "OBSERVATIONS.csv", pilot.ORIGINAL / "p2" / "OBSERVATIONS.csv",
               PILOT / "REGISTRATION.json", PILOT / "VERIFICATION.json"]
    return dict(version=VERSION, scale_inputs=prior["scales"], configuration=cfg,
                policy=prior["policy"], outer_trials=90, branches=360,
                branch_local_iterations=10, branch_physical_eval_cap=70,
                strategy="apply the pilot directed OD ranking to existing reassignment moves and "
                         "windows containing incoming stops; keep the current-route rounds, "
                         "distance-only transitions, four branches and shared final selection",
                seed_rule="reuse the corresponding registered p=2 outer case and its four branch seeds",
                sha256={str(p): sha(p) for p in sources})


def checked_branch(out, case, branch, cpu):
    folder = batch.path_for(out, DEPTH, case) / f"branch_{branch}"
    if (folder / "TARGET_RANKING.json").is_file():
        ranked.verify_pilot_branch(out, case, branch, DEPTH)
        return
    if (folder / "RESULT.json").is_file():
        preserved = folder.parent / "incomplete_attempts"
        preserved.mkdir(exist_ok=True)
        folder.rename(preserved / f"branch_{branch}_{time_ns()}")
    ranked.work(out, case, branch, cpu)
    ranked.verify_pilot_branch(out, case, branch, DEPTH)


def paired_diff(scale, current, original):
    old = {int(row["outer"]): row for row in original}
    deltas = []
    for row in current:
        reference = old[int(row["outer"])]
        d, w, i = (Fraction(row[f"{k}_exact"]) - Fraction(reference[f"{k}_exact"])
                   for k in aggregate.FIELDS)
        deltas.append((d, w, i))
    d, w, i = zip(*deltas)
    return dict(scale=scale, trials=len(deltas), mean_delta_D_km=float(mean(d)),
                mean_delta_W_min=float(mean(w)), mean_delta_I_dual_pp=float(mean(i)),
                D_lower=sum(x < 0 for x in d), W_lower=sum(x < 0 for x in w),
                both_lower=sum(a < 0 and b < 0 for a, b in zip(d, w)),
                I_dual_higher=sum(x > 0 for x in i))


def report(out, cfg):
    rows, branches, groups = aggregate.depth_rows(out, cfg)
    for row in (*rows, *branches):
        row["method"] = METHOD
    old = aggregate.observations(pilot.ORIGINAL / "p2" / "OBSERVATIONS.csv")
    descriptive, contrasts, paired = [], [], []
    for scale in aggregate.SCALES:
        current = [r for r in rows if r["scale"] == scale]
        earlier = [r for r in old if r["scale"] == scale]
        classic = groups[scale, "C_stochastic"]
        for label, values in ((METHOD, current), (BASELINE, earlier), ("C_stochastic", classic)):
            descriptive.extend(aggregate.all_stats(scale, label, values))
        for label, values in ((BASELINE, earlier), ("C_stochastic", classic)):
            contrasts.append(aggregate.pair_comparison(scale, METHOD, label, current, values))
        paired.append(paired_diff(scale, current, earlier))
    files = {"OBSERVATIONS.csv": [*rows, *old, *(r for s in aggregate.SCALES for r in groups[s, "C_stochastic"])],
             "BRANCHES.csv": branches, "SUMMARY.csv": descriptive, "COMPARISONS.csv": contrasts,
             "PAIRED_P2.csv": paired}
    for name, records in files.items():
        aggregate.save_csv(out / name, records)
    dump(out / "SUMMARY.json", dict(descriptive=descriptive, comparisons=contrasts, paired_p2=paired))
    paths = ["REGISTRATION.json", *files, "SUMMARY.json"]
    dump(out / "VERIFICATION.json", dict(status="PASS", trials=len(rows), branches=len(branches),
                                        local_problems=sum(r["local_calls"] for r in rows),
                                        shots=sum(r["shots"] for r in rows),
                                        hashes={name: sha(out / name) for name in paths}))
    paths.append("VERIFICATION.json")
    stamp = out / ".SHA256SUMS.pending"
    stamp.write_text("".join(f"{sha(out / name)}  {name}\n" for name in paths))
    stamp.replace(out / "SHA256SUMS")


def run(out):
    prior = checked_references()
    current = registration(prior)
    batch.require(out.is_relative_to(batch.GROUP), "A dedicated output directory under output/iterative_d3")
    out.mkdir(parents=True, exist_ok=True)
    path = out / "REGISTRATION.json"
    if path.exists():
        batch.require(read(path) == current, "The fixed formal design changed")
    else:
        batch.require(not any(out.iterdir()), "New output directory must be empty")
        dump(path, current)
    policy = current["policy"]
    cpus = policy["worker_cpus"]
    wave_size = len(cpus) // 4
    config = current["configuration"]
    cases = sorted(config["cases"], key=lambda c: (c["ordinal"], c["scale"]))
    done = 0
    started = monotonic()

    def progress(state, **extra):
        batch.atomic(out / "PROGRESS.json", dict(state=state, completed=done, expected=90,
                                                 updated_utc=batch.stamp(),
                                                 invocation_wall_s=monotonic() - started, **extra))

    with batch.resources.acquire(out, sha(path), policy, VERSION, "run", python_flags=("-I", "-B")):
        pending = []
        for c in cases:
            folder = batch.path_for(out, DEPTH, c)
            folder.mkdir(parents=True, exist_ok=True)
            if (folder / "TRIAL.json").is_file():
                batch.publish_trial(out, DEPTH, c)
                done += 1
            else:
                pending.append(c)
        for start in range(0, len(pending), wave_size):
            wave = pending[start:start + wave_size]
            active = [f"{c['scale']}_T{c['ordinal']:03d}" for c in wave]
            progress("RUNNING", wave=active)
            branch_counts = {label: 0 for label in active}
            errors = []
            with ProcessPoolExecutor(max_workers=4 * len(wave), mp_context=mp.get_context("fork")) as pool:
                jobs = {pool.submit(checked_branch, out, case, b, cpus[4*i+b]): (case, b, active[i])
                        for i, case in enumerate(wave) for b in range(4)}
                for job in as_completed(jobs):
                    case, b, name = jobs[job]
                    try:
                        job.result()
                        branch_counts[name] += 1
                        if branch_counts[name] == 4:
                            row = batch.publish_trial(out, DEPTH, case)
                            done += 1
                            print(f"{done}/90 {name} D={row['D_km']:.4f} W={row['W_min']:.3f}", flush=True)
                    except Exception as error:
                        errors.append(dict(trial=name, branch=b, error=repr(error)))
                    progress("RUNNING", wave=active, errors=errors)
            if errors:
                progress("INCOMPLETE", wave=active, errors=errors)
                raise RuntimeError(errors)
        batch.require(done == 90, "All 90 formal trials")
        progress("VALIDATING")
        report(out, config)
        progress("VERIFIED")
    print("90 outer trials and 360 branches verified", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    run(parser.parse_args().output.resolve())
