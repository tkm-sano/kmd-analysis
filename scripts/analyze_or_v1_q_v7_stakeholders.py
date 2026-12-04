#!/usr/bin/env python3
"""Reproduce the stakeholder analysis from the validated archived plans."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from decimal import Decimal, localcontext
from fractions import Fraction as F
from hashlib import file_digest
from itertools import groupby
from pathlib import Path
from statistics import mean, variance
from xml.etree import ElementTree as ET
import csv
import json
import tempfile

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "output/iterative_d3/or_v1_q_v7_details_20261203"
ECON = ROOT / "output/thesis_discussion_economics_20261202_or_v1_q_v7"
METHODS = ("OR-v1", "Q-v7")
SIZES = {"S1": (1000, 10, 2), "S2": (2000, 20, 4), "S3": (4000, 40, 8)}
CLOCKS = ("completion_mean", "completion_last")
DIRECTIONS = ("early", "late", "equal")

DRIVER = {
    "configured": ("配置車両数", "台", "各試行の全配置車両"),
    "active": ("稼働車両数", "台", "各試行で稼働便がある配置車両"),
    "inactive": ("未稼働車両数", "台", "各試行の配置車両数−稼働車両数"),
    "waiting": ("平均荷待ち時間", "分／稼働車両", "各試行の稼働車両数"),
    "pre_reception": ("平均第1便受付前時間", "分／稼働車両", "各試行の稼働車両数"),
    "waiting_and_pre": ("平均荷待ち・受付前時間の合計", "分／稼働車両", "各試行の稼働車両数"),
    "confinement_0800": ("平均モデル拘束時間（8:00起点）", "分／稼働車両", "各試行の稼働車両数"),
    "confinement_reception": ("平均モデル拘束時間（第1便受付起点）", "分／稼働車両", "各試行の稼働車両数"),
    "activity": ("平均活動時間", "分／稼働車両", "各試行の稼働車両数"),
    "activity_max": ("最大活動時間（試行内最大の平均）", "分／稼働車両", "各試行の稼働車両の最大値"),
    "driving": ("平均運転時間", "分／稼働車両", "各試行の稼働車両数"),
    "loading": ("平均積込時間", "分／稼働車両", "各試行の稼働車両数"),
    "service": ("平均配送先作業時間", "分／稼働車両", "各試行の稼働車両数"),
    "break": ("平均休憩時間", "分／稼働車両", "各試行の稼働車両数"),
    "other": ("平均その他時間", "分／稼働車両", "各試行の稼働車両数"),
    "activity_sd": ("配送員間の活動時間の標本SD（試行内SDの平均）", "分／稼働車両", "各試行の稼働車両数−1"),
    "stop_count": ("平均担当配送先数", "地点／稼働車両", "各試行の稼働車両数"),
    "break_compliance": ("モデル休憩取得条件の充足率", "%", "各試行の稼働車両数"),
}
SERVICE = {
    "completion_rate": ("モデル上の配送完了率", "%", "各試行の全需要ID"),
    "completion_mean": ("平均配送完了時刻", "秒（00:00起点）", "各試行のモデル完了配送先数"),
    "completion_last": ("最終配送完了時刻（試行内最終の平均）", "秒（00:00起点）", "各試行の完了時刻の最大値"),
    "completion_delta": ("配送完了時刻の平均変化量", "秒（Q−OR）", "各試行の照合済み配送先数"),
    "early": ("早期化した配送先の割合", "%", "各試行の照合済み配送先数"),
    "late": ("後期化した配送先の割合", "%", "各試行の照合済み配送先数"),
    "equal": ("時刻が同じ配送先の割合", "%", "各試行の照合済み配送先数"),
}
FIELD_MAP = {
    "waiting": "waiting_s", "pre_reception": "pre_reception_s", "activity": "activity_s",
    "driving": "driving_s", "loading": "loading_s", "service": "service_s", "break": "break_s", "other": "other_s",
    "confinement_0800": "confinement_from_0800_s", "confinement_reception": "confinement_from_reception_s",
}
SOURCE = {
    "truck": "https://driver-roudou-jikan.mhlw.go.jp/truck/notice",
    "work": "https://jsite.mhlw.go.jp/gifu-roudoukyoku/content/contents/000674070.pdf#page=11",
    "delivery": "https://www.mlit.go.jp/seisakutokatsu/freight/re_delivery_reduce.html",
    "appointment": "https://www.kuronekoyamato.co.jp/ytc/customer/redelivery/change/date/",
    "job": "https://shigoto.mhlw.go.jp/Occupation/Detail?occupationId=483",
    "labor": "https://www.mhlw.go.jp/toukei/itiran/roudou/jikan/syurou/21/dl/gaiyou03.pdf#page=1",
}


def require(ok, context):
    if not ok:
        raise ValueError(context)


def rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        yield from csv.DictReader(stream)


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def sha(path):
    with path.open("rb") as f:
        return file_digest(f, "sha256").hexdigest()


def write_csv(path, fields, items):
    with path.open("x", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(fields)
        writer.writerows(items)


def write_text(path, text):
    with path.open("x", encoding="utf-8") as stream:
        stream.write(text.strip() + "\n")


def key(row):
    return row["method"], row["scale"], row["trial_id"]


def num(value, places=2):
    if value is None:
        return ""
    if isinstance(value, F):
        value = Decimal(value.numerator) / Decimal(value.denominator)
    return f"{value:.{places}f}"


def clock(value):
    tick = int(round(value))
    return f"{tick // 3600:02d}:{tick % 3600 // 60:02d}:{tick % 60:02d}"


def sd(values):
    v = variance([F(value) for value in values])
    with localcontext() as context:
        context.prec = 40
        return F((Decimal(v.numerator) / Decimal(v.denominator)).sqrt())


def quantile(values, percent):
    """Nearest rank on integer-second observations represented as counts."""
    rank = (sum(values.values()) * percent + 99) // 100
    cumulative = 0
    for value, n in sorted(values.items()):
        cumulative += n
        if cumulative >= rank:
            return value
    raise ValueError("empty quantile")


def checked_trials():
    manifest = read_json(DATA / "experiment_manifest.json")
    require(manifest["status"] == "PASS" and manifest["trials_verified"] == 180 and
            not manifest["validation_errors"], "input validation status")
    for name, digest in manifest["output_sha256"].items():
        require(sha(DATA / name) == digest, name)
    require("180/180" in (DATA / "validation_report.md").read_text() and
            "service_end_s" in (DATA / "data_dictionary.md").read_text(), "validation/dictionary metadata")
    ledger = {key(row): row for row in manifest["trials"]}
    expected_method = {"OR-v1": "C_Idual", "Q-v7": "D_quantum_common_reception_p2_v7"}
    require(len(ledger) == 180 and all(r["registered_method"] == expected_method[r["method"]]
                                      for r in ledger.values()), "registered methods")
    trials = {key(row): row for row in rows(DATA / "trial_metrics.csv")}
    require(trials.keys() == ledger.keys(), "trial ledger")
    for k, row in trials.items():
        verify_row(row, ledger)
        scale = k[1]
        shape = tuple(int(row[x]) for x in ("delivery_stop_count", "configured_vehicle_count", "configured_berth_count"))
        require(shape == SIZES[scale] and row["physical_hash"] == ledger[k]["physical_hash"] and
                row["problem_hash"] == manifest["input_by_scale"][scale]["problem_hash"] and
                row["od_hash"] == manifest["input_by_scale"][scale]["od_hash"], f"frozen trial {k}")
    cohort = Counter(k[:2] for k in trials)
    require(cohort == Counter({(m, s): 30 for m in METHODS for s in SIZES}), "cohort counts")
    refs = {}
    for s in SIZES:
        group = [r for k, r in trials.items() if k[:2] == ("OR-v1", s)]
        require({r["physical_hash"] for r in group} == {manifest["or_reference_physical_hash_by_scale"][s]},
                f"OR physical identity {s}")
        [ref] = [r for r in group if r["is_or_scale_reference"] == "1"]
        refs[s] = ref
    return manifest, trials, refs


def verify_row(row, trials):
    original = trials[key(row)]
    require(all(row[k] == original[k] for k in ("plan_sha256", "problem_hash", "od_hash")), f"row identity {key(row)}")


def gather_drivers(trials, refs):
    metrics, drivers, fixed_confinement, counts = {}, {}, {}, Counter()
    for k, group in groupby(rows(DATA / "driver_metrics.csv"), key):
        all_vehicles = list(group)
        for r in all_vehicles:
            verify_row(r, trials)
        counts[k[0]] += len(all_vehicles)
        t = trials[k]
        active = [r for r in all_vehicles if r["active"] == "1"]
        n = len(active)
        require(n == int(t["active_vehicle_count"]) and len(all_vehicles) == int(t["configured_vehicle_count"]),
                f"fleet counts {k}")
        model = {r["vehicle_id"]: int(r["activity_s"]) for r in active}
        require(len(model) == n and len({r["vehicle_id"] for r in all_vehicles}) == len(all_vehicles), "vehicle uniqueness")
        drivers[k] = model
        fixed_confinement[k] = {r["vehicle_id"]: int(r["confinement_from_0800_s"]) for r in active}
        vals = {code: F(sum(int(r[field]) for r in active), n * 60) for code, field in FIELD_MAP.items()}
        for code, field in FIELD_MAP.items():
            require(vals[code] * n * 60 == int(t[field]), f"driver total {k}/{field}")
        for r in active:
            require(int(r["activity_s"]) == sum(int(r[x]) for x in ("driving_s", "loading_s", "service_s", "waiting_s")) and
                    int(r["business_end_s"]) == max(int(r["final_return_s"]), int(r["break_end_s"])) and
                    int(r["confinement_from_0800_s"]) == int(r["business_end_s"]) - 28800 and
                    int(r["confinement_from_reception_s"]) == int(r["business_end_s"]) - int(r["first_reception_s"]) and
                    int(r["confinement_from_reception_s"]) == sum(int(r[x]) for x in ("activity_s", "break_s", "other_s")),
                    f"duty identities {k}/{r['vehicle_id']}")
        for r in all_vehicles:
            require(r["active"] == "1" or (not r["first_reception_s"] and not r["business_end_s"]), "inactive clock")
        complied = sum(43200 <= int(r["break_start_s"]) <= 46800 and
                       int(r["break_end_s"]) - int(r["break_start_s"]) == int(r["break_s"]) == 3600 and
                       r["break_placement"] in ("before_delivery_service", "after_delivery_service", "after_final_return_by_noon")
                       for r in active)
        require(variance([F(value) for value in model.values()]) == F(t["active_driver_activity_sample_variance_s2_exact"]),
                f"within-trial variance {k}")
        require(max(model.values()) == int(t["active_driver_activity_max_s"]), "within-trial maximum")
        vals.update(configured=F(len(all_vehicles)), active=F(n), inactive=F(len(all_vehicles)-n),
                    activity_max=F(max(model.values()), 60), activity_sd=sd(list(model.values())) / 60,
                    stop_count=F(sum(int(r["delivery_stop_count"]) for r in active), n),
                    break_compliance=F(complied * 100, n), waiting_and_pre=vals["waiting"] + vals["pre_reception"])
        metrics[k] = vals
    require(metrics.keys() == trials.keys(), "driver coverage")
    slot_metrics = {}
    for k, model in drivers.items():
        scale = k[1]
        baseline = drivers[key(refs[scale])]
        if k[0] == "OR-v1":
            require(model == baseline, f"OR slot identity {k}")
            continue
        common = baseline.keys() & model.keys()
        diff = [model[v] - baseline[v] for v in common]
        fixed_base = fixed_confinement[key(refs[scale])]
        slot_metrics[k] = dict(slots_higher=sum(v > 0 for v in diff), slots_lower=sum(v < 0 for v in diff),
                               slots_equal=sum(v == 0 for v in diff), slots_comparable=len(common),
                               slots_new_active=len(model.keys() - baseline.keys()),
                               slots_new_inactive=len(baseline.keys() - model.keys()),
                               slots_above_or_max=sum(v > max(baseline.values()) for v in model.values()),
                               slots_fixed_confinement_higher=sum(fixed_confinement[k][v] > fixed_base[v] for v in common),
                               slot_largest_increase_s=max(0, *diff))
    return metrics, slot_metrics, counts


def gather_deliveries(trials, refs):
    ref_ids = {key(r) for r in refs.values()}
    clocks = defaultdict(dict)
    pooled, stop_signs, metrics, counts = defaultdict(Counter), defaultdict(lambda: defaultdict(Counter)), {}, Counter()
    for k, group in groupby(rows(DATA / "delivery_metrics.csv"), key):
        method, scale, _ = k
        seen, durations = set(), Counter()
        clock_sum = latest = completed = 0
        trial = trials[k]
        for r in group:
            verify_row(r, trials)
            stop = r["stop_id"]
            end = int(r["delivery_complete_s"])
            require(stop not in seen and end == int(r["service_end_s"]), f"completion {k}/{stop}")
            seen.add(stop)
            clock_sum += end
            latest = max(latest, end)
            completed += int(r["model_completed"])
            if k in ref_ids:
                clocks[scale][stop] = end
            elif method == "OR-v1":
                require(end == clocks[scale][stop], f"OR delivery timestamp {k}/{stop}")
            elif method == "Q-v7":
                ref = refs[scale]
                before = clocks[scale][stop]
                delta = end - before
                sign = "early" if delta < 0 else "late" if delta > 0 else "equal"
                require((r["reference_trial_id"], r["reference_plan_sha256"], int(r["reference_delivery_complete_s"]),
                         int(r["delta_complete_s"]), r["completion_comparison"]) ==
                        (ref["trial_id"], ref["plan_sha256"], before, delta, sign), f"delivery comparison {k}/{stop}")
                durations[delta] += 1
                stop_signs[scale][stop][sign] += 1
        n = len(seen)
        require(n == SIZES[scale][0] == completed and latest == int(trial["final_delivery_complete_s"]) and
                seen == clocks[scale].keys(), f"delivery census {k}")
        counts[method] += n
        metrics[k] = dict(completion_rate=F(completed * 100, n), completion_mean=F(clock_sum, n), completion_last=F(latest))
        if method == "Q-v7":
            signs = (sum(c for x, c in durations.items() if x < 0), sum(c for x, c in durations.items() if x > 0), durations[0])
            for sign, count in zip(DIRECTIONS, signs):
                require(count == int(trial[f"{sign}_count"]) and F(count, n) == F(trial[f"{sign}_share_exact"]), f"sign {k}")
                metrics[k][sign] = F(count * 100, n)
            metrics[k]["completion_delta"] = F(sum(x * c for x, c in durations.items()), n)
            metrics[k]["median_delta"] = F(quantile(durations, 50))
            metrics[k]["p95_delta"] = F(quantile(durations, 95))
            pooled[scale].update(durations)
        else:
            require(metrics[k]["completion_mean"] == F(sum(clocks[scale].values()), n), f"OR clock identity {k}")
            metrics[k].update(completion_delta=F(0), early=F(0), late=F(0), equal=F(100))
    require(metrics.keys() == trials.keys(), "delivery trials")
    for k, v in metrics.items():
        if k[0] == "Q-v7":
            require(v["completion_mean"] - metrics[key(refs[k[1]])]["completion_mean"] == v["completion_delta"],
                    f"delta identity {k}")
    for scale, bin_counts in pooled.items():
        require(sum(bin_counts.values()) == SIZES[scale][0] * 30 and all(sum(c.values()) == 30
                for c in stop_signs[scale].values()), f"delivery distribution {scale}")
    return metrics, pooled, stop_signs, counts


def gather_facility(trials):
    trip_rollup, berth_rollup, event_rollup, counts = defaultdict(Counter), defaultdict(Counter), defaultdict(Counter), Counter()
    for r in rows(DATA / "trip_metrics.csv"):
        verify_row(r, trials)
        trip = trip_rollup[key(r)]
        trip.update(legs=1, parcels=int(r["parcel_count"]), waiting=int(r["waiting_s"]),
                    distance=F(r["distance_km_exact"]), loading=int(r["loading_s"]))
        counts["trip_metrics.csv", r["method"]] += 1
    for r in rows(DATA / "berth_metrics.csv"):
        verify_row(r, trials)
        require((int(r["opening_s"]), int(r["closing_s"]), int(r["available_s"])) == (28800, 72000, 43200), "berth window")
        berth_rollup[key(r)].update(berths=1, occupied=int(r["occupied_s"]), available=int(r["available_s"]))
        counts["berth_metrics.csv", r["method"]] += 1
    for r in rows(DATA / "activity_events.csv"):
        verify_row(r, trials)
        counts["activity_events.csv", r["method"]] += 1
        if r["event_type"] != "facility_state":
            continue
        k = key(r)
        event = event_rollup[k]
        a, b, n = (int(r[f]) for f in ("start_s", "end_s", "duration_s"))
        waiting, busy = int(r["waiting_vehicle_count"]), int(r["concurrent_berth_count"])
        require(a == event.get("end", 28800) and n > 0 and b-a == n and 0 <= busy <= SIZES[k[1]][2], "facility timeline")
        event.update(occupied=n * busy, waiting=n * waiting)
        event["end"] = b
        event["max_wait"] = max(event["max_wait"], waiting)
        event["max_busy"] = max(event["max_busy"], busy)
    metrics = {}
    for k, t in trials.items():
        trip, berth, event = trip_rollup[k], berth_rollup[k], event_rollup[k]
        require((trip["legs"], trip["parcels"], trip["waiting"], trip["distance"]) ==
                (int(t["active_trip_count"]), int(t["parcel_count"]), int(t["waiting_s"]), F(t["distance_km_exact"])),
                f"trip rollup {k}")
        require((berth["berths"], berth["occupied"], berth["available"], event["max_wait"], event["max_busy"]) ==
                tuple(int(t[f]) for f in ("configured_berth_count", "occupied_berth_s", "available_berth_s",
                                          "max_waiting_vehicle_count", "max_concurrent_berth_count")) and
                trip["loading"] == berth["occupied"] == event["occupied"] and
                event["waiting"] == int(t["waiting_s"]) and event["end"] == 72000 and
                F(berth["occupied"], berth["available"]) == F(t["berth_utilization_exact"]), f"facility rollup {k}")
        metrics[k] = dict(distance_km=trip["distance"], total_wait_min=F(t["waiting_s"])/60,
                          total_preact_h=F(t["pre_reception_s"])/3600, total_activity_h=F(t["activity_s"])/3600,
                          total_other_h=F(t["other_s"])/3600, total_break_h=F(t["break_s"])/3600,
                          total_confinement_0800_h=F(t["confinement_from_0800_s"])/3600,
                          total_confinement_reception_h=F(t["confinement_from_reception_s"])/3600,
                          max_waiting=F(event["max_wait"]), max_busy=F(event["max_busy"]),
                          berth_usage_pct=F(berth["occupied"] * 100, berth["available"]),
                          last_loading_s=F(t["final_loading_end_s"]), last_business_s=F(t["final_business_end_s"]))
    return metrics, counts


def gather_resources(trials):
    metrics, counts = {}, Counter()
    for r in rows(DATA / "computational_resources.csv"):
        verify_row(r, trials)
        counts["computational_resources.csv", r["method"]] += 1
        k = key(r)
        if r["record_type"] == "supervisor_attempt" and r["selected"] == "1":
            metrics[k] = dict(or_guard_wall_s=F(r["wall_s"]), or_guard_tree_cpu_s=F(r["cpu_s"]),
                              or_guard_sampled_rss_mib=F(r["peak_rss_mib"]))
        if r["record_type"] == "outer_branches":
            metrics[k] = dict(q_max_branch_wall_s=F(r["wall_s"]), q_sum_branch_cpu_s=F(r["cpu_s"]),
                              q_circuits=F(r["circuit_executions"]), q_shots=F(r["total_shots"]))
    require(metrics.keys() == trials.keys(), "formal resource scopes")
    require(sum(m.get("q_circuits", 0) for m in metrics.values()) == 87330 and
            sum(m.get("q_shots", 0) for m in metrics.values()) == 119730000, "formal quantum counters")
    return metrics, counts


def compare(data, scale, code):
    means = [mean([F(v[code]) for k, v in data.items() if k[:2] == (m, scale)]) for m in METHODS]
    return *means, means[1]-means[0]


def resource_and_economics(facility, formal_resources):
    meta = read_json(ECON / "input_manifest.json")["series"]
    require((meta["classical"], meta["hybrid"], meta["registration"]["Q-v7"]) ==
            ("OR-v1", "Q-v7", "qaoa-comparison-v7-common-reception-p2-n12"), "economic series")
    parameters = read_json(ECON / "economic_parameters.json")["parameters"]
    p = {name: F(parameters[name]["exact"]) for name in (
        "labor_cost_jpy_per_hour", "wage_jpy_per_hour", "distance_cost_jpy_per_km", "planning_days_per_year",
        "adopted_plans_per_day", "classical_trials_per_plan", "hybrid_trials_per_plan", "fx_jpy_per_usd")}
    require(p["planning_days_per_year"] == 365 and all(p[k] == 1 for k in (
        "adopted_plans_per_day", "classical_trials_per_plan", "hybrid_trials_per_plan")), "economic plan accounting")
    unknown = [r["metric"] for r in rows(DATA / "resource_measurement_gaps.csv")]
    require("simulator_and_retained_classical_cpu_wall" in unknown, "resource gaps")
    delta = {code: compare(facility, "S2", code)[2] for code in (
        "total_activity_h", "total_preact_h", "total_other_h", "total_confinement_0800_h",
        "total_confinement_reception_h", "total_break_h", "distance_km", "total_wait_min")}
    value = {}
    for r in rows(ECON / "economic_results_s2.csv"):
        require((r["scale"], r["series_classical"], r["series_hybrid"], r["n_outer_per_method"]) ==
                ("S2", "OR-v1", "Q-v7", "30"), "economic result identity")
        movable = r["condition"] == "勤務開始調整可能"
        t = -delta["total_activity_h"] - (0 if movable else delta["total_preact_h"])
        b = t * p["labor_cost_jpy_per_hour"] - delta["distance_km"] * p["distance_cost_jpy_per_km"]
        require((t, b, -delta["total_wait_min"], -delta["distance_km"], -delta["total_activity_h"],
                 -delta["total_preact_h"]) == tuple(F(r[f]) for f in ("delta_time_h_exact", "B_jpy_exact",
                 "delta_wait_min_exact", "delta_distance_km_exact", "delta_activity_h_exact",
                 "delta_pre_reception_h_exact")), "existing economic value reconciliation")
        value["adjustable" if movable else "fixed"] = (t, b)
    saved_costs = defaultdict(list)
    for r in rows(ECON / "cost_trial_references_s2.csv"):
        saved_costs[r["series"], r["model"]].append(F(r["cost_jpy"]))
        if r["model"].startswith("Braket "):
            formal = formal_resources["Q-v7", "S2", r["trial"]]
            require((F(r["tasks"]), F(r["shots"])) == (formal["q_circuits"], formal["q_shots"]), "Braket usage reference")
    cost = {k: (len(v), mean(v)) for k, v in saved_costs.items()}
    require({k: x[0] for k, x in cost.items()} == {
        ("OR-v1", "Fargate elapsed proxy"): 30, ("Q-v7", "Fargate elapsed proxy"): 3,
        ("Q-v7", "Braket cepheus"): 30, ("Q-v7", "Braket emerald"): 30}, "cost reference scope sizes")
    return p, delta, value, cost, unknown


def write_comparison(out, filename, data, definitions, show_clock=False):
    fields = ["scale", "metric_id", "指標", "単位", "OR-v1", "Q-v7", "増減_Q_minus_OR", "増減単位",
              "OR-v1_外側試行標本SD", "Q-v7_外側試行標本SD", "各方式の外側試行数", "試行内分母・定義"]
    if show_clock:
        fields += ["OR-v1_時分秒", "Q-v7_時分秒"]
    result = []
    for s in SIZES:
        for code, (label, unit, denom) in definitions.items():
            a, b, d = compare(data, s, code)
            within = [[F(v[code]) for k, v in data.items() if k[:2] == (m, s)] for m in METHODS]
            require(all(len(v) == 30 for v in within), f"table denominator {s}/{code}")
            row = [s, code, label, unit, num(a, 3), num(b, 3), num(d, 3), "ポイント" if unit == "%" else unit,
                   num(sd(within[0]), 3), num(sd(within[1]), 3), 30, denom]
            if show_clock:
                row += [clock(a), clock(b)] if code in CLOCKS else ["", ""]
            result.append(row)
    write_csv(out / filename, fields, result)
    return result


def check_inventory(counts):
    expected = {(r["file"], r["method"]): int(r["row_count"]) for r in rows(DATA / "data_inventory.csv")
                if r["record_type"] == "all" and r["method"] in METHODS}
    require(counts == expected, f"inventory mismatch: {counts} vs {expected}")


def summarize_slots(slots):
    result = {}
    for scale in SIZES:
        group = [v for k, v in slots.items() if k[1] == scale]
        summary = {f: mean(F(r[f]) for r in group) for f in group[0] if f != "slot_largest_increase_s"}
        summary.update(slots_higher_min=min(r["slots_higher"] for r in group),
                       slots_higher_max=max(r["slots_higher"] for r in group),
                       slots_fixed_confinement_higher_min=min(r["slots_fixed_confinement_higher"] for r in group),
                       slots_fixed_confinement_higher_max=max(r["slots_fixed_confinement_higher"] for r in group),
                       trials_slots_higher=sum(r["slots_higher"] > 0 for r in group),
                       trials_slot_above_or_max=sum(r["slots_above_or_max"] > 0 for r in group),
                       slot_largest_increase_s=max(r["slot_largest_increase_s"] for r in group))
        result[scale] = summary
    return result


def summarize_stops(pooled, signs):
    result = {}
    for s, distribution in pooled.items():
        by_stop = signs[s].values()
        result[s] = dict(comparisons=sum(distribution.values()), delta_min_s=min(distribution),
                         delta_p05_s=quantile(distribution, 5), delta_p50_s=quantile(distribution, 50),
                         delta_p95_s=quantile(distribution, 95), delta_max_s=max(distribution),
                         stops_ever_late=sum(c["late"] > 0 for c in by_stop),
                         stops_always_late=sum(c["late"] == 30 for c in by_stop),
                         stops_always_early=sum(c["early"] == 30 for c in by_stop),
                         stops_always_equal=sum(c["equal"] == 30 for c in by_stop),
                         stops_early_and_late=sum(c["early"] > 0 and c["late"] > 0 for c in by_stop))
    return result


def analysis_ledger(out, trial_sets, slots, stops, econ):
    parameters, changes, economics, costs, _ = econ
    data = []

    def add(group, s, method, tid, code, scope, value, unit, n, note):
        data.append((group, s, method, tid, code, scope, str(value), num(value, 8), unit, n, note))

    for category, trial_items, definitions in trial_sets:
        for (method, s, tid), vals in trial_items.items():
            for code, val in vals.items():
                unit = definitions[code][1] if code in definitions else metric_unit(code)
                add(category, s, method, tid, code, "trial", val, unit, 1, "検証済み正式計画の粒度")
        for s in SIZES:
            codes = sorted({f for k, v in trial_items.items() if k[1] == s for f in v})
            for code in codes:
                unit = definitions[code][1] if code in definitions else metric_unit(code)
                means = {}
                for method in METHODS:
                    sample = [F(v[code]) for k, v in trial_items.items() if k[:2] == (method, s) and code in v]
                    if not sample:
                        continue
                    means[method] = mean(sample)
                    for scope, val in (("outer_mean", means[method]), ("outer_sample_sd", sd(sample)),
                                       ("outer_min", min(sample)), ("outer_max", max(sample))):
                        add(category, s, method, "", code, scope, val, unit, len(sample), "方式内の外側試行")
                if len(means) == 2:
                    add(category, s, "Q-v7−OR-v1", "", code, "difference_of_outer_means",
                        means["Q-v7"]-means["OR-v1"], "ポイント" if unit == "%" else unit, 30,
                        "各方式30試行の平均差。規模内の方式間試行ペアなし")
    for s in SIZES:
        for label, measures in (("vehicle_slots", slots[s]), ("destination_distribution", stops[s])):
            for code, val in measures.items():
                n = stops[s]["comparisons"] if code.startswith("delta_") else SIZES[s][0] if code.startswith("stops_") else 30
                add(label, s, "Q-v7 vs OR-v1参照", "", code, "distribution", val, metric_unit(code), n,
                    "車両はモデルスロット。配送先は同一ID。配送先×試行は記述分布")
    for code, val in parameters.items():
        add("economics", "S2", "既存条件", "", code, "prior_parameter", val, metric_unit(code), "",
            "economic_parameters.jsonの保存参照")
    for label, (h, benefit) in economics.items():
        add("economics", "S2", label, "", "time_saved_h", "prior_partial_value", h, "人時／日", 30,
            "OR−Q。既存評価の時間範囲")
        add("economics", "S2", label, "", "gross_partial_benefit_jpy", "prior_partial_value", benefit, "円／日", 30,
            "OR−Qの時間価値と距離比例電力費。費用控除前")
        add("economics", "S2", label, "", "fixed_fee_limit_without_incremental_cost_jpy", "prior_partial_value",
            benefit * parameters["planning_days_per_year"], "円／年", 30, "追加計算費用と他の変動費をゼロと置く既存参照")
    for (method, model), (n, cost) in costs.items():
        add("economics", "S2", method, "", model, "prior_price_proxy", cost, "円／試行", n,
            "既存資料の参考価格条件。実課金値は未取得")
    for boundary in ("0800", "reception"):
        paid_delta = changes[f"total_confinement_{boundary}_h"] - changes["total_break_h"]
        for scenario, pay in (("income_preserved", F(0)), ("linear_hourly_existing_reference", paid_delta * parameters["wage_jpy_per_hour"])):
            for unit, val, code in (("円／日・20台", pay, f"income_delta_{boundary}"),
                                    ("円／稼働車両・日", pay / SIZES["S2"][1], f"income_delta_per_vehicle_{boundary}")):
                add("conditional_pay", "S2", scenario, "", code, "scenario_Q_minus_OR", val, unit, 30,
                    "総拘束−休憩が一律有給となる仮定。既存の賃金参照を例示使用")
    write_csv(out / "analysis_metrics.csv",
              ("category", "scale", "method_or_scenario", "trial_id", "metric_id", "statistic", "value_exact_or_40digit_sd",
               "display_value", "unit", "denominator_n", "definition"), data)


def metric_unit(code):
    if code.endswith("_h"):
        return "人時／日"
    if code.endswith("_s"):
        return "秒"
    if code.endswith("_km"):
        return "km"
    if code.endswith("_min"):
        return "分"
    if code.endswith("_pct"):
        return "%"
    if code.endswith("_mib"):
        return "MiB"
    if code.startswith("slots_"):
        return "台"
    if code.startswith("stops_"):
        return "地点"
    if code in ("wage_jpy_per_hour", "labor_cost_jpy_per_hour"):
        return "円／人時"
    if code == "distance_cost_jpy_per_km":
        return "円／km"
    if code == "fx_jpy_per_usd":
        return "円／USD"
    return "件"


def write_assumptions(out, parameters):
    p = parameters
    assumptions = [
        ("A01", "比較条件", "実験条件", "OR-v1のC_IdualとQ-v7のD_quantum_common_reception_p2_v7。S1/S2/S3の同一需要・OD・配置・バースで各方式30試行。考察の主対象S2は2,000地点・20台・4基。", "experiment_manifest.json", "固定需要上の方式比較"),
        ("A02", "比較条件", "実験結果", "OR-v1は規模内で全30件の物理ハッシュが一致。最小試行番号の代表物理計画とQの各試行を配送先IDで照合。方式間の外側試行番号は対応付けない。", "trial_metrics.csv; delivery_metrics.csv", "同一モデル配送先の比較"),
        ("A03", "集計条件", "分析上の仮定", "試行内の業務平均とSDは稼働車両を分母とし、配置・非稼働は別掲。外側30件の平均と標本SDを別計算。車両スロット比較は両方式で稼働するIDのみ。", "driver_metrics.csv", "車両IDは同一人物を表す識別子ではない"),
        ("A04", "業務時間", "実験条件", "活動は運転＋積込＋作業＋受付後荷待ち。受付前は8:00〜受付。その他は拠点で帰着後の休憩開始まで。休憩は60分で12:00〜13:00に開始。", "data_dictionary.md; driver_metrics.csv", "計画モデル上の時刻・活動"),
        ("A05", "勤務条件", "分析上の仮定", "8:00起点及び第1便受付起点を同じ採択計画上で別計算。業務終了は最終帰着と休憩終了の遅い方。受付開始の勤務変更は現場実装の条件。", "driver_metrics.csv", "現場の始業・指揮命令・準備の有無は未確認"),
        ("A06", "給与条件", "分析上の仮定", "所得維持は給与差0。時間比例はモデル拘束から休憩を除いた時間が全て同じ参照時給で支払われる場合。手当・残業割増・保証時間・所定外賃金は試算に含めない。", "A07; " + SOURCE["work"], "既存参照の条件付き例で実給与の推定とは区別"),
        ("A07", "賃金参照", "保存した公開情報の参照値", f"旧評価の賃金参照 {num(p['wage_jpy_per_hour'],0)} 円／人時。使用者の平均労働費用は {num(p['labor_cost_jpy_per_hour'],2)} 円／人時。", SOURCE["job"]+"; "+SOURCE["labor"], "賃金参照は賞与・残業分を含む統計。企業負担込み費用と個人の賃金を分ける"),
        ("A08", "時間の配分", "分析上の仮定", "勤務を短縮し本人が時間を使える、追加業務に振る、給与を維持し緩衝時間を確保する、の条件を比較。配分比率や追加作業量は設定しない。", "driver_metrics.csv; " + SOURCE["work"], "指揮命令下の待機・追加業務は勤務記録で確認"),
        ("A09", "配送サービス", "実験条件", "作業終了秒がモデル配完。Q−ORの符号で早期・後期・同時を分類。要約は試行内の全需要または対応IDが分母。", "delivery_metrics.csv", "配完率は需要のモデル上の処理率"),
        ("A10", "受取人の成果", "未確定", "受取希望・在宅・実際の引渡し・再配達・満足・時刻変化の効用は未観測。早期化と後期化の便益の符号を一律に決めない。", SOURCE["delivery"]+"; "+SOURCE["appointment"], "公開情報で欠測を補完しない"),
        ("A11", "拠点条件", "実験条件", "バースの8:00〜20:00の配置基数を分母。未使用も含め、待機・占有は半開区間の時間積分と最大を別集計。", "berth_metrics.csv; activity_events.csv", "設備の利用率と同時待機のピークは異なる"),
        ("A12", "経済条件", "既存の条件付き設定", f"1日1採用計画、年{p['planning_days_per_year']}計画、採用計画当たり各方式1外側試行。時間価値と距離比例電力費 {num(p['distance_cost_jpy_per_km'],5)} 円／km。", "economic_parameters.json; economic_results_s2.csv", "年値は同等需要の日を置く。既存部分評価の2勤務条件を維持"),
        ("A13", "時間の評価境界", "既存の条件付き設定", "開始調整は活動のみ、8:00固定は活動＋受付前を金額換算。表1の拘束には休憩・その他を含め、企業の価値・実支出・個人所得を別に扱う。", "economic_results_s2.csv; trial_metrics.csv", "追加費用・便益転換率・実際の価格と契約は未確定"),
        ("A14", "計算資源", "未確定", "共通境界のCPU・wall・RSS、実機の課金秒・同等品質、Qの模擬と古典工程の正式区分は未取得。価格試算は旧資料の条件付き参照。", "computational_resources.csv; resource_measurement_gaps.csv; cost_trial_references_s2.csv", "補足Q CPU価格参照n=3は正式品質の30試行と区別"),
        ("A15", "関係主体", "分析上の仮定", "技術提供者、経営者、拠点管理者、配送員、受取人。投資・配車・勤務配分・受取条件を決める権限と費用・便益・リスクの負担者を明示。", "表3; 形態III条件", "実主体の選好や交渉結果は未観測"),
        ("A16", "法令との関係", "公開情報", "拘束や休息・運転の実地確認では改善基準告示と客観的勤怠を別途参照する。モデル休憩充足率はモデル上の計数。", SOURCE["truck"]+"; "+SOURCE["work"], "本分析は実勤務の法令適合判定を扱わない"),
        ("A17", "分布", "分析上の仮定", "時刻差は整数秒で、全Q試行×同一規模の配送先の記述分布から最近順位法のP50・P95を算出。試行×配送先を推測統計の独立標本に数えない。", "delivery_metrics.csv; analysis_metrics.csv", "同一配送先は30試行に反復して現れる"),
    ]
    write_csv(out / "assumptions.csv", ("ID", "分類", "区分", "前提・仮定", "根拠", "留保"), assumptions)


def write_interests(out, d, customer, facility, slot, econ):
    _, _, economic, costs, _ = econ
    f = lambda code: compare(facility, "S2", code)
    a = lambda code: compare(d, "S2", code)
    c = lambda code: compare(customer, "S2", code)
    issue_rows = [
        ("投資採算性", "経営者・技術提供者",
         f"ORの既存CPU参考額は平均{num(costs['OR-v1','Fargate elapsed proxy'][1])}円／試行。正式に観測した計画品質を比較基準とする。",
         f"業務の部分評価は開始調整で{num(economic['adjustable'][1],1)}円／日、8:00固定で{num(economic['fixed'][1],1)}円／日。計算費・料金・導入費の追加が採算を左右する。",
         "価値が実現し、事業者の純増分価値が非負で、提供者も品質保証とサービス運用費を賄える契約を結べる。",
         "企業が負担する料金・固定費・失敗費が価値を上回る。配送員等に業務上の便益が残る場合もあり、企業単独の採算とは別に帰属を調べる。"),
        ("業務効率化", "拠点管理者・配送員",
         f"総荷待ち{num(f('total_wait_min')[0])}分／計画、最大同時待機{num(f('max_waiting')[0],0)}台、バース利用率{num(f('berth_usage_pct')[0])}%。",
         f"総待機{num(f('total_wait_min')[2])}分、最大同時待機{num(f('max_waiting')[1],0)}台。利用率は{num(f('berth_usage_pct')[1])}%で同じ。受付前は{num(f('total_preact_h')[2])}人時／日増加。",
         "受付調整を通知し、出勤の義務を実際にずらせる。待機を削減しながら設備処理と休憩を維持できる。",
         "拠点内の列だけが短くなり、受付前に出勤・在場・準備や待機を要求する。"),
        ("拘束時間の短縮", "経営者・配送員",
         f"稼働車両当たりモデル拘束は8:00起点{num(a('confinement_0800')[0])}分、受付起点{num(a('confinement_reception')[0])}分。",
         f"8:00固定で{num(a('confinement_0800')[2])}分増、受付起点で{num(-a('confinement_reception')[2])}分減。実際の自由時間は未観測。",
         "勤務開始・終了を調整し、対象時間帯に連絡待機や追加業務がなく、本人が時間を使える。",
         "8:00出勤を続ける、または短縮分を別作業に割り当てて終業を繰り上げない。"),
        ("労務費と所得", "経営者・配送員",
         "実賃金・手当・残業・待機への支払条件は未観測。既存評価の労働費用は機会価値参照。",
         "所得維持シナリオでは給与差0。時間比例では有給時間の符号で所得が変化する。業務余力を追加業務に回す場合の価値も別に確かめる。",
         "短縮と所得維持を両立するか、追加業務や緩衝時間の使い方と便益配分に合意する。",
         "有給時間削減が企業の支出を減らす一方で所得を減らす。追加業務で負荷が増えても待遇が変わらない。"),
        ("作業負荷の配分", "拠点管理者・配送員間",
         f"試行内の最大活動{num(a('activity_max')[0])}分、配送員間標本SD{num(a('activity_sd')[0])}分。",
         f"S2で活動増は{num(slot['slots_higher'],0)}台だが、8:00起点の拘束増は平均{num(slot['slots_fixed_confinement_higher'],1)}台。S1・S3では活動増のスロットもある。",
         "負荷上位、便数、休憩の実行可能性を監視し、増加分を相談・ローテーション・再配分で管理できる。",
         "総活動や平均が減っても負担が一部へ集中し、担当変更に裁量や補償がない。"),
        ("配送サービス水準", "配送事業者・配送員・受取人",
         f"モデル完了率100%、平均配完{clock(c('completion_mean')[0])}、最終配完{clock(c('completion_last')[0])}。",
         f"モデル完了率100%。平均の配完差{num(c('completion_delta')[2],1)}秒、最終配完の平均差{num(c('completion_last')[2],1)}秒。受取希望・再配達・満足は不明。",
         "希望・約束時間に合い、初回受取と配送員の時間余裕が両立する。",
         "早着・遅着が希望帯を外れ、受取失敗や再配達が増える。"),
        ("配送サービスの配分", "受取人間・配送事業者",
         "規模内のOR共通物理計画にある各配送先の配完秒を参照。",
         f"早期{num(c('early')[1])}%、後期{num(c('late')[1])}%、同時{num(c('equal')[1])}%。変化の方向と大きさが配送先により異なる。",
         "不利な時刻差の大きい地点・時間帯を把握し、希望に沿う通知・再調整が可能。",
         "平均の表示だけでは一部の遅延・希望時間逸脱を把握できず、負担が特定の層に偏る。"),
        ("技術利用の継続性", "配送事業者・技術提供者",
         "ORの監督区間に正式ログがあり、運用上の計画締切・移行費・障害費は未確定。",
         "Qは正式回路・shotsを保存。実機での同等品質、課金、親処理込みの実時間・サービス継続性は未確認。",
         "計画締切内に可行解を返し、計算予算・品質・障害時の代替運用を契約上明示する。",
         "キューや障害で出庫を遅らせる。追加費用・データ管理・供給停止リスクの負担者が決まらない。"),
    ]
    write_csv(out / "table03_stakeholder_interests.csv",
              ("争点", "関係主体", "OR-v1における状態", "Q-v7への変更に伴う影響", "利害が一致する条件", "利害が不一致となる条件"), issue_rows)
    return issue_rows


def write_type3(out, driver, service, facility, econ, distribution):
    _, _, economics, _, _ = econ
    a = lambda code: compare(driver, "S2", code)
    s = lambda code: compare(service, "S2", code)
    f = lambda code: compare(facility, "S2", code)
    rules = [
        ("経営者・技術提供者", "事業採算と費用負担", "条件付き水準",
         f"既存部分評価は開始調整{num(economics['adjustable'][1],1)}、8:00固定{num(economics['fixed'][1],1)}円／日。",
         "実現する1計画当たり便益が計算費差＋他変動費＋固定費／年計画数を賄う。契約・便益転換率と失敗費の帰属を決める。",
         "実請求額、費目別増分支出、実現便益、計画件数、採算・分配、障害費",
         "期限付き計画品質と課金・失敗・実行資源を同じ試行IDで保存する。"),
        ("拠点管理者・配送員", "受付・バース", "実験で定量化／実環境の許容幅は設定",
         f"最大待機{num(f('max_waiting')[0],0)}→{num(f('max_waiting')[1],0)}台。バース利用率{num(f('berth_usage_pct')[1])}%で同じ。受付前増。",
         "入場・待機・積込の場所を問わず観測し、待機の移転を把握する。許容待機台数と安全上限は現場で事前設定。",
         "入場・受付・積込ログ、受付前拘束、総待機、同時待機最大、占有率",
         "受付枠とバース容量、倉庫側の作業能力を設定し、時間窓の超過を検出する。"),
        ("経営者・配送員", "実勤務と自由時間", "実験で定量化／実現は条件付き",
         f"拘束差は8:00起点{num(a('confinement_0800')[2])}分、受付起点{num(a('confinement_reception')[2])}分／稼働車両。",
         "実際に始業をずらせるか、指示・準備・終業後作業を含め勤怠で確認する。短縮分の使途を事前に合意する。",
         "始終業・休憩・準備・待機ログ、追加業務、業務から離れた時間、本人の申告",
         "勤務開始・準備・休憩・業務終了の条件を独立に設定し、時間内訳を保存する。"),
        ("経営者・配送員", "所得と労務費", "条件付き水準／実支払未確定",
         "所得維持と、モデル上の休憩を除く全拘束に同率を掛ける所得試算を分離。",
         "賃金台帳で所定・時間外・待機・保証時間と手当を突合し、所得の許容変動幅を労使で決める。",
         "総支給、時間給、保証、残業・待機手当、企業負担、対象者別の変化",
         "勤務方針を制約・集計条件として切替可能にし、給与を最適化の便益へ自動加算しない。"),
        ("拠点管理者・配送員", "負荷・休憩・安全", "実験で定量化／実環境の許容幅は設定",
         "S2の活動増は0台。8:00起点では拘束が増える車両が存在。S1・S3では活動増のスロットもあった。モデル休憩条件は全員充足。",
         "実担当者の負荷上位・勤務、休憩場所と取得、連続運転・安全を確認。許容できる高負荷・偏りは事前登録。",
         "実活動のP95・最大・SD、割当の偏り、休憩遵守、休憩場所、疲労自己評定・安全指標",
         "活動上限・分散・休憩候補地を制約候補として検証し、割当変更と実行逸脱を記録する。"),
        ("配送事業者・受取人・配送員", "受取成功と時刻の配分", "実験で定量化／実成果は未確定",
         f"モデル完了率100%。後期{num(s('late')[1])}%、差のP95 {distribution['delta_p95_s']}秒。",
         "受取希望時間帯・約束時間帯に対する初回配完の許容水準を設定し、時間帯・地域・受取方法別に遅延と受取失敗を監視する。",
         "約束時間順守、希望帯適合、初回配完・再配達率、時刻差の分位点、満足度",
         "希望帯を入力でき、時間窓を外れる計画の検出と通知・再割当ができる。"),
        ("配送事業者・技術提供者", "計画の継続性", "実環境で設定すべき水準",
         "正式資源の計測境界は非対称。Qのshots・回路数は既知、実機の締切・品質・障害時挙動は未検証。",
         "運用の配車締切、必要可行率と品質下限、費用上限、障害時の代替運用を先に決めて検証する。",
         "親処理込みの経過P95、締切内可行率、品質、費用、失敗復旧・代替の回数",
         "期限付き可行計画・早期打切り・ORへのフォールバック、古典と実機の計測境界を実装する。"),
    ]
    write_csv(out / "type3_requirements.csv",
              ("関係主体", "争点", "水準の種類", "形態IIで確認されたこと", "形態IIIで満たすべき条件", "検証指標", "形態Iへの技術的還元"), rules)
    return rules


def write_svg(out, driver, facility, deliveries):
    svg = ET.Element("svg", xmlns="http://www.w3.org/2000/svg", width="240mm", height="195mm",
                     viewBox="0 0 1200 975", role="img", attrib={"aria-labelledby": "figure-title figure-description"})
    ET.SubElement(svg, "title", id="figure-title").text = "配送計画システムの変更に伴う関係主体間の利害関係モデル"
    ET.SubElement(svg, "desc", id="figure-description").text = "実線は形態IIで確認したモデル上の関係。破線は仮定に依存する関係と、実環境で検証する関係。"
    ET.SubElement(svg, "rect", width="1200", height="975", fill="white")
    defs = ET.SubElement(svg, "defs")
    arrow = ET.SubElement(defs, "marker", id="arrow", viewBox="0 0 10 10", refX="9", refY="5",
                          markerWidth="6", markerHeight="6", orient="auto")
    ET.SubElement(arrow, "path", d="M0 0 L10 5 L0 10 z", fill="#151515")

    def label(x, y, content, size=18, weight="400", align="middle", parent=svg):
        node = ET.SubElement(parent, "text", x=str(x), y=str(y), attrib={
            "font-family": "Noto Sans JP, sans-serif", "font-size": str(size), "font-weight": weight,
            "text-anchor": align, "fill": "#111"})
        node.text = content

    def line(path, kind, tip=True):
        action = {"d": path, "stroke": "#151515", "fill": "none", "stroke-width": "1.5",
                  "data-relation": kind}
        if kind == "conditional":
            action["stroke-dasharray"] = "6 5"
        if tip:
            action["marker-end"] = "url(#arrow)"
        ET.SubElement(svg, "path", action)

    def box(name, x, y, w, h, heading, body):
        group = ET.SubElement(svg, "g", id=name)
        ET.SubElement(group, "rect", x=str(x), y=str(y), width=str(w), height=str(h),
                      stroke="#151515", fill="white", attrib={"stroke-width": "1.5"})
        label(x+w/2, y+28, heading, 20, "700", parent=group)
        for i, content in enumerate(body):
            label(x+w/2, y+53+23*i, content, 16, parent=group)

    label(600, 42, "配送計画システムの変更に伴う関係主体間の利害関係モデル", 30, "700")
    line("M190 78 H245", "observed")
    label(257, 84, "形態IIで確認したモデル上の関係", 17, align="start")
    line("M615 78 H670", "conditional")
    label(682, 84, "仮定に依存・形態IIIで検証する関係", 17, align="start")

    line("M540 193 V214 H313 V233", "conditional")
    line("M660 193 V214 H872 V233", "observed")
    line("M872 319 V345", "observed")
    line("M313 319 V463", "conditional")
    line("M872 436 V463", "conditional")
    line("M600 542 V574 M152 574 H1048", "conditional", False)
    for x in (152, 376, 600, 824, 1048):
        line(f"M{x} 574 V603", "conditional")
        line(f"M{x} 694 V726", "conditional", False)
    line("M152 726 H1048 M600 726 V750", "conditional")
    line("M600 815 V833 H313 V852", "conditional")
    line("M565 895 H632", "conditional")
    line("M1148 895 H1175 V155 H868", "conditional")
    label(1157, 141, "設計へ還元", 14, align="end")

    wait_delta = compare(facility, "S2", "total_wait_min")[2]
    distance_delta = compare(facility, "S2", "distance_km")[2]
    activity_delta = compare(driver, "S2", "activity")[2]
    late = compare(deliveries, "S2", "late")[1]
    box("information", 332, 112, 536, 81, "情報処理システム",
        ["OR-Tools（ベースライン）〔OR-v1〕 → QAOA（Q-v7）"])
    box("cost", 54, 233, 518, 86, "情報処理費用",
        ["計算料金・導入費・障害時の費用は条件付き"])
    box("quality", 615, 233, 524, 86, "配送計画品質の変化",
        [f"S2の総走行距離 {num(distance_delta,3)} km、総荷待ち {num(wait_delta,2)} 分"])
    box("operation", 615, 345, 524, 91, "配送業務の変化",
        [f"平均活動 {num(activity_delta,2)} 分／稼働車両、配完の後期化 {num(late,2)}％"])
    box("conditions", 80, 463, 1040, 79, "社会経済的条件",
        ["勤務開始・給与体系・短縮時間の配分・受取希望・費用負担"])
    for identifier, x, head, body in (
        ("provider", 52, "技術提供者", ["供給・保守の費用", "料金と品質保証"]),
        ("management", 276, "経営者", ["投資採算・生産性", "費用と失敗負担"]),
        ("depot", 500, "拠点管理者", ["受付・バース運用", "担当負荷の配分"]),
        ("driver", 724, "配送員", ["勤務・所得・余裕", "追加業務と安全"]),
        ("recipient", 948, "受取人", ["希望帯との一致", "受取成功・再配達"]),
    ):
        box(identifier, x, 603, 200, 91, head, body)
    box("alignment", 184, 750, 832, 65, "利害の一致・不一致",
        ["便益の帰属・費用とリスクの負担・意思決定"])
    box("type3", 61, 852, 504, 89, "形態III　実環境における検証条件",
        ["実勤務・受取成果・拠点運用・実課金・継続性"])
    box("type1", 632, 852, 516, 89, "形態I　技術的要求への還元",
        ["締切内の可行計画・制約設定・資源計測・代替運用"])
    write_text(out / "figure01_stakeholder_model.svg", ET.tostring(svg, encoding="unicode"))
    parsed = ET.parse(out / "figure01_stakeholder_model.svg").getroot()
    ns = {"s": "http://www.w3.org/2000/svg"}
    require({p.get("data-relation") for p in parsed.findall("s:path", ns)} == {"observed", "conditional"} and
            all(any("stroke-dasharray" in p.attrib for p in parsed.findall("s:path", ns) if p.get("data-relation") == k)
                == (k == "conditional") for k in ("observed", "conditional")), "figure line styles")
    require(len(parsed.findall("s:g", ns)) == 13 and
            {num(wait_delta,2), num(distance_delta,3), num(activity_delta,2), num(late,2)} <=
            {token for t in parsed.findall(".//s:text", ns) for token in (t.text or "").replace("％","").split()},
            "figure groups or displayed evidence")


def write_sources(out, manifest):
    doc = [
        "# 情報源及び参照先", "",
        "## 実験・既存分析", "",
        f"- 正式入力一式 `{DATA.relative_to(ROOT)}/`。180計画の台帳、採択SHA-256、問題・ODは `experiment_manifest.json`。",
        "- 入力の `data_dictionary.md` と `validation_report.md` で算出条件と先行検証を確認し、 `data_inventory.csv` で読み取り件数を照合した。",
        f"- 既存経済性評価 `{ECON.relative_to(ROOT)}/`。 `input_manifest.json` でOR-v1/Q-v7の正式系列を確認し、価格条件は `economic_parameters.json`・`economic_parameter_sources.csv` の保存版を採用。試算は `economic_results_s2.csv`、課金の参考は `cost_trial_references_s2.csv`。",
        "- 円換算・各単価は2026年12月2日の保存資料に基づく参照。現在価格への差し替えや、実課金の推定補完はしていない。",
        "", "## 公開資料", "",
        f"- 厚生労働省の改善基準告示。実地の拘束・休息・運転条件の評価枠。モデル休憩の充足率を法令適合判定へ代入しない。 [改善基準告示]({SOURCE['truck']})",
        f"- 厚生労働省の労働時間把握ガイドライン。指揮命令下の手待時間や指示された準備・後始末の扱い、客観的記録の根拠。 [ガイドライン掲載資料]({SOURCE['work']})",
        f"- 国土交通省の再配達削減資料と事業者の受取変更案内。希望帯・通知・受取方法・不在を観測する根拠。公表再配達率を実験の入力や欠測補完に使用していない。 [国土交通省]({SOURCE['delivery']}) · [ヤマト運輸]({SOURCE['appointment']})",
        f"- 既存評価の賃金・企業負担換算の出典。job tagの賃金は給与条件に仮置きした場合の例示、総合調査は第16表の運輸業・郵便業欄の月額2項目を使う。母集団が異なる。 [job tag]({SOURCE['job']}) · [就労条件総合調査・第16表]({SOURCE['labor']})",
        "", "### 既存の費用パラメータの直接出典", "",
        "| パラメータ | 出典 | 保存台帳の参照時点 |",
        "|---|---|---|",
    ]
    wanted = {"distance_cost_jpy_per_km", "fx_jpy_per_usd", "fargate_vcpu_usd_per_hour", "braket_task_usd",
              "cepheus_shot_usd", "emerald_shot_usd", "ibm_payg_usd_per_minute"}
    for row in rows(ECON / "economic_parameter_sources.csv"):
        if row["parameter"] in wanted and row["url"]:
            doc.append(f"| {row['parameter']} | [{row['title']}]({row['url']}) | {row['effective_period']} |")
    doc.extend(["", "## 入力の指紋（SHA-256）", "",
                f"- 正式詳細データのマニフェスト `{sha(DATA / 'experiment_manifest.json')}`。",
                *(f"- 詳細データ `{f}` `{digest}`。" for f, digest in sorted(manifest["output_sha256"].items())),
                *(f"- 既存経済性資料 `{f}` `{sha(ECON / f)}`。" for f in (
                    "input_manifest.json", "economic_parameters.json", "economic_parameter_sources.csv",
                    "economic_results_s2.csv", "cost_trial_references_s2.csv"))])
    write_text(out / "sources.md", "\n".join(doc))


def markdown_table(header, data):
    def render(row):
        return "| " + " | ".join(str(v).replace("|", r"\|") for v in row) + " |"
    return "\n".join([render(header), render(["---"]*len(header)), *(render(row) for row in data)])


def write_report(out, t1, t2, t3, conditions, driver, delivery, operations, slots, stops, econ):
    p, deltas, benefits, costs, gaps = econ
    a = lambda code: compare(driver, "S2", code)
    c = lambda code: compare(delivery, "S2", code)
    f = lambda code: compare(operations, "S2", code)
    flow = lambda i: num(deltas[i], 4)
    dep_rows = []
    for scale in SIZES:
        dep_rows.append((scale, *(num(compare(operations, scale, v)[2]) for v in (
            "total_wait_min", "total_preact_h", "total_activity_h", "total_confinement_0800_h", "total_confinement_reception_h")),
            num(compare(delivery, scale, "completion_mean")[2], 1),
            num(compare(delivery, scale, "completion_last")[2], 1), num(compare(delivery, scale, "late")[1])))
    distribution_rows = [(s, v["comparisons"], v["delta_min_s"], v["delta_p05_s"], v["delta_p50_s"], v["delta_p95_s"],
                          v["delta_max_s"], v["stops_ever_late"], v["stops_always_late"], v["stops_early_and_late"])
                         for s, v in stops.items()]
    slot_rows = [(s, num(v["slots_comparable"], 1), num(v["slots_higher"], 2),
                  f"{v['slots_higher_min']}–{v['slots_higher_max']}", v["trials_slots_higher"],
                  v["trials_slot_above_or_max"], num(F(v["slot_largest_increase_s"], 60)),
                  num(v["slots_fixed_confinement_higher"], 2))
                 for s, v in slots.items()]
    condition_rows = []
    for label, key_, boundary in (("第1便受付起点／開始調整", "adjustable", "reception"), ("8:00起点／開始固定", "fixed", "0800")):
        hours, gross = benefits[key_]
        actual_delta = deltas[f"total_confinement_{boundary}_h"]
        wages = (actual_delta - deltas["total_break_h"]) * p["wage_jpy_per_hour"]
        condition_rows.append((label, num(actual_delta,4), "0.00", num(wages,2), num(wages/20,2),
                               num(hours,4), num(gross,2), num(gross*p["planning_days_per_year"],0)))
    change_s3 = compare(delivery, "S3", "completion_last")[2]
    text = f"""
