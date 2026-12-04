#!/usr/bin/env python3
"""Fresh p=2/n=12 formal run with the validated reception-budget reallocation."""
import argparse
from collections import defaultdict
from fractions import Fraction
from pathlib import Path
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import replay_ranked_candidates as replay

formal, batch, aggregate = replay.formal, replay.batch, replay.aggregate
read, dump, sha = replay.read, replay.dump, replay.sha
model, methods = replay.model, replay.methods
search = formal.ranked.search
VERSION = "qaoa-ranked-reception-p2-n12-formal-20261201-v1"
METHOD = "D_quantum_ranked_reception_p2"
S3_REPLAY = batch.GROUP / "qaoa_ranked_reception_s3_remaining_20261201_v1"
S3_PILOT = batch.GROUP / "qaoa_ranked_followups_20261201_v1" / "02_reception"
INITIAL_COUNTS = {"S1": 2, "S2": 11, "S3": 14}
SHIFT = {s: max(0, min(10, n - 4)) for s, n in INITIAL_COUNTS.items()}
ORIGINAL_CHECK = formal.checked_references
ORIGINAL_REGISTRATION = formal.registration
CHECK_BRANCH = formal.checked_branch


def checked_sources():
    prior = ORIGINAL_CHECK()
    for source in (replay.QAOA, S3_PILOT, S3_REPLAY):
        proof = read(source / "VERIFICATION.json")
        batch.require(proof["status"] == "PASS", f"Reference validation status: {source}")
        for name, digest in (proof.get("hashes") or proof["sha256"]).items():
            batch.require(sha(source / name) == digest, f"Reference content: {source / name}")
    counts = defaultdict(set)
    for row in aggregate.observations(replay.QAOA / "BRANCHES.csv"):
        counts[row["scale"]].add(int(row["completion_attempts"]))
    batch.require(dict(counts) == {s: {n + 50} for s, n in INITIAL_COUNTS.items()},
                  "Registered scale-specific budget matches archived branch records")
    return prior


def registration(prior):
    original = ORIGINAL_REGISTRATION(prior)
    sources = [Path(__file__).resolve(), Path(replay.__file__), replay.QAOA / "VERIFICATION.json",
               S3_PILOT / "VERIFICATION.json", S3_REPLAY / "VERIFICATION.json"]
    return original | dict(version=VERSION, completion="S3-validated reception reallocation by problem scale",
                           initial_reception_candidates_by_scale=INITIAL_COUNTS,
                           reception_evaluation_shift_by_scale=SHIFT,
                           per_branch_control_actual_evaluations={s: n + 50 for s, n in INITIAL_COUNTS.items()},
                           priority="shortest two route assignments by directed OD distance; "
                                    "odd extra call evaluation goes to the shortest",
                           fresh_quantum_search=True,
                           sha256=original["sha256"] | {str(p): sha(p) for p in sources})


