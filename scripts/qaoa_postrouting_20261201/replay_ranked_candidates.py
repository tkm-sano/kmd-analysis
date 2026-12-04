#!/usr/bin/env python3
"""Re-rank archived candidates and test a fixed reception-budget reallocation."""
import argparse
from collections import defaultdict
from fractions import Fraction
from heapq import heapify, heapreplace
import json
import os
from pathlib import Path
from statistics import mean
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import formal_ranked_p2 as formal
from kmd_toc.grouped_loading_v2 import methods, model
from kmd_toc.iterative_v3.io import decode_routes
from search import RouteEncoding

batch, aggregate = formal.batch, formal.aggregate
dump, read, sha = formal.dump, formal.read, formal.sha
QAOA = batch.GROUP / "qaoa_rank_route_windows_p2_n12_formal_20261201_v1"
OR = batch.single.OR_RESULTS
TRIALS = tuple(range(5))


def checked_sources():
    cfg = formal.checked_references()
    proof = read(QAOA / "VERIFICATION.json")
    batch.require(proof["status"] == "PASS", "Completed ranked run")
    for name, digest in proof["hashes"].items():
        batch.require(sha(QAOA / name) == digest, f"QAOA result checksum: {name}")
    or_trace = "formal/PHYSICAL_TRACE.csv"
    pins = {parts[1].removeprefix("./"): parts[0] for line in (OR / "SHA256SUMS").read_text().splitlines()
            if (parts := line.split(maxsplit=1))}
    batch.require(sha(OR / or_trace) == pins[or_trace], "OR-Tools candidate trace checksum")
    return cfg, OR / or_trace


def metric(record):
    return Fraction(record["D_exact"]), Fraction(record["W_exact"])


def feasible(records):
    return [r for r in records if r["status"] == "FEASIBLE"]


def recorded_qaoa(scale, ordinal, branch):
    return QAOA / "p2" / "trials" / f"{scale}_T{ordinal:03d}" / f"branch_{branch}"


def write_proof(path, files):
    dump(path / "VERIFICATION.json", dict(status="PASS", sha256={f: sha(path / f) for f in files}))


def capped_selection(out, trace):
    groups = defaultdict(list)
    for row in aggregate.observations(trace):
        groups[row["scale"], int(row["outer"])].append(row)
    all_selected = aggregate.observations(QAOA / "OBSERVATIONS.csv")
    references = {scale: [r for r in all_selected if r["scale"] == scale and r["method"] == "C_stochastic"]
                  for scale in aggregate.SCALES}
    result = []
    for scale, or_results in references.items():
        batch.require(len(or_results) == 30, "OR-Tools distance reference")
        cap = min(Fraction(r["D_km_exact"]) for r in or_results)
        wait_ref = min(Fraction(r["W_min_exact"]) for r in or_results)
        ordinals = {(r["method"], int(r["outer"])): r for r in all_selected if r["scale"] == scale}
        base = batch.PROBLEMS[scale][1]
        start = dict(status="FEASIBLE", kind="common_initial", D_exact=base["D_exact"], W_exact=base["W_exact"],
                     physical_hash=base["physical_hash"], calls=base["calls_s"], branch="")
        for i in range(30):
            archives = {formal.METHOD: [c | {"branch": branch} for branch in range(4)
                        for c in read(recorded_qaoa(scale, i, branch) / "RESULT.json")["completion"]["candidates"]],
                        "C_stochastic": groups[scale, i]}
            for method, archive in archives.items():
                original = ordinals[method, i]
                old_d, old_w = (Fraction(original[f]) for f in ("D_km_exact", "W_min_exact"))
                candidates = [start, *feasible(archive)]
                batch.require(any(metric(c) == (old_d, old_w) and c["physical_hash"] == original["physical_hash"]
                                  for c in candidates), f"Published result is present in {scale} {method} {i}")
                eligible = [c for c in candidates if metric(c)[0] <= cap]
                best = min(eligible, key=lambda c: (*reversed(metric(c)), c["physical_hash"])) if eligible else None
                d, w = metric(best) if best else (None, None)
                result.append(dict(scale=scale, method=method, outer=i, distance_cap_km=float(cap),
                                   distance_cap_exact=str(cap), eligible=bool(best),
                                   eligible_distinct=len({c["physical_hash"] for c in eligible}),
                                   old_D_km=float(old_d), old_W_min=float(old_w),
                                   new_D_km=float(d) if best else None, new_W_min=float(w) if best else None,
                                   new_D_exact=str(d) if best else None, new_W_exact=str(w) if best else None,
                                   original_strict=old_d < cap and old_w < wait_ref,
                                   new_strict=bool(best and d < cap and w < wait_ref),
                                   registers_strict=any(metric(c)[0] < cap and metric(c)[1] < wait_ref
                                                        for c in eligible),
                                   selected_plan_hash=best["physical_hash"] if best else None,
                                   branch=best["branch"] if best else None,
                                   candidate_kind=best["kind"] if best else None,
                                   calls=json.dumps(best["calls"]) if best else None))
    stats = []
    for scale in aggregate.SCALES:
        for method in ("C_stochastic", formal.METHOD):
            selected = [r for r in result if r["scale"] == scale and r["method"] == method]
            ok = [r for r in selected if r["eligible"]]
            values = [Fraction(r["new_W_exact"]) for r in ok]
            stats.append(dict(scale=scale, method=method, trials=len(selected), under_cap=len(ok),
                              strict_original=sum(r["original_strict"] for r in selected),
                              strict_new=sum(r["new_strict"] for r in selected),
                              strict_available=sum(r["registers_strict"] for r in selected),
                              mean_W_under_cap=float(mean(values)) if values else None,
                              minimum_W_under_cap=float(min(values)) if values else None))
    aggregate.save_csv(out / "TRIALS.csv", result)
    aggregate.save_csv(out / "SUMMARY.csv", stats)


