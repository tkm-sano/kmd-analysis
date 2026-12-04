#!/usr/bin/env python3
"""Run the comparison-series v7 common reception allocation, S1 through S3."""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor, as_completed
from fractions import Fraction
import multiprocessing as mp
import os
from pathlib import Path
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import formal_ranked_reception as v6

formal, batch, aggregate, replay = v6.formal, v6.batch, v6.aggregate, v6.replay
read, dump, sha = v6.read, v6.dump, v6.sha
model, methods, search = v6.model, v6.methods, v6.search
VERSION = "qaoa-comparison-v7-common-reception-p2-n12"
METHOD = "D_quantum_common_reception_p2_v7"
BASE = replay.QAOA
PILOT_IDS = range(5)


def complete(problem, base, duty, cfg, branch, bank, last, trace):
    encoder = search.RouteEncoding(problem)
    initial = trace["initial_route_hash"]
    base_routes = replay.decode_routes(base["routes"])
    base_calls = tuple(base["calls_s"])
    seen = {(initial, base_calls)}
    attempts, feasible = [], defaultdict(list)
    best = base

    def evaluate(kind, key, routes, calls):
        nonlocal best
        calls = tuple(calls)
        if (key, calls) in seen:
            return False
        seen.add((key, calls))
        record = dict(kind=kind, route_hash=key, calls=list(calls))
        attempts.append(record)
        try:
            plan = model.evaluate(problem, routes, calls, duty)
        except model.ScheduleError as exc:
            record.update(status="INFEASIBLE", reason=str(exc))
        else:
            rank = model.candidate_key(plan, base, branch_id=branch)
            adopted = rank < model.candidate_key(best, base, initial=best is base, branch_id=branch)
            record.update(status="FEASIBLE", adopted=adopted, physical_hash=plan["physical_hash"],
                          D_exact=plan["D_exact"], W_exact=plan["W_exact"])
            if kind != "initial_reception":
                feasible[key].append(plan)
            if adopted:
                best = plan
        return True

    for i in range(cfg["reception_moves_per_branch"]):
        evaluate("initial_reception", initial, base_routes, methods.call_move(problem, base_routes, best["calls_s"], i))
    initial_used = len(attempts)
    alternative = tuple(best["calls_s"])
    keys = v6.route_keys(bank, last, initial, 25)
    by_distance = {key: encoder.score(bank[key]) for key in keys}
    routes = {key: {slot: tuple(problem.od.ids[i] for i in nodes)
                    for slot, nodes in zip(encoder.slots, bank[key]) if nodes} for key in keys}

    for key in keys:
        evaluate("routing_with_initial_calls", key, routes[key], base_calls)
    top = sorted(keys, key=lambda k: (by_distance[k], k))[:15]
    for key in top:
        calls = methods.work_calls(problem, routes[key], duty["loading_s"])
        evaluate("routing_with_reception", key, routes[key], alternative if calls == base_calls else calls)

    def best_wait_plan(key):
        return min(feasible[key], key=lambda p: (Fraction(p["W_exact"]), tuple(p["calls_s"])))

    eligible = [key for key in top if feasible[key]]
    targeted = {}
    selected = eligible[:1]
    if len(eligible) > 1:
        selected.append(min(eligible[1:], key=lambda k: (Fraction(best_wait_plan(k)["W_exact"]), by_distance[k], k)))
    starting = len(attempts)
    for key in selected:
        current_plan = best_wait_plan(key)
        targeted[key] = 0
        for calls in replay.reception_options(problem, current_plan, duty):
            if evaluate("additional_reception", key, routes[key], calls):
                targeted[key] += 1
            if targeted[key] == 5:
                break
    expected = initial_used + 50
    batch.require(len(attempts) <= expected <= 70 and starting <= initial_used + 40,
                  "Fixed 25+15+10 evaluation allocations")
    batch.single.classical_reference.independent(problem, best, duty)
    return best, dict(initial_physical_hash=base["physical_hash"], candidates=attempts,
                      completion_attempts=len(attempts), feasible=sum(r["status"] == "FEASIBLE" for r in attempts),
                      initial_reception_used=initial_used, reallocated_used=sum(targeted.values()),
                      planned_budget=expected, first_routes=keys, second_routes=top, targets=targeted)


