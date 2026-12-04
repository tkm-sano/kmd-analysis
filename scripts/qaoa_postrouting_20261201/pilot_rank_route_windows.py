#!/usr/bin/env python3
"""Paired S3 pilot of OD-based QAOA target selection on reassignment rounds."""
import argparse
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from fractions import Fraction
import multiprocessing as mp
from pathlib import Path
from statistics import mean
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import aggregate_batch as summary
import batch
import search
from kmd_toc.iterative_d3.rng_v2 import event
from kmd_toc.iterative_v3.io import decode_routes, dump, read, sha


DEPTH = 8
ORDINALS = tuple(range(5))
ORIGINAL = batch.GROUP / "qaoa_postrouting_formal_20261201_v1"


def keep_best_adjacent_swap(route, start, size, depot, distance):
    path = (depot, *route, depot)
    best_gain = 0
    for i in range(start + 1, start + size):
        before, left, right, after = path[i - 1:i + 3]
        old_cost = distance(before, left) + distance(left, right) + distance(right, after)
        new_cost = distance(before, right) + distance(right, left) + distance(left, after)
        best_gain = max(best_gain, old_cost - new_cost)
    return best_gain


def rank_targets(original, audit, build, problem, state, moves, settings, seed, branch, iteration):
    if iteration % 2 == 0:
        return original(build, problem, state, moves, settings, seed, branch, iteration)
    encoder = search.RouteEncoding(problem)
    od = problem.od.distance_m

    def distance(a, b):
        return int(round(float(od[encoder.indices[a], encoder.indices[b]]) * 10))

    size = settings["local_order_size"]
    local_seed = event(settings["rng_v2"], "D_shared", "local-window", iteration)
    depot = problem.depot.depot_id
    options = []
    for offset in range(len(moves)):
        move = moves[(iteration + branch + offset) % len(moves)]
        assigned = decode_routes(move["routes"])
        total = encoder.score(encoder.encode(assigned))
        incoming = defaultdict(set)
        for change in move["membership_diff"]:
            incoming[tuple(change["after"])].add(change["customer"])
        for slot in map(tuple, move["affected_slots"]):
            route = assigned.get(slot, ())
            windows = len(route) - size + 1
            if windows <= 0:
                continue
            received = incoming[slot]
            for start in range(windows):
                if received.isdisjoint(route[start:start + size]):
                    continue
                gain = keep_best_adjacent_swap(route, start, size, depot, distance)
                key = (total - gain, offset, slot, (start - local_seed) % windows)
                options.append((key, start, windows, gain, total, move, assigned))
    if not options:
        audit.append(dict(iteration=iteration, eligible_windows=0, fallback=True))
        return original(build, problem, state, moves, settings, seed, branch, iteration)

    key, start, windows, gain, total, move, assigned = min(options, key=lambda option: option[0])
    slot = key[2]
    index_seed = local_seed - local_seed % windows + start
    local = replace(build(problem, assigned, size, index_seed, (slot,)), seed=local_seed)
    batch.require((local.vehicle, local.trip) == slot and len(local.prefix) == start,
                  "Selected QAOA window identity")
    audit.append(dict(iteration=iteration, eligible_windows=len(options), fallback=False,
                      move=move["move_id"], slot=slot, start=start, case_hash=local.fingerprint,
                      base_distance_tenths_m=total, proxy_gain_tenths_m=gain,
                      proxy_distance_tenths_m=key[0]))
    # The swap is used only as a score. QAOA receives the original order.
    return "reallocation_ranked_by_OD", [(move, assigned, local)]


def worker(out, case, branch, cpu):
    records = []
    original = search.local_target

    def target(*args):
        return rank_targets(original, records, *args)

    with patch.object(search, "local_target", target):
        batch.work_branch(out, DEPTH, case, branch, cpu)
    home = batch.path_for(out, DEPTH, case) / f"branch_{branch}"
    receipt = read(home / "RESULT.json")
    trace = receipt["route_generation"]
    batch.require(trace["local_calls"] == 10 and trace["shots"] == 420_000 and
                  len(records) == 5, "Fixed local-search and shot budget")
    for row in records:
        if not row["fallback"]:
            used = read(home / f"iteration_{row['iteration']:04d}" / "local_000" / "CASE.json")
            batch.require(used["case_hash"] == row["case_hash"], "Ranked window was used")
    dump(home / "TARGET_RANKING.json", records)