def projected_wait(plan, before, after, groups, berth_count, loading_s):
    arrivals = []
    for trip in plan["trips"]:
        if trip["trip_no"] == 1:
            group = groups[trip["vehicle_id"]]
            arrivals.append(trip["return_s"] + after[group] - before[group])
    busy = [0] * berth_count
    heapify(busy)
    total = 0
    for arrival in sorted(arrivals):
        start = max(arrival, busy[0])
        total += start - arrival
        heapreplace(busy, start + loading_s)
    return total


def reception_options(problem, plan, duty):
    before = tuple(plan["calls_s"])
    groups = methods.group_map(problem.vehicles)
    variants = set()
    for i in range(1, len(before)):
        lower = before[i - 1] + 1
        upper = before[i + 1] - 1 if i + 1 < len(before) else 32400
        for step in (-600, -300, 300, 600):
            at = max(lower, min(upper, before[i] + step))
            if at != before[i]:
                variants.add(before[:i] + (at,) + before[i + 1:])
    return sorted(variants, key=lambda c: (projected_wait(plan, before, c, groups, len(problem.berths),
                                                        duty["loading_s"]), c))


def reception_branch(problem, base, duty, source, branch):
    receipt = read(source / "RESULT.json")
    saved = read(source / "ROUTE_BANK.json")
    entries = receipt["completion"]["candidates"]
    controls = [c for c in entries if c["kind"] == "routing_with_initial_calls"]
    batch.require(len(controls) == 25 and len(entries) == 64, "Archived trial budget")
    encoder = RouteEncoding(problem)
    slots = encoder.slots
    raw = saved["route_bank"]
    initial = saved["trace"]["initial_route_hash"]
    initial_routes = decode_routes(base["routes"])
    start_calls = tuple(base["calls_s"])
    best = base
    attempts, eligible = [], defaultdict(list)
    seen = {(initial, start_calls)}

    def evaluate(kind, key, route, calls):
        nonlocal best
        signature = (key, tuple(calls))
        if signature in seen:
            return False
        seen.add(signature)
        log = dict(kind=kind, route_hash=key, calls=list(calls))
        attempts.append(log)
        try:
            plan = model.evaluate(problem, route, calls, duty)
        except model.ScheduleError as error:
            log.update(status="INFEASIBLE", reason=str(error))
        else:
            rank = model.candidate_key(plan, base, branch_id=branch)
            log.update(status="FEASIBLE", physical_hash=plan["physical_hash"],
                       D_exact=plan["D_exact"], W_exact=plan["W_exact"])
            if kind.startswith("routing"):
                eligible[key].append(plan)
            if rank < model.candidate_key(best, base, initial=best is base, branch_id=branch):
                best = plan
        return True

    for i in range(20):
        if len(attempts) == 4:
            break
        evaluate("initial_reception", initial, initial_routes, methods.call_move(problem, initial_routes, best["calls_s"], i))
    batch.require(len(attempts) == 4, "Transfer ten archived initial evaluations")
    timing = tuple(best["calls_s"])
    routes = {}
    keys = [c["route_hash"] for c in controls]
    for key in keys:
        route = {slot: tuple(problem.od.ids[i] for i in nodes) for slot, nodes in zip(slots, raw[key]) if nodes}
        routes[key] = route
        evaluate("routing_with_initial_calls", key, route, start_calls)
        calls = methods.work_calls(problem, route, duty["loading_s"])
        evaluate("routing_with_reception", key, route, timing if calls == start_calls else calls)

    shortest = sorted(keys, key=lambda k: (encoder.score(tuple(tuple(x) for x in raw[k])), k))[:2]
    new = {}
    for key in shortest:
        new[key] = 0
        if not eligible[key]:
            continue
        plan = min(eligible[key], key=lambda p: (Fraction(p["W_exact"]), tuple(p["calls_s"])))
        for calls in reception_options(problem, plan, duty):
            if evaluate("additional_reception", key, routes[key], calls):
                new[key] += 1
            if new[key] == 5:
                break
    batch.require(len(attempts) <= len(entries) <= 70, "Physical-evaluation budget must not increase")
    batch.single.classical_reference.independent(problem, best, duty)
    return best, dict(previous_attempts=len(entries), attempts=len(attempts), calls_added=new, candidates=attempts)