def route_keys(bank, last, initial, count):
    filtered = [key for key in bank if key != initial]
    endpoint = batch.single.classical_reference.digest(last)
    if endpoint != initial and endpoint not in filtered:
        raise ValueError("Returned route missing from the candidate bank")
    if len(filtered) <= count:
        return filtered
    remaining = [key for key in filtered if key != endpoint]
    cap = count - int(endpoint in filtered)
    selection = [remaining[i * (len(remaining) - 1) // max(1, cap - 1)] for i in range(cap)]
    if endpoint in filtered:
        selection.append(endpoint)
    return selection


def completion(scale, problem, base, duty, configuration, branch, bank, last, trace):
    control_initial = INITIAL_COUNTS[scale]
    shift = SHIFT[scale]
    take_initial = control_initial - shift
    count = (configuration["max_physical_evaluations_per_branch"] -
             configuration["reception_moves_per_branch"]) // 2
    initial = trace["initial_route_hash"]
    encoder = search.RouteEncoding(problem)
    initial_routes = replay.decode_routes(base["routes"])
    start_calls = tuple(base["calls_s"])
    attempts, eligible = [], defaultdict(list)
    best = base
    seen = {(initial, start_calls)}

    def evaluate(kind, key, route, calls):
        nonlocal best
        signature = key, tuple(calls)
        if signature in seen:
            return False
        seen.add(signature)
        log = dict(kind=kind, route_hash=key, calls=list(calls))
        attempts.append(log)
        try:
            plan = model.evaluate(problem, route, calls, duty)
        except model.ScheduleError as exc:
            log.update(status="INFEASIBLE", reason=str(exc))
        else:
            rank = model.candidate_key(plan, base, branch_id=branch)
            adopted = rank < model.candidate_key(best, base, initial=best is base, branch_id=branch)
            log.update(status="FEASIBLE", adopted=adopted, physical_hash=plan["physical_hash"],
                       D_exact=plan["D_exact"], W_exact=plan["W_exact"])
            if kind.startswith("routing"):
                eligible[key].append(plan)
            if adopted:
                best = plan
        return True

    for i in range(configuration["reception_moves_per_branch"]):
        if shift and len(attempts) >= take_initial:
            break
        evaluate("initial_reception", initial, initial_routes,
                 methods.call_move(problem, initial_routes, best["calls_s"], i))
    batch.require(len(attempts) == take_initial, "Frozen initial reception allocation")

    timing = tuple(best["calls_s"])
    keys = route_keys(bank, last, initial, count)
    routes = {}
    for key in keys:
        route = {slot: tuple(problem.od.ids[i] for i in nodes)
                 for slot, nodes in zip(encoder.slots, bank[key]) if nodes}
        routes[key] = route
        evaluate("routing_with_initial_calls", key, route, start_calls)
        calls = methods.work_calls(problem, route, duty["loading_s"])
        evaluate("routing_with_reception", key, route, timing if calls == start_calls else calls)

    targeted = {}
    if shift:
        shortest = sorted(keys, key=lambda key: (encoder.score(bank[key]), key))[:2]
        for rank, key in enumerate(shortest):
            quota = (shift + int(rank == 0)) // 2
            targeted[key] = 0
            if not eligible[key]:
                continue
            plan = min(eligible[key], key=lambda p: (Fraction(p["W_exact"]), tuple(p["calls_s"])))
            for calls in replay.reception_options(problem, plan, duty):
                if evaluate("additional_reception", key, routes[key], calls):
                    targeted[key] += 1
                if targeted[key] == quota:
                    break
    budget = control_initial + 2 * len(keys)
    batch.require(len(attempts) <= budget <= 70, "Unchanged physical evaluation ceiling")
    batch.single.classical_reference.independent(problem, best, duty)
    return best, dict(initial_physical_hash=base["physical_hash"], candidates=attempts,
                      completion_attempts=len(attempts), feasible=sum(r["status"] == "FEASIBLE" for r in attempts),
                      reallocated_planned=shift, reallocated_used=sum(targeted.values()), targeted=targeted,
                      planned_budget=budget, initial_reception_used=take_initial)


def checked_branch(out, case, branch, cpu):
    def complete(*args, **kwargs):
        return completion(case["scale"], *args, **kwargs)

    with patch.object(search, "complete_routes", complete):
        CHECK_BRANCH(out, case, branch, cpu)


def read_plan(root, i, scale):
    path = root / "p2" / "trials" / f"{scale}_T{i:03d}" / "plan.json"
    return read(path)


def audit_plans(out, rows, branches):
    schedule = []
    for row in rows:
        s = row["scale"]
        i = row["outer"]
        ident = f"{s}_T{i:03d}"
        old = read_plan(replay.QAOA, i, s)
        new = read_plan(out, i, s)
        if s == "S1":
            batch.require(new == old, f"Unchanged S1 condition reproduces the plan: {ident}")
        if s == "S3":
            source = S3_PILOT if i < 5 else S3_REPLAY / f"T{i:03d}"
            target = read(source / ident / "plan.json")
            batch.require(new == target, f"Fresh run exactly reproduces the verified S3 replay: {ident}")
        dw = [replay.wait_by_trip(new, k) - replay.wait_by_trip(old, k) for k in (1, 2)]
        schedule.append(dict(scale=s, outer=i, old_W1_min=float(replay.wait_by_trip(old, 1)),
                             old_W2_min=float(replay.wait_by_trip(old, 2)),
                             new_W1_min=float(replay.wait_by_trip(new, 1)),
                             new_W2_min=float(replay.wait_by_trip(new, 2)),
                             delta_W1_min=float(dw[0]), delta_W2_min=float(dw[1])))
    for row in branches:
        home = out / "p2" / "trials" / row["trial"] / f"branch_{row['branch']}"
        new = read(home / "RESULT.json")["completion"]
        row.update(initial_reception_used=new["initial_reception_used"], planned_receipt_shift=new["reallocated_planned"],
                   actual_receipt_shift=new["reallocated_used"], completion_budget=new["planned_budget"])
    return schedule


def report(out, cfg):
    rows, branches, groups = aggregate.depth_rows(out, cfg)
    for row in (*rows, *branches):
        row["method"] = METHOD
    wait_rows = audit_plans(out, rows, branches)
    earlier = [r for r in aggregate.observations(replay.QAOA / "OBSERVATIONS.csv") if r["method"] == formal.METHOD]
    stats, contrasts, paired = [], [], []
    for scale in aggregate.SCALES:
        new = [r for r in rows if r["scale"] == scale]
        old = [r for r in earlier if r["scale"] == scale]
        classic = groups[scale, "C_stochastic"]
        for label, values in ((METHOD, new), (formal.METHOD, old), ("C_stochastic", classic)):
            stats.extend(aggregate.all_stats(scale, label, values))
        for label, values in ((formal.METHOD, old), ("C_stochastic", classic)):
            contrasts.append(aggregate.pair_comparison(scale, METHOD, label, new, values))
        paired.append(formal.paired_diff(scale, new, old))
    files = {"OBSERVATIONS.csv": [*rows, *earlier, *(r for s in aggregate.SCALES for r in groups[s, "C_stochastic"])],
             "BRANCHES.csv": branches, "SUMMARY.csv": stats, "COMPARISONS.csv": contrasts,
             "PAIRED_P2.csv": paired, "WAIT_BY_TRIP.csv": wait_rows}
    for name, records in files.items():
        aggregate.save_csv(out / name, records)
    dump(out / "SUMMARY.json", dict(descriptive=stats, comparisons=contrasts, paired_p2=paired))
    names = ("REGISTRATION.json", *files, "SUMMARY.json")
    dump(out / "VERIFICATION.json", dict(status="PASS", trials=len(rows), branches=len(branches),
                                        fresh_local_calls=sum(r["local_calls"] for r in rows),
                                        shots=sum(r["shots"] for r in rows), identical_S1=30, reproduced_S3=30,
                                        hashes={f: sha(out / f) for f in names}))
    pending = out / ".SHA256SUMS.pending"
    pending.write_text("".join(f"{sha(out / f)}  {f}\n" for f in (*names, "VERIFICATION.json")))
    pending.replace(out / "SHA256SUMS")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--output", required=True, type=Path)
    with patch.multiple(formal, VERSION=VERSION, checked_references=checked_sources, registration=registration,
                        checked_branch=checked_branch, report=report):
        formal.run(cli.parse_args().output.resolve())
