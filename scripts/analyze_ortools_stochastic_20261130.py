#!/usr/bin/env python3
"""Independently validate the added GLS condition and write descriptive results."""
import argparse
from collections import Counter
import csv
from fractions import Fraction as F
from itertools import combinations
import multiprocessing as mp
import os
from pathlib import Path
from statistics import mean, stdev
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_ortools_stochastic_20261130 as run

METHODS = ("B", "C_Idual", "C_stochastic", "D_quantum")
METRICS = ("D_km", "W_min", "D_reduction_km", "W_reduction_min",
           "D_reduction_pct", "W_reduction_pct", "I_dual_B_pct")
LABELS = dict(B="Clarke–Wright", C_Idual="OR-Tools v7", C_stochastic="Stochastic GLS", D_quantum="QAOA hybrid")


def csv_rows(path):
    with path.open(newline="") as f:
        return list(csv.DictReader(f))


def write_csv(path, rows):
    columns = list(dict.fromkeys(key for row in rows for key in row))
    with path.open("x", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)


def exact_fields(values):
    return {k: float(v) if v is not None else None for k, v in values.items()} | {
        f"{k}_exact": str(v) if v is not None else None for k, v in values.items()}


def metrics(d, w, base):
    a, b = base
    rd, rw = a - d, b - w
    dp = 100 * rd / a if a else None
    wp = 100 * rw / b if b else None
    return dict(zip(METRICS, (d, w, rd, rw, dp, wp, min(dp, wp) if dp is not None and wp is not None else None)))


def trace_summary(native):
    return dict(delta_prefix_hash=run.digest(native["delta_prefix"]),
        native_history_hash=run.digest(native["accepted"]),
        native_returned_hash=native["returned_route_hash"],
        native_stop=native["stop_reason"], native_checks=native["checks"],
        native_check_limit=native["check_limit"], local_optima=native["local_optima"],
        native_proposed=native["native_proposed_deltas"], native_accepted=native["native_accepted_neighbors"],
        native_accepted_callbacks=len(native["accepted"]),
        distinct_callback_assignments=len({a["route_hash"] for a in native["accepted"]}))


def probe(output, v7, m, cfg):
    output.mkdir()
    rows = run.by_trial(run.seed_rows(cfg), "pilot")
    jobs = []
    available = sorted(os.sched_getaffinity(0))[-6:]
    for scale in cfg["scales"]:
        a, b, *_ = rows[scale, 0]
        for name, seed in (("repeat", a), ("operator_only", a | {"operator_seed": b["operator_seed"]})):
            folder = output / f"{scale}_{name}"
            process = mp.Process(target=run.branch_job, args=(v7, folder, m, cfg, seed, available[len(jobs)]))
            process.start()
            jobs.append(process)
    for process in jobs:
        process.join()
    if any(p.exitcode != 0 for p in jobs):
        raise ValueError("Seed intervention worker failed")


def verify_probe(root, source, cfg):
    findings = {}
    for scale in cfg["scales"]:
        actual = run.read(source / f"{scale}_T000/branch_0/RESULT.json")
        repeat = run.read(root / f"{scale}_repeat/RESULT.json")
        changed = run.read(root / f"{scale}_operator_only/RESULT.json")
        for key in ("initial_physical_hash", "physical_hash", "D_exact", "W_exact", "candidates"):
            if repeat[key] != actual[key]:
                raise ValueError(f"Same seed replay mismatch: {scale} {key}")
        if trace_summary(repeat["native"]) != trace_summary(actual["native"]):
            raise ValueError(f"Same seed native trace mismatch: {scale}")
        before, after = trace_summary(actual["native"]), trace_summary(changed["native"])
        if not (actual["seeds"]["routing_seed"] == changed["seeds"]["routing_seed"]
                and actual["seeds"]["operator_seed"] != changed["seeds"]["operator_seed"]
                and actual["initial_physical_hash"] == changed["initial_physical_hash"]
                and before["delta_prefix_hash"] != after["delta_prefix_hash"]):
            raise ValueError(f"No seed-dependent native delta verified: {scale}")
        findings[scale] = dict(same_seed_exact_replay=True,
            routing_seed=actual["seeds"]["routing_seed"],
            original_operator_seed=actual["seeds"]["operator_seed"], alternative_operator_seed=changed["seeds"]["operator_seed"],
            original=before, alternative=after, same_final_plan=actual["physical_hash"] == changed["physical_hash"],
            same_final_metrics=(actual["D_exact"], actual["W_exact"]) == (changed["D_exact"], changed["W_exact"]))
    return findings