def pilot_job(scale, ordinal, branch, cpu):
    os.sched_setaffinity(0, {cpu})
    problem, base = batch.PROBLEMS[scale]
    source = replay.recorded_qaoa(scale, ordinal, branch)
    saved = read(source / "ROUTE_BANK.json")

    def slots(entries):
        return tuple(tuple(route) for route in entries)

    bank = {key: slots(entries) for key, entries in saved["route_bank"].items()}
    plan, result = complete(problem, base, batch.DUTY, batch.OR_CONFIG, branch, bank,
                            slots(saved["returned_slots"]), saved["trace"])
    validate_allocation(result)
    previous = read(source / "RESULT.json")["completion"]
    batch.require(result["completion_attempts"] <= previous["completion_attempts"], "Pilot paired budget")
    return plan, result


def validate_allocation(result):
    kinds = Counter(row["kind"] for row in result["candidates"])
    batch.require(kinds["routing_with_initial_calls"] <= 25 and kinds["routing_with_reception"] <= 15
                  and kinds["additional_reception"] <= 10 and
                  len({(row["route_hash"], tuple(row["calls"])) for row in result["candidates"]}) == sum(kinds.values())
                  and all(count <= 5 for count in result["targets"].values())
                  and (result["completion_attempts"] == sum(kinds.values()) <= result["planned_budget"] <= 70),
                  "Actual and planned evaluation counts")


def run_pilot(out, policy, hashes):
    results = []
    for scale in aggregate.SCALES:
        cases = [(i, b) for i in PILOT_IDS for b in range(4)]
        _, base = batch.PROBLEMS[scale]
        with ProcessPoolExecutor(max_workers=20, mp_context=mp.get_context("fork")) as pool:
            jobs = {pair: pool.submit(pilot_job, scale, *pair, cpu) for pair, cpu in zip(cases, policy["worker_cpus"])}
            for ordinal in PILOT_IDS:
                trials = [jobs[ordinal, branch].result() for branch in range(4)]
                branch = min(range(4), key=lambda i: model.candidate_key(trials[i][0], base, branch_id=i))
                plan = trials[branch][0]
                folder = out / "pilot" / f"{scale}_T{ordinal:03d}"
                folder.mkdir(parents=True, exist_ok=True)
                batch.atomic(folder / "plan.json", plan)
                batch.atomic(folder / "BRANCHES.json", [r for _, r in trials])
                results.append(dict(scale=scale, ordinal=ordinal, branch=branch,
                                    evaluations=sum(r["completion_attempts"] for _, r in trials),
                                    new_reception_evaluations=sum(r["reallocated_used"] for _, r in trials),
                                    **batch.single.quality(plan, base)))
        print(f"pilot {scale}: 5 archived-route trials verified", flush=True)
    aggregate.save_csv(out / "PILOT.csv", results)
    dump(out / "PILOT_VERIFICATION.json", dict(status="PASS", outer_trials=15, branches=60,
                                               fresh_quantum_calls=0, csv_sha256=sha(out / "PILOT.csv"),
                                               design_sha256=hashes))


def worker(out, case, branch, cpu):
    with patch.object(search, "complete_routes", complete):
        formal.checked_branch(out, case, branch, cpu)
    folder = batch.path_for(out, 2, case) / f"branch_{branch}"
    previous = replay.recorded_qaoa(case["scale"], case["ordinal"], branch)
    r = read(folder / "RESULT.json")["completion"]
    original = read(previous / "RESULT.json")["completion"]
    validate_allocation(r)
    batch.require(r["initial_reception_used"] == sum(x["kind"] == "initial_reception" for x in original["candidates"])
                  and r["completion_attempts"] <= original["completion_attempts"], "Control budget and initial calls")
    for key in ("route_bank", "returned_slots"):
        batch.require(read(folder / "ROUTE_BANK.json")[key] == read(previous / "ROUTE_BANK.json")[key],
                      "Fresh v5-equivalent route generation")