def wait_by_trip(plan, number):
    return Fraction(sum(t["waiting_s"] for t in plan["trips"] if t["trip_no"] == number), 60)


def reception_pilot(out):
    problem, base = batch.PROBLEMS["S3"]
    duty = batch.DUTY
    rows = []
    official = [r for r in aggregate.observations(QAOA / "OBSERVATIONS.csv")
                if r["scale"] == "S3" and r["method"] == "C_stochastic"]
    limit_d, limit_w = (min(Fraction(r[k]) for r in official) for k in ("D_km_exact", "W_min_exact"))
    for i in TRIALS:
        trial = out / f"S3_T{i:03d}"
        trial.mkdir()
        plans, branch_logs = [], []
        for b in range(4):
            source = recorded_qaoa("S3", i, b)
            plan, log = reception_branch(problem, base, duty, source, b)
            plans.append(plan)
            branch_logs.append(log)
            dump(trial / f"branch_{b}.json", log)
        b = min(range(4), key=lambda j: model.candidate_key(plans[j], base, branch_id=j))
        old_path = recorded_qaoa("S3", i, 0).parent
        old = read(old_path / "plan.json")
        batch.require(sha(old_path / "plan.json") == read(old_path / "TRIAL.json")["plan_sha256"],
                      "Archived incumbent")
        plan = plans[b]
        batch.single.classical_reference.independent(problem, plan, duty)
        dump(trial / "plan.json", plan)
        before_d, before_w = metric(old)
        d, w = metric(plan)
        rows.append(dict(trial=i, branch=b, D_km_old=float(before_d), D_km_new=float(d), delta_D_km=float(d-before_d),
                         W_min_old=float(before_w), W_min_new=float(w), delta_W_min=float(w-before_w),
                         W2_min_old=float(wait_by_trip(old, 2)), W2_min_new=float(wait_by_trip(plan, 2)),
                         delta_W2_min=float(wait_by_trip(plan, 2) - wait_by_trip(old, 2)),
                         old_strict=before_d < limit_d and before_w < limit_w, new_strict=d < limit_d and w < limit_w,
                         old_evaluations=sum(log["previous_attempts"] for log in branch_logs),
                         new_evaluations=sum(log["attempts"] for log in branch_logs),
                         routed_reception_evaluations=sum(sum(log["calls_added"].values()) for log in branch_logs)))
        print("S3", i, float(d), float(w), flush=True)
    aggregate.save_csv(out / "TRIALS.csv", rows)
    dump(out / "SUMMARY.json", dict(n=len(rows), mean_delta_D_km=mean(r["delta_D_km"] for r in rows),
                                   mean_delta_W_min=mean(r["delta_W_min"] for r in rows),
                                   mean_delta_W2_min=mean(r["delta_W2_min"] for r in rows),
                                   old_strict=sum(r["old_strict"] for r in rows),
                                   new_strict=sum(r["new_strict"] for r in rows),
                                   old_evaluations=sum(r["old_evaluations"] for r in rows),
                                   new_evaluations=sum(r["new_evaluations"] for r in rows)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    root = args.output.resolve()
    cfg, trace = checked_sources()
    os.sched_setaffinity(0, {cfg["policy"]["controller_cpu"]})
    runs = (("01_cap", lambda out: capped_selection(out, trace), "SUMMARY.csv"),
            ("02_reception", reception_pilot, "SUMMARY.json"))
    for label, run, overview in runs:
        out = root / label
        out.mkdir(parents=True)
        dump(out / "REGISTRATION.json", dict(scope=label, source_QAOA=str(QAOA), source_OR=str(trace),
                                            sha256={str(p): sha(p) for p in (Path(__file__), trace, QAOA/"VERIFICATION.json")},
                                            distance_cap="minimum selected additional OR-Tools distance per scale",
                                            pilot_cases=TRIALS if label == "02_reception" else list(range(30)),
                                            reception_budget=dict(old_initial_distinct=14, new_initial_distinct=4,
                                                                  routes=25, shortest_routes=2, extra_per_route=5)))
        run(out)
        write_proof(out, ("REGISTRATION.json", "TRIALS.csv", overview))


if __name__ == "__main__":
    main()