def validate(source, v7, m, cfg, stage):
    from kmd_toc.duty_break_v1.policy import load_policy
    from kmd_toc.grouped_loading_v2 import model
    from kmd_toc.iterative_v3.io import load_problem

    registration = run.read(source / "REGISTRATION.json")
    expected = {name: run.file_hash(path) for name, path in {
        "protocol": run.CONFIG / "protocol.json", "seeds": run.CONFIG / "seeds.csv",
        "implementation": Path(run.__file__)}.items()}
    if registration["stage"] != stage or registration["registration"] != expected:
        raise ValueError("Run registration differs from current source")
    rows, branches, trace = [], [], []
    baselines, validations = {}, {}
    duty = load_policy() | {"loading_s": m["grouped_conditions"]["loading_s"]}
    indexed_seeds = run.by_trial(run.seed_rows(cfg), stage)
    case_count = cfg["outer_trials"][stage]
    from kmd_toc.d_final_selection_v1.ranking import rank_key, Candidate, Metrics
    for scale, (n, _, _) in cfg["scales"].items():
        case = next(c for c in m["cases"] if c["scale"] == scale)
        problem = load_problem(case["input"], m["configuration"]["rest_options"])
        base = run.read(v7 / scale / "B/plan.json")
        if (problem.fingerprint, problem.od.fingerprint) != (case["problem_hash"], case["od_hash"]):
            raise ValueError("Audit input identity")
        run.independent(problem, base, duty)
        initial = F(base["D_exact"]), F(base["W_exact"])
        baselines[scale] = initial
        slot = {(r["vehicle"], r["trip"]): r["customers"] for r in base["routes"]}
        od_index = {stop: i for i, stop in enumerate(problem.od.ids)}
        initial_routes_hash = run.digest([[od_index[x] for x in slot.get((v.vehicle_id, k), [])]
                                          for v in problem.vehicles for k in (1, 2)])
        scale_branches, scale_trials = [], []
        for outer in range(case_count):
            folder = source / f"{scale}_T{outer:03d}"
            outer_record = run.read(folder / "RESULT.json")
            if (outer_record["scale"], outer_record["outer"], outer_record["stage"], outer_record["status"]) != (
                    scale, outer, stage, "NORMAL_COMPLETE"):
                raise ValueError("Outer result identity")
            run.pin(folder / "plan.json", outer_record["plan_sha256"])
            bplans = []
            local_branches = []
            for seed in indexed_seeds[scale, outer]:
                branch = seed["branch"]
                bpath = folder / f"branch_{branch}"
                record = run.read(bpath / "RESULT.json")
                run.pin(bpath / "plan.json", record["plan_sha256"])
                plan = run.read(bpath / "plan.json")
                run.independent(problem, plan, duty)
                if record["seeds"] != seed or record["initial_physical_hash"] != base["physical_hash"]:
                    raise ValueError("Branch seed or initial plan mismatch")
                native = record["native"]
                c = m["classical_configuration"]["C"]
                total = max(c["minimum_search_limit_checks"], c["search_limit_checks_per_stop"] * n)
                check_limit = total // cfg["branches"]
                correct_stop = (native["stop_reason"] == "check_limit" and native["checks"] == check_limit
                                or native["stop_reason"] == "routing_optimal" and native["status"] == 7)
                if (native["initial_route_hash"] != initial_routes_hash
                        or native["accepted"][0]["route_hash"] != initial_routes_hash
                        or not correct_stop or native["check_limit"] != check_limit
                        or not native["delta_prefix"] or native["native_proposed_deltas"] < len(native["delta_prefix"])):
                    raise ValueError("Native initial state, trace, or stopping mismatch")
                cands = record["candidates"]
                if (len(cands) != record["completion_attempts"] or not 0 <= len(cands) <= cfg["max_physical_evaluations_per_branch"]
                        or len({(a["route_hash"], tuple(a["calls"])) for a in cands}) != len(cands)
                        or record["shots"] != 0 or record["cpu_affinity"] != [record["cpu"]]):
                    raise ValueError("Candidate budget or process isolation")
                remain = (base["physical_hash"], *initial)
                adopted_count = 0
                for order, item in enumerate(cands, 1):
                    if item["status"] == "FEASIBLE":
                        d, w = F(item["D_exact"]), F(item["W_exact"])
                        key = (*rank_key(Candidate(branch, Metrics(d, w)), Metrics(*initial))[:-2],
                               True, item["physical_hash"])
                        previous = (*rank_key(Candidate(branch, Metrics(*remain[1:])), Metrics(*initial))[:-2],
                                    remain[0] != base["physical_hash"], remain[0])
                        adopted = key < previous
                        if adopted:
                            remain = item["physical_hash"], d, w
                            adopted_count += 1
                        if adopted != item["adopted"]:
                            raise ValueError("Recorded incumbent update does not reproduce")
                    trace.append(dict(scale=scale, outer=outer, branch=branch, order=order, **item))
                measurements = F(plan["D_exact"]), F(plan["W_exact"])
                if ((plan["physical_hash"], *measurements) != remain
                        or (record["physical_hash"], F(record["D_exact"]), F(record["W_exact"])) != remain
                        or record["adopted"] != adopted_count
                        or record["feasible"] != sum(a["status"] == "FEASIBLE" for a in cands)):
                    raise ValueError("Branch quality or counters differ from trace")
                local_branches.append(dict(scale=scale, outer=outer, branch=branch, physical_hash=remain[0],
                    initial_physical_hash=record["initial_physical_hash"], routing_seed=seed["routing_seed"],
                    operator_seed=seed["operator_seed"], relay_pid=record["pid"], cpu=record["cpu"],
                    wall_s=record["wall_s"], cpu_s=record["cpu_s"], rss_MiB=record["rss_MiB"], shots=0,
                    physical_evaluation_attempts=len(cands), physical_feasible=record["feasible"], adopted=adopted_count,
                    **trace_summary(native), **exact_fields(metrics(*measurements, initial))))
                bplans.append(plan)
            if len({x["cpu"] for x in local_branches}) != 4 or len({x["relay_pid"] for x in local_branches}) != 4:
                raise ValueError("Branches do not have distinct CPUs and processes")
            winner = min(range(len(bplans)), key=lambda i: rank_key(
                Candidate(i, Metrics(F(bplans[i]["D_exact"]), F(bplans[i]["W_exact"]))), Metrics(*initial)))
            plan = run.read(folder / "plan.json")
            if (outer_record["winner"] != winner or plan != bplans[winner]
                    or outer_record["physical_hash"] != plan["physical_hash"]
                    or (outer_record["D_exact"], outer_record["W_exact"]) != (plan["D_exact"], plan["W_exact"])
                    or winner != min(range(4), key=lambda i: model.candidate_key(bplans[i], base, branch_id=i))):
                raise ValueError("QAOA outer selection rule mismatch")
            run.independent(problem, plan, duty)
            for item in local_branches:
                item["selected_branch"] = item["branch"] == winner
            scale_branches.extend(local_branches)
            scale_trials.append(outer_record | exact_fields(metrics(F(plan["D_exact"]), F(plan["W_exact"]), initial)))
        def distinct(items, key):
            return len({item[key] for item in items})
        validations[scale] = dict(outer_trials=len(scale_trials), branches=len(scale_branches),
            unique_seed_delta_prefixes=distinct(scale_branches, "delta_prefix_hash"),
            unique_accepted_search_histories=distinct(scale_branches, "native_history_hash"),
            unique_native_returned_assignments=distinct(scale_branches, "native_returned_hash"),
            unique_final_branch_plans=distinct(scale_branches, "physical_hash"),
            unique_final_outer_plans=distinct(scale_trials, "physical_hash"),
            distinct_outer_metric_pairs=len({(r["D_exact"], r["W_exact"]) for r in scale_trials}),
            retained_initial=sum(r["B_retained"] for r in scale_trials),
            improved_both=sum(r["D_reduction_km"] > 0 and r["W_reduction_min"] > 0 for r in scale_trials),
            physical_attempts=sum(r["physical_evaluation_attempts"] for r in scale_branches),
            physical_feasible=sum(r["physical_feasible"] for r in scale_branches),
            adopted=sum(r["adopted"] for r in scale_branches),
            native_local_optima=sum(r["local_optima"] for r in scale_branches),
            native_stop_counts=dict(Counter(r["native_stop"] for r in scale_branches)))
        rows.extend(scale_trials)
        branches.extend(scale_branches)
    return rows, branches, trace, baselines, validations