def publish(out, cfg):
    rows, branches, groups = aggregate.depth_rows(out, cfg)
    old = [r for r in aggregate.observations(BASE / "OBSERVATIONS.csv") if r["method"] == formal.METHOD]
    stats, contrasts, paired, times = [], [], [], []
    for row in (*rows, *branches):
        row["method"] = METHOD
    for row in branches:
        case = out / "p2" / "trials" / row["trial"] / f"branch_{row['branch']}"
        c = read(case / "RESULT.json")["completion"]
        row.update(receipt_evaluations=c["reallocated_used"], initial_receipt_evaluations=c["initial_reception_used"],
                   planned_completion_evaluations=c["planned_budget"])
    for item in rows:
        scale, ordinal = item["scale"], item["outer"]
        before, after = (v6.read_plan(root, ordinal, scale) for root in (BASE, out))
        times.append(dict(scale=scale, trial=ordinal, **{label: float(f(after) - f(before)) for label, f in (
            ("W1_delta_min", lambda p: replay.wait_by_trip(p, 1)), ("W2_delta_min", lambda p: replay.wait_by_trip(p, 2)),
            ("pre_reception_delta_min", lambda p: Fraction(sum(t["before_reception_since_shift_s"] or 0
                                                               for t in p["trips"]), 60)),
        )}))
    reference_rows = []
    for scale in aggregate.SCALES:
        now = [r for r in rows if r["scale"] == scale]
        earlier = [r for r in old if r["scale"] == scale]
        reference = groups[scale, "C_stochastic"]
        reference_rows.extend(reference)
        for method, choices in ((METHOD, now), (formal.METHOD, earlier), ("C_stochastic", reference)):
            stats.extend(aggregate.all_stats(scale, method, choices))
        for method, choices in ((formal.METHOD, earlier), ("C_stochastic", reference)):
            contrasts.append(aggregate.pair_comparison(scale, METHOD, method, now, choices))
        paired.append(formal.paired_diff(scale, now, earlier))
    outputs = {"OBSERVATIONS.csv": [*rows, *old, *reference_rows], "BRANCHES.csv": branches, "SUMMARY.csv": stats,
               "COMPARISONS.csv": contrasts, "PAIRED_P2.csv": paired, "WAIT_BY_TRIP.csv": times}
    for name, data in outputs.items():
        aggregate.save_csv(out / name, data)
    files = ("DESIGN.json", "REGISTRATION.json", "PILOT.csv", "PILOT_VERIFICATION.json", *outputs)
    batch.atomic(out / "VERIFICATION.json", dict(status="PASS", trials=90, branches=360,
                                                scope="S1–S3 by scale, fresh QAOA and common reception allocation",
                                                fresh_local_calls=sum(r["local_calls"] for r in rows),
                                                shots=sum(r["shots"] for r in rows),
                                                hashes={name: sha(out / name) for name in files}))
    (out / "SHA256SUMS").write_text("".join(f"{sha(out / name)}  {name}\n"
                                           for name in (*files, "VERIFICATION.json")))