def comparison(out, cases):
    previous = {int(r["outer"]): r for r in summary.observations(ORIGINAL / "p8" / "OBSERVATIONS.csv")
                if r["scale"] == "S3"}
    classical = [r for r in summary.observations(ORIGINAL / "OBSERVATIONS.csv")
                 if r["scale"] == "S3" and r["method"] == "C_stochastic"]
    batch.require(len(classical) == 30, "Archived OR-Tools reference")
    thresholds = [min(Fraction(r[f]) for r in classical) for f in ("D_km_exact", "W_min_exact")]
    rows = []
    for case in cases:
        trial = case["ordinal"]
        old = previous[trial]
        new = batch.publish_trial(out, DEPTH, case)
        batch.require(new["shots"] == int(old["shots"]) == 1_680_000, "Paired shot count")
        old_pair = [Fraction(old[f]) for f in ("D_km_exact", "W_min_exact")]
        new_pair = [Fraction(new[f]) for f in ("D_exact", "W_exact")]
        rows.append(dict(trial=trial, old_D_km=float(old_pair[0]), new_D_km=float(new_pair[0]),
                         delta_D_km=float(new_pair[0] - old_pair[0]),
                         old_W_min=float(old_pair[1]), new_W_min=float(new_pair[1]),
                         delta_W_min=float(new_pair[1] - old_pair[1]),
                         old_I_dual_pct=old["I_dual_B_pct"], new_I_dual_pct=new["I_dual_B_pct"],
                         old_beats_all_OR=all(x < y for x, y in zip(old_pair, thresholds)),
                         new_beats_all_OR=all(x < y for x, y in zip(new_pair, thresholds)),
                         old_CPU_s=float(old["cpu_s"]), new_CPU_s=new["cpu_s"], shots=new["shots"]))
    additionally = dict(trials=len(rows), branches=4 * len(rows),
                        mean_delta_D_km=mean(r["delta_D_km"] for r in rows),
                        mean_delta_W_min=mean(r["delta_W_min"] for r in rows),
                        old_beats_all_OR=sum(r["old_beats_all_OR"] for r in rows),
                        new_beats_all_OR=sum(r["new_beats_all_OR"] for r in rows))
    summary.save_csv(out / "COMPARISON.csv", rows)
    dump(out / "VERIFICATION.json", dict(status="PASS", **additionally,
                                        comparison_sha256=sha(out / "COMPARISON.csv")))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    out = args.output.resolve()
    batch.require(out.is_relative_to(batch.GROUP) and not out.exists(),
                  "Use a new pilot directory in output/iterative_d3")
    pinned = batch.load_frozen(ORIGINAL)
    validation = read(ORIGINAL / "VERIFICATION.json")
    for filename, digest in validation["depths"]["8"]["hashes"].items():
        batch.require(sha(ORIGINAL / "p8" / filename) == digest, f"Formal reference changed: {filename}")
    published = dict(line.split(maxsplit=1)[::-1] for line in
                     (ORIGINAL / "SHA256SUMS").read_text().splitlines())
    batch.require(sha(ORIGINAL / "OBSERVATIONS.csv") == published["OBSERVATIONS.csv"],
                  "OR-Tools reference checksum")
    cases = sorted((c for depth in pinned["depths"] if depth["depth"] == DEPTH for c in depth["cases"]
                    if c["scale"] == "S3" and c["ordinal"] in ORDINALS), key=lambda c: c["ordinal"])
    batch.require(tuple(c["ordinal"] for c in cases) == ORDINALS, "Predeclared pilot seeds")
    policy = pinned["policy"] | {"worker_cpus": pinned["policy"]["worker_cpus"][:4 * len(cases)]}
    policy["reserve_MiB"] = 4 * len(cases) * 2048 + 4096
    batch.resources.budget(policy)
    out.mkdir()
    registration = out / "REGISTRATION.json"
    pins = [Path(__file__), ORIGINAL / "REGISTRATION.json", ORIGINAL / "OBSERVATIONS.csv",
            ORIGINAL / "p8" / "OBSERVATIONS.csv"]
    dump(registration, dict(scope="exploratory paired pilot", utc=batch.stamp(), scale="S3", depth=8,
                            local_order_size=6, policy=policy, cases=cases,
                            treatment="rank existing reassignment proposals and their incoming-stop windows by "
                            "full directed OD distance minus best single adjacent swap gain",
                            unchanged="current-plan rounds, raw proposals, QAOA/shots, distance transition, "
                            "physical completion and final selection",
                            sha256={str(p): sha(p) for p in pins}))
    for case in cases:
        batch.path_for(out, DEPTH, case).mkdir(parents=True)
    with batch.resources.acquire(out, sha(registration), policy, "rank-route-window-pilot-v1", "run",
                                 python_flags=("-I", "-B")):
        with ProcessPoolExecutor(max_workers=4 * len(cases), mp_context=mp.get_context("fork")) as pool:
            futures = [pool.submit(worker, out, case, b, policy["worker_cpus"][4 * i + b])
                       for i, case in enumerate(cases) for b in range(4)]
            for job in futures:
                job.result()
        comparison(out, cases)
    print(read(out / "VERIFICATION.json"), flush=True)


if __name__ == "__main__":
    main()
