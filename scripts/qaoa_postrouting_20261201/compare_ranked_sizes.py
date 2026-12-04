#!/usr/bin/env python3
"""Compare the same S3 pilots using p=2/n=12 and the archived p=8/n=6."""
import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
from fractions import Fraction
import multiprocessing as mp
from pathlib import Path
from statistics import mean, stdev
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pilot_rank_route_windows as pilot

batch = pilot.batch
search = pilot.search
summary = pilot.summary
read, dump, sha = pilot.read, pilot.dump, pilot.sha
P8 = batch.GROUP / "qaoa_rank_route_windows_s3_p8_pilot_20261201_v1"


def work(out, case, branch, cpu):
    original = search.local_target
    records = []

    def select(*args):
        return pilot.rank_targets(original, records, *args)

    with patch.object(search, "local_target", select):
        batch.work_branch(out, 2, case, branch, cpu)
    home = batch.path_for(out, 2, case) / f"branch_{branch}"
    dump(home / "TARGET_RANKING.json", records)


def verify_pilot_branch(root, case, branch, depth):
    home = batch.path_for(root, depth, case)
    plan, record = batch.verify_branch_record(home, case, branch, depth)
    folder = home / f"branch_{branch}"
    trace = record["route_generation"]
    batch.require(record["completion"]["completion_attempts"] <= 70 and trace["local_calls"] == 10,
                  "Shared route and completion budgets")
    cap = batch.FROZEN[depth]["quantum"]["optimizer_max_evaluations"]
    executed = 0
    for it in range(10):
        work = folder / f"iteration_{it:04d}" / "local_000"
        result = read(work / "solver" / "RESULT.json")
        training = result["training_evaluations"]
        shots = result["total_shots_actual"]
        case_log = read(work / "CASE.json")
        batch.require(0 < training <= cap and shots == training * 1000 + 10000 and result["p"] == depth
                      and len(case_log["problem"]["ids"]) == batch.FROZEN[depth]["local_order_size"],
                      "Registered quantum execution")
        executed += shots
    batch.require(executed == trace["shots"], "Branch shots")
    ranks = read(folder / "TARGET_RANKING.json")
    batch.require([r["iteration"] for r in ranks] == [1, 3, 5, 7, 9], "Five ranked reassignment rounds")
    for row in ranks:
        if not row["fallback"]:
            target = read(folder / f"iteration_{row['iteration']:04d}" / "local_000" / "CASE.json")
            batch.require(target["case_hash"] == row["case_hash"], "Ranked local target was used")
    return plan, record


def archive_p8(cases, proof):
    archived = {int(row["trial"]): row for row in summary.observations(P8 / "COMPARISON.csv")}
    batch.require(proof["status"] == "PASS" and sha(P8 / "COMPARISON.csv") == proof["comparison_sha256"]
                  and set(archived) == set(pilot.ORDINALS), "Original ranked p=8 results")
    problem, base = batch.PROBLEMS["S3"]
    collected = {}
    for case in cases:
        plans = [verify_pilot_branch(P8, case, branch, 8) for branch in range(4)]
        result_folder = batch.path_for(P8, 8, case)
        trial = read(result_folder / "TRIAL.json")
        winner = min(range(4), key=lambda b: batch.model.candidate_key(plans[b][0], base, branch_id=b))
        plan = plans[winner][0]
        batch.require(trial["branch"] == winner and trial["plan_sha256"] == sha(result_folder / "plan.json")
                      and read(result_folder / "plan.json") == plan, "Archived final ranking")
        batch.single.classical_reference.independent(problem, plan, batch.DUTY)
        row = archived[case["ordinal"]]
        batch.require(float(row["new_D_km"]) == trial["D_km"] and float(row["new_W_min"]) == trial["W_min"]
                      and trial["shots"] == int(row["shots"]), "Archived p=8 CSV")
        collected[case["ordinal"]] = trial
    return collected