def historical(audit, v7, m, baselines):
    decision = run.read(audit / "FINAL_DECISION.json")
    if (decision["decision"], decision["manifest_sha256"], decision["audit_eligible_formal"]) != (
            "FINAL_RESULTS_READY", run.file_hash(v7 / "MANIFEST.json"), 270):
        raise ValueError("Historical final audit identity")
    for row in csv_rows(audit / "FIXED_B_CHECK.csv"):
        if ((F(row["D_exact"]), F(row["W_exact"])) != baselines[row["scale"]]
                or row["plan_sha256"] != m["fixed_initials"][row["scale"]]["plan_sha256"]):
            raise ValueError("Historical B differs")
    records = []
    cases = {c["trial_id"]: c for c in m["cases"]}
    keys = set()
    for item in csv_rows(audit / "TRIAL_CHECK.csv"):
        if item["method"] not in ("C_Idual", "D_quantum"):
            continue
        if not all(item[k] == "PASS" for k in ("science", "feasibility", "metrics", "comparison")):
            raise ValueError("Historical comparison plan was not independently validated")
        cid, scale, method = (item[key] for key in ("trial_id", "scale", "method"))
        if cid not in cases or cases[cid]["scale"] != scale or (method, cid) in keys:
            raise ValueError("Historical comparison inventory")
        keys.add((method, cid))
        saved = Path(item["plan_path"])
        if not saved.is_absolute():
            saved = run.ROOT / saved
        run.pin(saved, item["plan_sha256"])
        plan = run.read(saved)
        d, w = F(item["D_exact"]), F(item["W_exact"])
        if (plan["base_problem_hash"], plan["od_hash"], plan["physical_hash"], F(plan["D_exact"]), F(plan["W_exact"])) != (
                cases[cid]["problem_hash"], cases[cid]["od_hash"], item["physical_hash"], d, w):
            raise ValueError("Historical comparison inputs or metrics mismatch")
        records.append(dict(scale=scale, method=method, trial_id=cid, outer=item["outer_index"],
            physical_hash=item["physical_hash"], **exact_fields(metrics(d, w, baselines[scale]))))
    if Counter((a["scale"], a["method"]) for a in records) != {
            (scale, method): 30 for scale in baselines for method in ("C_Idual", "D_quantum")}:
        raise ValueError("Incomplete historical C or QAOA")
    return records