# 配送員・受取人への影響と関係主体間の利害関係

OR-v1（OR-Tools）とQ-v7（QAOA）の正式採択計画各90件を比較した。S2ではQ-v7への変更で総荷待ちが **{num(-f('total_wait_min')[2])}分／計画減少**した。稼働車両当たりのモデル拘束は、8:00起点では **{num(a('confinement_0800')[2])}分延び**、第1便受付起点では **{num(-a('confinement_reception')[2])}分短くなった**。モデル上の全件配完を維持したが、配完が遅くなった配送先はQ各試行で平均 **{num(c('late')[1])}%** だった。

## 比較条件と集計

[前提・仮定台帳](assumptions.csv)では、固定された実験条件、確認した結果、既存の公開参照値、条件付き仮定、未確定事項を区別した。S1／S2／S3は1,000／2,000／4,000地点、10／20／40台、2／4／8バース。各規模・方式30試行で、同じ需要とODを使用する。規模内で同一物理ハッシュだったOR-v1の代表計画を配送先比較の参照とし、Q-v7各試行と配送先IDで照合した。外側試行番号は方式間で対応付けていない。

平均は試行内で規定の分母により算出し、方式・規模別に30試行を等重みで平均した。表1の業務平均は稼働車両を分母とした。配送員間の標本SDは各試行内で算出後に平均し、外側試行の標本SDは指標ごとに30試行について別計算した。ORの業務指標の外側SD 0は、保存された計画の規模内同一性を表す。数値の丸めは表の表示のみで、算出根拠は [analysis_metrics.csv](analysis_metrics.csv) に保持した。