def combined(out, cases, p8):
    classical = [r for r in summary.observations(pilot.ORIGINAL / "OBSERVATIONS.csv")
                 if r["scale"] == "S3" and r["method"] == "C_stochastic"]
    batch.require(len(classical) == 30, "S3 reference trial count")
    limits = [min(Fraction(row[f]) for row in classical) for f in ("D_km_exact", "W_min_exact")]
    rows = []
    for case in cases:
        ordinal = case["ordinal"]
        for b in range(4):
            verify_pilot_branch(out, case, b, 2)
        p2 = batch.publish_trial(out, 2, case)
        for depth, trial in ((2, p2), (8, p8[ordinal])):
            row = dict(trial=ordinal, depth=depth, local_order_size=trial["local_order_size"],
                       branch=trial["branch"], D_km=trial["D_km"], W_min=trial["W_min"],
                       D_exact=trial["D_exact"], W_exact=trial["W_exact"],
                       I_dual_B_pct=trial["I_dual_B_pct"], shots=trial["shots"],
                       branch_cpu_s_sum=trial["cpu_s"], max_branch_wall_s=trial["max_branch_wall_s"])
            row["beats_all_OR_both"] = all(Fraction(row[key]) < limit
                                          for key, limit in zip(("D_exact", "W_exact"), limits))
            rows.append(row)
    stats = []
    for depth in (2, 8):
        group = [row for row in rows if row["depth"] == depth]
        d = [Fraction(r["D_exact"]) for r in group]
        w = [Fraction(r["W_exact"]) for r in group]
        stats.append(dict(depth=depth, local_order_size=group[0]["local_order_size"], n=len(group),
                          mean_D_km=float(mean(d)), sample_sd_D_km=stdev(d),
                          mean_W_min=float(mean(w)), sample_sd_W_min=stdev(w),
                          mean_I_dual_B_pct=mean(r["I_dual_B_pct"] for r in group),
                          beats_all_OR_both=sum(r["beats_all_OR_both"] for r in group),
                          mean_shots=mean(r["shots"] for r in group),
                          mean_branch_cpu_s_sum=mean(r["branch_cpu_s_sum"] for r in group)))
    summary.save_csv(out / "COMPARISON.csv", rows)
    summary.save_csv(out / "SUMMARY.csv", stats)
    files = ("REGISTRATION.json", "COMPARISON.csv", "SUMMARY.csv")
    dump(out / "VERIFICATION.json", dict(status="PASS", p2_new_trials=5, p8_archived_trials=5,
                                        branches_per_trial=4, common_seed_cases=len(cases),
                                        checksums={f: sha(out / f) for f in files}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    out = args.output.resolve()
    batch.require(out.is_relative_to(batch.GROUP) and not out.exists(), "New output directory required")
    original = batch.load_frozen(pilot.ORIGINAL)
    p8_registration = read(P8 / "REGISTRATION.json")
    cases = p8_registration["cases"]
    batch.require(tuple(c["ordinal"] for c in cases) == pilot.ORDINALS and
                  all(c["scale"] == "S3" for c in cases), "Same five S3 cases and seed streams")
    batch.require(sha(Path(pilot.__file__)) == p8_registration["sha256"][pilot.__file__],
                  "The same OD ranking implementation")
    p8 = archive_p8(cases, read(P8 / "VERIFICATION.json"))
    old_pins = dict(line.split(maxsplit=1)[::-1] for line in
                    (pilot.ORIGINAL / "SHA256SUMS").read_text().splitlines())
    batch.require(sha(pilot.ORIGINAL / "OBSERVATIONS.csv") == old_pins["OBSERVATIONS.csv"],
                  "Archived comparator checksum")
    policy = p8_registration["policy"]
    batch.resources.budget(policy)
    out.mkdir()
    pins = [Path(__file__).resolve(), Path(pilot.__file__), P8 / "REGISTRATION.json", P8 / "VERIFICATION.json",
            pilot.ORIGINAL / "REGISTRATION.json", pilot.ORIGINAL / "OBSERVATIONS.csv"]
    registration = out / "REGISTRATION.json"
    dump(registration, dict(scope="paired S3 exploratory comparison", case_seed_origin=str(P8), cases=cases,
                            depths=[2, 8], settings={str(p): batch.FROZEN[p] for p in (2, 8)},
                            common_QAOA_calls_per_branch=10, policy=policy,
                            initial_plan=original["scales"]["S3"], sha256={str(p): sha(p) for p in pins}))
    for case in cases:
        batch.path_for(out, 2, case).mkdir(parents=True)
    with batch.resources.acquire(out, sha(registration), policy, "ranked-sizes-pilot-v1", "run",
                                 python_flags=("-I", "-B")):
        with ProcessPoolExecutor(max_workers=20, mp_context=mp.get_context("fork")) as pool:
            jobs = [pool.submit(work, out, case, branch, policy["worker_cpus"][4 * i + branch])
                    for i, case in enumerate(cases) for branch in range(4)]
            for done, job in enumerate(as_completed(jobs), start=1):
                job.result()
                print(f"p=2: {done}/20 branches", flush=True)
        combined(out, cases, p8)
    print(read(out / "VERIFICATION.json"), flush=True)


if __name__ == "__main__":
    main()