def quantile(sorted_values, probability):
    at = (len(sorted_values) - 1) * probability
    i = int(at)
    return sorted_values[i] + (at - i) * (sorted_values[min(i+1, len(sorted_values)-1)] - sorted_values[i])


def summarize(observations):
    groups = {(a["scale"], a["method"]): [] for a in observations}
    for a in observations:
        groups[a["scale"], a["method"]].append(a)
    output = []
    for (scale, method), items in sorted(groups.items()):
        for metric in METRICS:
            values = sorted(F(a[f"{metric}_exact"]) for a in items if a[f"{metric}_exact"] is not None)
            exact = {}
            if values:
                exact = dict(mean=mean(values), median=quantile(values, F(1, 2)),
                    min=values[0], max=values[-1], q1=quantile(values, F(1, 4)), q3=quantile(values, F(3, 4)))
            output.append(dict(scale=scale, method=method, metric=metric, observations=len(items),
                defined=len(values), sample_sd=stdev(values) if len(values) > 1 else None,
                **exact_fields(exact)))
    return output


def contrasts(summary):
    lookup = {(r["scale"], r["method"], r["metric"]): r.get("mean_exact") for r in summary}
    records = []
    for scale in sorted({a["scale"] for a in summary}):
        for a, b in combinations(METHODS, 2):
            def diff(metric, sign):
                x, y = lookup[scale, a, metric], lookup[scale, b, metric]
                return sign * (F(x) - F(y)) if x is not None and y is not None else None
            d, w = diff("D_km", 1), diff("W_min", 1)
            dp, wp = diff("D_reduction_pct", -1), diff("W_reduction_pct", -1)
            rd, rw = lookup[scale, a, "D_km"], lookup[scale, a, "W_min"]
            records.append(dict(scale=scale, reference=a, comparison=b,
                strict_dual_mean=(d > 0 and w > 0) if d is not None and w is not None else None,
                **exact_fields(dict(D_reduction_km=d, W_reduction_min=w, D_B_rate_difference_pp=dp,
                    W_B_rate_difference_pp=wp, D_reduction_pct_vs_reference=100*d/F(rd) if rd and F(rd) else None,
                    W_reduction_pct_vs_reference=100*w/F(rw) if rw and F(rw) else None))))
    return records