## 表1　配送員の業務時間及び作業負荷の比較

S2の抜粋。外側試行の標本SD、分母とS1〜S3の全行は [表1のCSV](table01_driver_workload.csv)。

{markdown_table(["指標", "単位", "OR-v1", "Q-v7", "Q−OR"], [(r[2],r[3],r[4],r[5],r[6]) for r in t1 if r[0]=="S2"])}

各規模の変化を以下に示す。時間・合計は計画当たり。正は増加または後期化。

{markdown_table(["規模", "総荷待ち差［分］", "受付前差［人時］", "活動差［人時］", "8:00拘束差［人時］", "受付起点拘束差［人時］", "平均配完差［秒］", "最終配完差［秒］", "後期化［%］"], dep_rows)}

S1では稼働台数が9台から10台に増え、8:00起点のモデル拘束は計画全体で {num(compare(operations,'S1','total_confinement_0800_h')[2])} 人時増えた。稼働車両当たりでは {num(-compare(driver,'S1','confinement_0800')[2])} 分減少しており、配置・稼働の分母と計画全体の時間を併記する必要がある。

S2では総活動が {num(-deltas['total_activity_h'],3)} 人時減少する一方、受付前が {flow('total_preact_h')} 人時増加した。受付後の荷待ちだけで評価すると、この負担移転を見落とす。休憩の総時間の差は {flow('total_break_h')} 人時、その他時間の差は {flow('total_other_h')} 人時だった。休憩を含むモデル拘束の終点は最終帰着または休憩終了の遅い方。8:00起点の増加と受付起点の減少は、始業を調整できるかどうかで解釈が変わる。出勤前の指示、準備、待機、終業後作業の実態は勤怠と業務記録で確かめる。 [労働時間把握ガイドライン]({SOURCE['work']}) · [トラック運転者の改善基準告示]({SOURCE['truck']})