def run(out):
    prior = v6.checked_sources()
    policy = prior["policy"] | {"worker_cpus": prior["policy"]["worker_cpus"] + [0, 1, 97, 98],
                                "reserve_MiB": 84 * 1024}
    batch.resources.budget(policy)
    batch.require(out.is_relative_to(batch.GROUP), "Dedicated output")
    out.mkdir(parents=True, exist_ok=True)
    source = formal.registration(prior)
    pins = [Path(__file__).resolve(), Path(v6.__file__), Path(replay.__file__), BASE / "VERIFICATION.json"]
    design = source | dict(version=VERSION, policy=policy, scale_order=list(aggregate.SCALES),
                           strategy="v5 route generation, unchanged initial-reception search, common 25+15+10 completion",
                           completion_slots=dict(first_route_plans=25, second_route_plans=15, extra=2 * 5),
                           pilot_archived_v5_trials=list(PILOT_IDS),
                           pilot_fresh_executions=0, formal_fresh_executions=90,
                           sha256=source["sha256"] | {str(path): sha(path) for path in pins})
    design_file = out / "DESIGN.json"
    if design_file.exists():
        batch.require(read(design_file) == design, "Fixed prospective design")
    else:
        batch.require(not any(out.iterdir()), "Clean output directory")
        dump(design_file, design)
    design_hash = sha(design_file)
    done = Counter()

    def status(state, scale=None, **info):
        batch.atomic(out / "PROGRESS.json", dict(state=state, active_scale=scale, total_complete=sum(done.values()),
                                                 complete_per_scale={s: done[s] for s in aggregate.SCALES},
                                                 expected_total=90, updated_utc=batch.stamp(), **info))

    with batch.resources.acquire(out, design_hash, policy, VERSION, "run", python_flags=("-I", "-B")):
        pilot = out / "PILOT_VERIFICATION.json"
        if not pilot.exists():
            status("PILOT")
            run_pilot(out, policy, design_hash)
        proof = read(pilot)
        batch.require(proof["status"] == "PASS" and proof["design_sha256"] == design_hash and
                      proof["csv_sha256"] == sha(out / "PILOT.csv"), "Verified design before formal registration")
        registration = out / "REGISTRATION.json"
        declared = dict(version=VERSION, design_sha256=design_hash, pilot_sha256=sha(pilot), formal_J_per_scale=30)
        if registration.exists():
            batch.require(read(registration) == declared, "Formal registration")
        else:
            dump(registration, declared)
        cfg = design["configuration"]
        cpus = policy["worker_cpus"]
        for scale in aggregate.SCALES:
            pending = []
            for case in sorted((c for c in cfg["cases"] if c["scale"] == scale), key=lambda c: c["ordinal"]):
                folder = batch.path_for(out, 2, case)
                folder.mkdir(parents=True, exist_ok=True)
                receipt = folder / "TRIAL.json"
                if receipt.exists():
                    previous = read(receipt)
                    batch.require(previous["status"] == "PASS" and previous["plan_sha256"] == sha(folder / "plan.json"),
                                  "Saved trial integrity")
                    done[scale] += 1
                else:
                    pending.append(case)
            for start in range(0, len(pending), 10):
                wave = pending[start:start + 10]
                names = [f"{scale}_T{c['ordinal']:03d}" for c in wave]
                status("RUNNING", scale, wave=names)
                completed = Counter()
                failures = []
                with ProcessPoolExecutor(max_workers=4 * len(wave), mp_context=mp.get_context("fork")) as pool:
                    jobs = {pool.submit(worker, out, case, b, cpus[4 * i + b]): (case, b)
                            for i, case in enumerate(wave) for b in range(4)}
                    for job in as_completed(jobs):
                        case, b = jobs[job]
                        ordinal = case["ordinal"]
                        try:
                            job.result()
                            completed[ordinal] += 1
                            if completed[ordinal] == 4:
                                final = batch.publish_trial(out, 2, case)
                                done[scale] += 1
                                print(f"{scale} {done[scale]}/30 T{ordinal:03d} "
                                      f"D={final['D_km']:.4f} W={final['W_min']:.3f}", flush=True)
                        except Exception as exc:
                            failures.append(dict(trial=ordinal, branch=b, error=repr(exc)))
                        status("RUNNING", scale, wave=names, errors=failures)
                if failures:
                    status("INCOMPLETE", scale, errors=failures)
                    raise RuntimeError(failures)
            batch.require(done[scale] == 30, f"Complete {scale} before continuing")
            status("SCALE_VERIFIED", scale)
        status("VALIDATING")
        publish(out, cfg)
        status("VERIFIED")
    print("v7: 90 outer trials and 360 branches verified", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    run(parser.parse_args().output.resolve())