def papers(output, observations, summary):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    lookup = {(r["scale"], r["method"], r["metric"]): r for r in summary}
    lines = ["| 規模 | 手法 | N | D平均［km］ | D標本SD［km］ | W平均［分］ | W標本SD［分］ | 対B距離削減量［km］ | 対B待機削減量［分］ | 対B距離削減率［%］ | 対B待機削減率［%］ |",
             "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for scale in sorted({a["scale"] for a in observations}):
        for method in METHODS:
            row = [lookup[scale, method, metric] for metric in METRICS]
            ds, ws = (str(a["sample_sd"]) if a["sample_sd"] is not None else "—" for a in row[:2])
            lines.append(f"| {scale} | {LABELS[method]} | {row[0]['defined']} | {row[0]['mean']:.1f} | {ds} | {row[1]['mean']} | {ws} | "
                         f"{row[2]['mean']:.1f} | {row[3]['mean']} | {row[4]['mean']} | {row[5]['mean']} |")
    (output / "THESIS_TABLE.md").write_text("\n".join(lines) + "\n")
    for mode in ("distribution", "mean_sd"):
        fig, axes = plt.subplots(2, 3, figsize=(12.3, 6.0), layout="constrained")
        for i, metric in enumerate(("D_km", "W_min")):
            for j, scale in enumerate(("S1", "S2", "S3")):
                ax = axes[i, j]
                ax.set_title(scale)
                ax.set_ylabel("Total distance [km]" if i == 0 else "Total loading wait [min]")
                baseline = lookup[scale, "B", metric]["mean"]
                ax.axhline(baseline, color="0.42", linestyle="--", linewidth=1, label="Clarke–Wright")
                groups = [[a[metric] for a in observations if a["scale"] == scale and a["method"] == method]
                          for method in METHODS[1:]]
                if mode == "distribution":
                    ax.boxplot(groups, positions=[1, 2, 3], widths=.52, medianprops={"color": "black"})
                else:
                    for k, method in enumerate(METHODS[1:], 1):
                        r = lookup[scale, method, metric]
                        ax.errorbar(k, r["mean"], yerr=r["sample_sd"], color="black", marker="o", capsize=4)
                ax.set_xticks([1, 2, 3], ["OR-Tools v7", "Stochastic GLS", "QAOA hybrid"])
                if i == j == 0:
                    ax.legend(loc="best", frameon=False)
        fig.savefig(output / f"{mode}.eps")
        plt.close(fig)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=("probe", "pilot", "formal"))
    p.add_argument("--source", type=Path)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--probe", type=Path)
    p.add_argument("--v7", type=Path, default=run.DEFAULT_V7)
    p.add_argument("--view", type=Path)
    p.add_argument("--historical", type=Path, default=run.ROOT / "output/iterative_d3/final_integrity_v7_20261127/run")
    a = p.parse_args()
    os.environ.update(dict.fromkeys(run.THREADS, "1"))
    cfg = run.read(run.CONFIG / "protocol.json")
    v7 = a.v7.resolve()
    view = (a.view or Path(run.read(v7 / "MANIFEST.json")["execution_view"])).resolve()
    m = run.load_registration(v7, view, cfg)
    if a.action == "probe":
        probe(a.output, v7, m, cfg)
        return
    trials, branches, trace, bases, checks = validate(a.source, v7, m, cfg, a.action)
    report = dict(stage=a.action, decision="PASS", by_scale=checks, outer_trials=len(trials), branches=len(branches),
                  independent_recalculation=True, selection_matches_qaoa=True)
    if a.action == "pilot":
        report["seed_intervention"] = verify_probe(a.probe, a.source, cfg)
    else:
        observations = historical(a.historical, v7, m, bases)
        observations += [dict(scale=scale, method="B", trial_id=f"{scale}_B", **exact_fields(metrics(*base, base)))
                         for scale, base in bases.items()]
        observations += [row | dict(method="C_stochastic", trial_id=f"{row['scale']}_T{row['outer']:03d}") for row in trials]
        summary = summarize(observations)
        differences = contrasts(summary)
        report["compatibility"] = dict(formal_v7_manifest=cfg["formal_v7_manifest_sha256"],
            same_fixed_B=True, same_input_and_OD=True, same_grouped_conditions_and_independent_evaluator=True,
            same_final_rule_as_QAOA=True, equal_computational_budget=False,
            historical_audit_hashes={name: run.file_hash(a.historical / name) for name in
                                     ("FINAL_DECISION.json", "TRIAL_CHECK.csv", "FIXED_B_CHECK.csv")})
    a.output.mkdir()
    write_csv(a.output / "OUTER_TRIALS.csv", trials)
    write_csv(a.output / "BRANCHES.csv", branches)
    write_csv(a.output / "PHYSICAL_TRACE.csv", trace)
    if a.action == "pilot":
        out = a.output / "PILOT_VALIDATION.json"
        run.write(out, report)
        run.write(a.output / "FORMAL_FREEZE.json", dict(pilot_decision="PASS",
            registration=run.read(a.source / "REGISTRATION.json")["registration"],
            pilot_validation_sha256=run.file_hash(out), validator_sha256=run.file_hash(Path(__file__))))
    else:
        write_csv(a.output / "OBSERVATIONS.csv", observations)
        write_csv(a.output / "SUMMARY.csv", summary)
        write_csv(a.output / "CONTRASTS.csv", differences)
        run.write(a.output / "SUMMARY.json", dict(statistics=summary, contrasts=differences, verification=report))
        papers(a.output, observations, summary)


if __name__ == "__main__":
    main()