S2の最大同時待機は {num(f('max_waiting')[0],1)}台→{num(f('max_waiting')[1],1)}台。バース利用率は両方式 {num(f('berth_usage_pct')[1])}%で、待機の緩和と占有時間の削減は別の変化である。S2の共通稼働スロットでは活動時間が増えた車両は {num(slots['S2']['slots_higher'],0)} 台だったが、8:00起点の拘束が増えたのは平均 {num(slots['S2']['slots_fixed_confinement_higher'],1)} 台（範囲 {slots['S2']['slots_fixed_confinement_higher_min']}〜{slots['S2']['slots_fixed_confinement_higher_max']} 台）。S1・S3では活動増のスロットもあった。比較単位はモデル車両スロットで、実際の同一人物の経時差は未観測。

{markdown_table(["規模", "共通稼働の平均台数", "活動増の平均台数", "活動増の台数範囲", "活動増ありのQ試行", "OR最大超えのQ試行", "スロット単位の最大活動増加［分］", "8:00起点の拘束増の平均台数"], slot_rows)}

## 表2　配送先における配送サービス水準の比較

S2の抜粋。各基礎時刻と差は整数秒を使い、平均の時分秒は表示用に丸めた。早期化等のOR欄は自己比較を参照として置いた値。 [表2のCSV](table02_delivery_service.csv)

{markdown_table(["指標", "単位", "OR-v1", "Q-v7", "Q−OR"], [(r[2],r[3],r[12] or r[4],r[13] or r[5],r[6]) for r in t2 if r[0]=="S2"])}

時刻差の記述分布（Q−OR、秒）。P05・P50・P95は、規模ごとに全Q試行の対応配送先をまとめた最近順位法による。観測単位の反復を含む分布であり、独立標本に基づく区間推定は行っていない。「常時」は固定需要の30計画に限る。

{markdown_table(["規模", "配送先×Q試行", "最小", "P05", "中央値", "P95", "最大", "一度以上後期［地点］", "全30件後期［地点］", "早期と後期の両方を経験［地点］"], distribution_rows)}

S2の平均配完差は {num(c('completion_delta')[2],1)}秒、時刻差のP95は {stops['S2']['delta_p95_s']}秒。S3では、最後の配送先の完了は試行平均で {num(-change_s3/60)}分早まったが、後期化した配送先は平均 {num(compare(delivery,'S3','late')[1])}%だった。最終時刻と配完の配分は同じ尺度では捉えられない。希望時間帯との一致、実際の引渡し、再配達、満足度を観測して便益の方向を判定する。 [国土交通省の受取・再配達資料]({SOURCE['delivery']}) · [ヤマト運輸の受取日時変更]({SOURCE['appointment']})

## S2の経済性と時間配分

既存評価はOR-v1とQ-v7各30試行の正式値を使い、平均労働費用 {num(p['labor_cost_jpy_per_hour'])} 円／人時、距離比例電力費 {num(p['distance_cost_jpy_per_km'],5)} 円／km、年365計画、各方式1外側試行／採用計画という条件を維持した。開始調整の時間価値は活動のみ、8:00固定では活動＋受付前を使っている。表1のモデル拘束には休憩とその他時間も含む。例えばS2の8:00起点では、既存評価の対象時間が {num(-benefits['fixed'][0],4)} 人時増え、表1のモデル拘束は {flow('total_confinement_0800_h')} 人時増える。差はその他時間の変化に由来し、休憩総時間は同じだった。

所得維持の差は仮定として0円。時間比例欄は、モデル拘束から休憩を除いた全時間が一律に支払対象となり、給与単価に既存資料の {num(p['wage_jpy_per_hour'],0)} 円／人時を例示使用した場合のQ−OR。就業先の実時給、手当、契約上の保証、在場義務、割増は未確認。企業の部分評価額Bとは別の勘定であり、同じ時間価値を加算しない。 [情報源と参照時点](sources.md)

{markdown_table(["勤務条件", "モデル拘束 Q−OR［人時／日］", "所得維持の差［円／日］", "時間比例・20台合計［円／日］", "時間比例・稼働車両平均［円／日］", "既存評価の時間削減 OR−Q［人時／日］", "既存の部分評価 B［円／日］", "追加変動費・計算費を控除前の年上限［円］"], condition_rows)}

削減された時間の帰属は配分規則で変わる。勤務を短縮し所得を維持して本人が使えるなら、配送員に時間便益が生じ得る。時間比例で有給時間も減るなら所得低下との交換になる。追加業務へ振るなら企業には処理能力の余地が生じるが、終業時刻と追加負荷を確かめる必要がある。給与を維持して余裕時間にする場合は突発対応の価値を観測する。同じ短縮時間を自由時間、追加作業、設備・労務費削減として重複計上しない。

採算の条件は、計画当たりの実現便益が、計画当たり追加計算費＋他の追加変動費＋年間追加固定費÷年間採用計画数を賄うこと。既存部分評価では開始調整Bが {num(benefits['adjustable'][1],2)} 円／日、8:00固定Bが {num(benefits['fixed'][1],2)} 円／日。後者では、正の追加費用をこの部分評価だけで賄えない。ただし企業の採算の不成立と、配送員の受付後待機や一部配送先の時刻変化は併存し得る。

Fargateの歴史的参考はOR-v1の正式監督区間で平均 {num(costs['OR-v1','Fargate elapsed proxy'][1])} 円／試行（30件）、Q-v7は補足計測で平均 {num(costs['Q-v7','Fargate elapsed proxy'][1])} 円／試行（3件）。共通計測境界での正式な費用差は未取得。Braketの公開条件を回路実行数とshotsに適用した既存の参考平均は、cepheus {num(costs['Q-v7','Braket cepheus'][1],0)} 円、emerald {num(costs['Q-v7','Braket emerald'][1],0)} 円／試行（各30件）。実機の同等品質・実請求・契約価格は未確認で、採算の確定値は未取得。 [価格と対象系列](sources.md)

## 表3　配送計画システムの変更に伴う関係主体間の利害関係

表の一致・不一致は実験結果を基にした条件付きの整理で、実際の主体の選好や対立を観測した結果ではない。 [表3のCSV](table03_stakeholder_interests.csv)

{markdown_table(["争点", "関係主体", "OR-v1の状態", "Q-v7への変更に伴う影響", "一致する条件", "不一致となる条件"], t3)}

## 図1　配送計画システムの変更に伴う関係主体間の利害関係モデル

![図1　関係主体間の利害関係モデル](figure01_stakeholder_model.svg)

実線は形態IIで確認したモデル上の関係。破線は費用・勤務・受取条件に依存する関係ならびに形態IIIの検証から形態Iへ還元する要求。 [SVG原本](figure01_stakeholder_model.svg)

## 形態IIIでの検証条件と形態Iへの還元

[検証条件のCSV](type3_requirements.csv) は、モデルで観測した参照水準、条件が満たされたときの採算／所得の水準、実環境で合意・設定する許容幅を分けた。

{markdown_table(["関係主体", "争点", "水準の種類", "形態IIで確認したこと", "形態IIIで満たすべき条件", "検証指標", "形態Iへの還元"], conditions)}

実環境での比較では同一の締切とサービス要求を定め、需要量・曜日・地域・車両／バース容量の比較可能性を確認したうえで、配車日や拠点を単位として、受付・勤怠・給与・配完・料金を同じ実施記録に結合する。実測前の許容差や賃金額は固定しない。計画サービス側には、始業・希望帯・設備制約を表現し、同一の計測境界で締切・品質・課金・失敗を返し、代替計画を確保できることを要求する。取得済みの工程別資源不足（{len(gaps)}項目）は入力の `resource_measurement_gaps.csv` と [情報源](sources.md) に示す。

## 成果物と再生成

[仮定台帳](assumptions.csv) · [情報源](sources.md) · [表1](table01_driver_workload.csv) · [表2](table02_delivery_service.csv) · [表3](table03_stakeholder_interests.csv) · [図1](figure01_stakeholder_model.svg) · [形態IIIの検証条件](type3_requirements.csv) · [算出根拠](analysis_metrics.csv) · [検証](validation_report.md)

リポジトリのルートで `python3 -B scripts/analyze_or_v1_q_v7_stakeholders.py --output <新規分析ディレクトリ>`。標準ライブラリで計算しSVGを生成する。元の正式成果物をSHA-256で照合したうえで読み取り、分析成果物だけを別ディレクトリに保存する。
"""
    write_text(out / "REPORT.md", text)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    target = parser.parse_args().output.resolve()
    require(not target.exists() and not any(target.is_relative_to(p) for p in (DATA, ECON)), "new output required")
    manifest, trials, refs = checked_trials()
    driver, raw_slots, driver_counts = gather_drivers(trials, refs)
    service, pooled, signs, delivery_counts = gather_deliveries(trials, refs)
    facility, facility_counts = gather_facility(trials)
    resources, resource_counts = gather_resources(trials)
    counts = facility_counts + resource_counts
    for m in METHODS:
        counts["trial_metrics.csv", m] = sum(k[0] == m for k in trials)
        counts["driver_metrics.csv", m] = driver_counts[m]
        counts["delivery_metrics.csv", m] = delivery_counts[m]
    check_inventory(counts)
    econ = resource_and_economics(facility, resources)
    require(read_json(ECON/"input_manifest.json")["series"]["registration"]["OR-v1"] ==
            manifest["source_sha256"]["output/iterative_d3/formal_J30_grouped_v7_20261126/MANIFEST.json"],
            "same OR-v1 experimental manifest in economics")
    slots, stops = summarize_slots(raw_slots), summarize_stops(pooled, signs)
    with tempfile.TemporaryDirectory(dir=target.parent, prefix=".stakeholder-analysis-") as stage:
        out = Path(stage) / "results"
        out.mkdir()
        write_assumptions(out, econ[0])
        write_sources(out, manifest)
        t1 = write_comparison(out, "table01_driver_workload.csv", driver, DRIVER)
        t2 = write_comparison(out, "table02_delivery_service.csv", service, SERVICE, show_clock=True)
        t3 = write_interests(out, driver, service, facility, slots["S2"], econ)
        conditions = write_type3(out, driver, service, facility, econ, stops["S2"])
        analysis_ledger(out, (("driver", driver, DRIVER), ("service", service, SERVICE), ("facility", facility, {}),
                              ("vehicle_slots", raw_slots, {}), ("resources", resources, {})), slots, stops, econ)
        write_svg(out, driver, facility, service)
        write_report(out, t1, t2, t3, conditions, driver, service, facility, slots, stops, econ)
        require(sum(1 for _ in rows(out / "table01_driver_workload.csv")) == 3*len(DRIVER) and
                sum(1 for _ in rows(out / "table02_delivery_service.csv")) == 3*len(SERVICE) and
                len(t3) == 8 and len(conditions) == 7, "output roster")
        validation = [
            "# 検証結果", "", "**PASS**。正式採択計画180件、OR-v1・Q-v7各規模30件。", "",
            "- 入力マニフェストの全SHA-256、方法ID、試行と問題・ODの紐付け、各規模のORの物理ハッシュ1種類と参照1計画を検証。",
            "- 配置・稼働・未稼働数、活動4構成、業務終了時刻、休憩、拘束2定義、配送員間標本分散、試行間のSDを照合。",
            "- 全42万配送先行のID・被覆・作業終了、QのOR参照時刻・計画SHA・符号、割合の分子と分母を検証。差は整数秒で再計算し、方式別時刻平均差と一致。",
            "- 配送便の需要・距離・待機、バースの占有・全開場秒、拠点イベントの積分・最大数を試行集計と照合。",
            "- 計算記録はOの監督範囲とQの枝範囲を区別。Q全87,330回路・119,730,000 shotsを照合。欠測の資源時間・実課金は値を挿入していない。",
            "- S2の既存部分評価を厳密な労働費用・距離比例電力費・保存時間範囲で再計算し、両勤務条件の保存値と一致。Braketの参考件数・shotsを対応する正式Q試行と照合。",
            f"- 表1は{len(t1)}行、表2は{len(t2)}行、表3は{len(t3)}項目、形態IIIは{len(conditions)}条件。図1のSVG構文、実線と破線、図中の4数値を検証。",
            "", "## 照合したCSV行数", "",
            markdown_table(["ファイル", "OR-v1", "Q-v7"], [(name,counts[name,"OR-v1"],counts[name,"Q-v7"])
                                                          for name in sorted({name for name,_ in counts})]),
            "", "不一致なし。活動時間のSDは厳密分散から平方根を40桁で算出し、表の表示時に丸めている。配完P50・P95は整数秒の最近順位。",
        ]
        write_text(out / "validation_report.md", "\n".join(validation))
        require(not target.exists(), "output already exists")
        out.rename(target)
    print(f"PASS: {target}")


if __name__ == "__main__":
    main()
