#!/usr/bin/env python3
"""Export and validate the archived OR-v1 and Q-v7 winners without search."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from contextlib import ExitStack
from decimal import Decimal, localcontext
from fractions import Fraction
from hashlib import file_digest, sha256
from math import fsum
from pathlib import Path
import csv
import json
import statistics
import sys
import tarfile
import tempfile

ROOT = Path(__file__).resolve().parents[1]
GROUP = ROOT / "output/iterative_d3"
OR = GROUP / "formal_J30_grouped_v7_20261126"
Q = GROUP / "qaoa_comparison_v7_common_reception_20261201"
Q_INHERITED = GROUP / "qaoa_postrouting_formal_20261201_v1/REGISTRATION.json"
DEPTHS = GROUP / "economics_evidence_audit_20261201_v1/qaoa_sdk_depth_v7.csv"
AUDIT = ROOT.parent / "kmd-or-v1-q-v7-data-audit-20261203.md"
OR_SHA = "bd834714b614d3bd7e1f7f8eae4b5de9afbdb90b9c9516b22b7b58c0aaa78e9f"
Q_DESIGN_SHA = "f4d122b2799a640668f0faea31fa1f2984a36aa3f2a554dc2fdda7f9c3e030a5"
OR_METHOD = "C_Idual"
Q_METHOD = "D_quantum_common_reception_p2_v7"
SCALES = ("S1", "S2", "S3")
OPEN, CLOSE = 28800, 72000

KEY = "method scale trial_id plan_sha256 problem_hash od_hash"
TOTALS = "delivery_stop_count parcel_count distance_km_exact driving_s loading_s service_s waiting_s activity_s"
SCHEMA = {
    "trial_metrics": KEY + " outer_index physical_hash plan_path receipt_path receipt_sha256 selected_branch"
    " configured_vehicle_count active_vehicle_count active_trip_count " + TOTALS +
    " pre_reception_s break_s other_s confinement_from_0800_s confinement_from_reception_s"
    " active_driver_activity_mean_s_exact active_driver_activity_max_s active_driver_activity_sample_variance_s2_exact"
    " active_driver_activity_sample_sd_s final_loading_end_s final_delivery_complete_s final_return_s"
    " final_business_end_s max_waiting_vehicle_count max_concurrent_berth_count configured_berth_count"
    " occupied_berth_s available_berth_s berth_utilization_exact model_completed_count"
    " is_or_scale_reference reference_trial_id reference_plan_sha256 early_count late_count equal_count"
    " matched_delivery_count early_share_exact late_share_exact equal_share_exact",
    "driver_metrics": KEY + " vehicle_id active trip_count " + TOTALS +
    " pre_reception_s break_s other_s first_reception_s break_start_s break_end_s"
    " break_placement final_delivery_complete_s final_return_s business_end_s"
    " confinement_from_0800_s confinement_from_reception_s",
    "trip_metrics": KEY + " vehicle_id trip_no berth_id reception_s loading_start_s loading_end_s departure_s"
    " return_s " + TOTALS + " in_trip_break_s",
    "delivery_metrics": KEY + " stop_id vehicle_id trip_no visit_sequence arrival_s service_start_s service_end_s"
    " delivery_complete_s parcel_count model_completed reference_trial_id reference_plan_sha256"
    " reference_delivery_complete_s delta_complete_s completion_comparison",
    "berth_metrics": KEY + " berth_id opening_s closing_s occupied_s available_s utilization_exact occupied_interval_count",
    "activity_events": KEY + " event_type vehicle_id trip_no berth_id stop_id visit_sequence"
    " from_location_id to_location_id break_placement start_s end_s duration_s"
    " concurrent_berth_count waiting_vehicle_count",
    "computational_resources": KEY + " record_type scope branch iteration candidate_index selected status origin"
    " source_path source_sha256 depth_source_path depth_source_sha256 wall_s cpu_s parent_cpu_s child_cpu_s"
    " cpu_count cpu_ids_json native_threads_per_worker peak_rss_mib memory_scope"
    " routing_checks route_pool_size cp_callbacks cp_conflicts cp_internal_branches"
    " local_call_count evaluations physical_evaluation_count circuit_executions training_shots final_shots total_shots qaoa_p sdk_qubits"
    " sdk_gate_depth_unmeasured sdk_structure_hash route_hash candidate_physical_hash calls_s_json"
    " distance_km_exact waiting_min_exact objective_exact_integer local_objective status_detail",
}

LABELS = {
    "trial_metrics": "試行別",
    "driver_metrics": "配送員別（配置車両）",
    "trip_metrics": "配送便別（稼働便）",
    "delivery_metrics": "配送先別",
    "berth_metrics": "バース別",
    "activity_events": "配送業務・拠点イベント",
    "computational_resources": "既存資源・候補記録",
}

GAPS = (
    ("OR-v1 / Q-v7", "outer_end_to_end_wall_s", "試行全体の実経過時間の比較",
     "親ループで投入・終了・採択・検証・公開の単調時計を記録。波と試行、共有I/Oを分離",
     "OR監督区間とQ最長枝を参考値として使用"),
    ("OR-v1 / Q-v7", "outer_end_to_end_cpu_s", "同一境界での累積CPU工数",
     "親・全ワーカー・再試行を同時に計測し、親の共有工数を別計上",
     "ORの監督親子とQの4枝のCPUを境界別に使用"),
    ("OR-v1 / Q-v7", "outer_concurrent_memory_peak", "親と全ワーカーの同時メモリ容量",
     "同一境界の同時RSSサンプルと集計定義を記録。サンプル間隔と共有ページを明示",
     "OR監督中のサンプル最大とQ局所終了時のプロセス高水位を別に使用"),
    ("OR-v1", "exclusive_routing_and_cp_cpu_s", "Routing・CP-SAT・評価の排他CPU配分",
     "Routing呼出し・CP各段階・共通評価・I/Oに非侵襲の計測点を追加",
     "ワーカー全体CPUを使用"),
    ("Q-v7", "simulator_and_retained_classical_cpu_wall", "MPS・模擬測定と実機移行後に残る古典処理の分離",
     "evolve・sample・数値診断・COBYLA・回路構築・復号・受付評価の排他CPUと壁時間を記録",
     "正式の局所求解全体を使用。別系列のS2工程計測3件は本データに含めない"),
    ("OR-v1 / Q-v7", "candidate_timestamps_and_cpu", "候補品質と時刻・積算CPUの関係",
     "ORのRouting受理／CPコールバックとQの距離／受付段階に候補IDと計測点を追加",
     "保存された段階・候補の順序を使用。ORの全内部候補とQの候補別計時は空欄"),
    ("Q-v7", "qpu_isa_depth_runtime_cost", "対象機の技術・費用評価",
     "回路変換の設定・ISA深さ・実機時間・通信・失敗を別計測。論理回路のオフライン変換を先行",
     "正式SDKの測定命令追加前の深さを使用。実機は別の検証範囲"),
)

ROSTER = [(scale, i) for scale in SCALES for i in range(30)]


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read(path):
    return json.loads(path.read_bytes())


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def checked(path, expected):
    actual = digest(path)
    require(actual == expected, f"SHA-256 mismatch: {path}")
    return actual


def source_name(path):
    return str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path)


def rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def index(items, key):
    mapped = {key(item): item for item in items}
    require(len(mapped) == len(items), "duplicate key")
    return mapped


def csv_writer(stack, directory, name, fields):
    stream = stack.enter_context((directory / f"{name}.csv").open("x", encoding="utf-8", newline=""))
    writer = csv.DictWriter(stream, fieldnames=fields.split())
    writer.writeheader()
    return writer


def verify_inputs():
    checked(OR / "MANIFEST.json", OR_SHA)
    checked(Q / "DESIGN.json", Q_DESIGN_SHA)
    original, design = read(OR / "MANIFEST.json"), read(Q / "DESIGN.json")
    q_registration, q_verification = read(Q / "REGISTRATION.json"), read(Q / "VERIFICATION.json")
    require(q_registration["design_sha256"] == Q_DESIGN_SHA and
            q_registration["version"] == design["version"] == "qaoa-comparison-v7-common-reception-p2-n12" and
            q_registration["formal_J_per_scale"] == original["formal_J"] == 30 and
            (q_verification["status"], q_verification["trials"], q_verification["branches"]) == ("PASS", 90, 360),
            "formal registration mismatch")
    for name, expected in q_verification["hashes"].items():
        checked(Q / name, expected)
    for name, expected in original["registration_hashes"].items():
        checked(OR / name, expected)
    for pins in (original["input_hashes"], design["sha256"],
                 read(Q_INHERITED)["initial_and_reference_pins"]):
        for path, expected in pins.items():
            checked(Path(path), expected)

    binding = read(OR / "MIRROR_BINDING.json")
    mirror = Path(binding["execution_view"])
    archive = OR / "EXECUTION_MIRROR.tar.gz"
    checked(archive, binding["archive_sha256"])
    with tarfile.open(archive) as frozen:
        files = [entry for entry in frozen if entry.isfile()]
        require(len(files) == binding["execution_view_files"], "mirror file count")
        for entry in files:
            checked(mirror / entry.name, sha256(frozen.extractfile(entry).read()).hexdigest())

    official_or = read(OR / "method_execution/C_Idual/COMPLETE.json")
    require((official_or["method"], official_or["manifest_sha256"]) == (OR_METHOD, OR_SHA),
            "OR completion registration")
    cases = index(original["cases"], lambda row: (row["scale"], row["outer_index"]))
    q_cases = index(design["configuration"]["cases"], lambda row: (row["scale"], row["ordinal"]))
    q_obs = index([row for row in rows(Q / "OBSERVATIONS.csv") if row["method"] == Q_METHOD],
                  lambda row: (row["scale"], int(row["outer"])))
    require(set(cases) == set(q_cases) == set(q_obs) == set(ROSTER) and
            set(official_or["trials"]) == {case["trial_id"] for case in cases.values()},
            "formal roster mismatch")
    depth_rows = index(rows(DEPTHS), lambda row: (row["trial_id"], int(row["branch"]), int(row["iteration"])))
    require(set(depth_rows) == {(f"{scale}_T{i:03d}", b, it) for scale, i in ROSTER
                                for b in range(4) for it in range(1, 11)}, "SDK depth evidence roster")
    return original, design, mirror, cases, q_cases, q_obs, official_or, q_verification, depth_rows


def load_evaluator(mirror):
    sys.path[:0] = [str(mirror / "scripts"), str(mirror / "src")]
    from audit_grouped_loading_v2 import independently_build
    from kmd_toc.duty_break_v1.policy import load_policy
    from kmd_toc.grouped_loading_v2 import model
    from kmd_toc.grouped_loading_v2.recheck import recheck
    from kmd_toc.iterative_v3.io import decode_routes, load_problem
    return model, independently_build, recheck, decode_routes, load_problem, load_policy


def select_or(case, official):
    trial = OR / "trials" / case["trial_id"] / OR_METHOD
    pointer_path = trial / "C_PUBLICATION.json"
    pointer = read(pointer_path)
    work = trial / "attempts" / pointer["run_id"] / "work"
    publication_path = work / "PUBLICATION.json"
    require(pointer["publication_sha256"] == official["trials"][case["trial_id"]], "OR trial pointer")
    checked(publication_path, pointer["publication_sha256"])
    seal = read(publication_path)
    identity = seal["identity"]
    expected = {"manifest_sha256": OR_SHA, "trial_id": case["trial_id"], "method": OR_METHOD, "branch": None,
                "seed": case["C_seed"], "problem_hash": case["problem_hash"], "od_hash": case["od_hash"],
                "initial_plan_sha256": case["initial_plan_sha256"]}
    require(all(identity[k] == v for k, v in expected.items()), "OR publication identity")
    for name, pin in seal["files"].items():
        checked(work / name, pin)
    return work / "plan.json", publication_path, trial, pointer["run_id"], seal["files"]["plan.json"]


def select_q(case, observed):
    trial = Q / "p2/trials" / f"{case['scale']}_T{case['ordinal']:03d}"
    receipt_path = trial / "TRIAL.json"
    receipt = read(receipt_path)
    require((receipt["status"], receipt["scale"], receipt["outer"], receipt["branch_count"]) ==
            ("PASS", case["scale"], case["ordinal"], 4), "Q trial receipt")
    plan_path = trial / "plan.json"
    checked(plan_path, receipt["plan_sha256"])
    checked(trial / f"branch_{receipt['branch']}" / "plan.json", receipt["plan_sha256"])
    require(receipt["physical_hash"] == observed["physical_hash"] and receipt["branch"] == int(observed["branch"])
            and Fraction(receipt["D_exact"]) == Fraction(observed["D_km_exact"])
            and Fraction(receipt["W_exact"]) == Fraction(observed["W_min_exact"]), "Q published observation")
    return plan_path, receipt_path, trial, receipt, receipt["plan_sha256"]


def exact_sum(items, field):
    return sum((Fraction(item[field]) for item in items), Fraction())


def totals(detail):
    fields = TOTALS.split()
    return {field: exact_sum(detail, field) for field in fields}


def add_event(events, event_type, start, end, **fields):
    require(start <= end, f"negative interval: {event_type} {fields}")
    if start != end:
        events.append(dict(event_type=event_type, start_s=start, end_s=end, duration_s=end - start, **fields))


def summarize_berths(plan, berth_ids, trip_rows, events):
    usage = {berth: [] for berth in berth_ids}
    changes = defaultdict(lambda: [0, 0])
    changes[OPEN]
    changes[CLOSE]
    for trip in trip_rows:
        reception, start, end = (trip[k] for k in ("reception_s", "loading_start_s", "loading_end_s"))
        require(OPEN <= reception <= start <= end <= CLOSE, "berth interval outside common window")
        usage[trip["berth_id"]].append((start, end))
        changes[start][0] += 1
        changes[end][0] -= 1
        changes[reception][1] += 1
        changes[start][1] -= 1
    berth_rows = []
    for berth, intervals in sorted(usage.items()):
        intervals.sort()
        require(all(a[1] <= b[0] for a, b in zip(intervals, intervals[1:])), f"berth overlap: {berth}")
        occupied = sum(b - a for a, b in intervals)
        berth_rows.append(dict(berth_id=berth, opening_s=OPEN, closing_s=CLOSE, occupied_s=occupied,
                               available_s=CLOSE - OPEN, utilization_exact=Fraction(occupied, CLOSE - OPEN),
                               occupied_interval_count=len(intervals)))

    busy = waiting = max_busy = max_waiting = area_busy = area_waiting = 0
    ticks = sorted(changes)
    for start, end in zip(ticks, ticks[1:]):
        delta_busy, delta_waiting = changes[start]
        busy += delta_busy
        waiting += delta_waiting
        require(0 <= busy <= len(usage) and 0 <= waiting <= plan["active_vehicles"], "facility count bound")
        add_event(events, "facility_state", start, end, concurrent_berth_count=busy, waiting_vehicle_count=waiting)
        max_busy = max(max_busy, busy)
        max_waiting = max(max_waiting, waiting)
        area_busy += (end - start) * busy
        area_waiting += (end - start) * waiting
    require([busy + changes[CLOSE][0], waiting + changes[CLOSE][1]] == [0, 0] and
            area_busy == sum(row["occupied_s"] for row in berth_rows) and
            area_waiting == plan["W_total_s"], "facility integral mismatch")
    return berth_rows, dict(max_waiting_vehicle_count=max_waiting, max_concurrent_berth_count=max_busy,
                            configured_berth_count=len(usage), occupied_berth_s=area_busy,
                            available_berth_s=len(usage) * (CLOSE - OPEN),
                            berth_utilization_exact=Fraction(area_busy, len(usage) * (CLOSE - OPEN)))


def extract_business(plan, problem, jobs, duty, reference):
    events, delivery_rows, trip_rows, driver_rows = [], [], [], []
    by_driver = defaultdict(list)
    breaks = index(plan["breaks"], lambda row: row["vehicle_id"])
    demand = {stop.stop_id: stop.demand for stop in problem.stops}
    depot = problem.depot.depot_id
    comparisons = Counter()
    for trip in plan["trips"]:
        v, k = trip["vehicle_id"], trip["trip_no"]
        job, rest = jobs[v, k], breaks[v]
        inside = rest["trip_no"] == k
        scope = dict(vehicle_id=v, trip_no=k)
        add_event(events, "berth_wait", trip["actual_reception_s"], trip["load_start_s"],
                  berth_id=trip["berth_id"], **scope)
        add_event(events, "loading", trip["load_start_s"], trip["load_end_s"], berth_id=trip["berth_id"], **scope)
        cursor, previous, service_total = trip["departure_s"], depot, 0
        for order, (visit, leg) in enumerate(zip(trip["visits"], job.travel_s), 1):
            stop = visit["stop_id"]
            arrival, start, end = (visit[key] for key in ("arrival_s", "service_start_s", "service_end_s"))
            require(cursor + leg == arrival and end - start == duty["service_s"], f"visit clock: {v}/{k}/{stop}")
            add_event(events, "driving", cursor, arrival, from_location_id=previous, to_location_id=stop,
                      stop_id=stop, visit_sequence=order, **scope)
            requires_rest = inside and rest["location_id"] == stop
            expected_start = rest["end_s"] if requires_rest and rest["placement"] == "before_delivery_service" else arrival
            require(start == expected_start, f"service start: {stop}")
            add_event(events, "delivery_service", start, end, stop_id=stop, visit_sequence=order, **scope)
            cursor = rest["end_s"] if requires_rest and rest["placement"] == "after_delivery_service" else end
            previous = stop
            service_total += end - start
            delivery = dict(**scope, stop_id=stop, visit_sequence=order, arrival_s=arrival, service_start_s=start,
                            service_end_s=end, delivery_complete_s=end, parcel_count=demand[stop], model_completed=1)
            if reference is not None:
                ref_id, ref_sha, ref_visits = reference
                before = ref_visits[stop]
                delta = end - before
                direction = "early" if delta < 0 else "late" if delta > 0 else "equal"
                comparisons[direction] += 1
                delivery.update(reference_trial_id=ref_id, reference_plan_sha256=ref_sha,
                                reference_delivery_complete_s=before, delta_complete_s=delta,
                                completion_comparison=direction)
            delivery_rows.append(delivery)

        require(cursor + job.travel_s[-1] == trip["return_s"], f"return clock: {v}/{k}")
        add_event(events, "driving", cursor, trip["return_s"], from_location_id=previous, to_location_id=depot, **scope)
        in_trip_break = rest["end_s"] - rest["start_s"] if inside else 0
        row = dict(**scope, berth_id=trip["berth_id"], reception_s=trip["actual_reception_s"],
                   loading_start_s=trip["load_start_s"], loading_end_s=trip["load_end_s"],
                   departure_s=trip["departure_s"], return_s=trip["return_s"], delivery_stop_count=len(job.customers),
                   parcel_count=sum(demand[s] for s in job.customers), distance_km_exact=job.distance_km,
                   driving_s=sum(job.travel_s), loading_s=trip["load_end_s"] - trip["load_start_s"],
                   service_s=service_total, waiting_s=trip["load_start_s"] - trip["actual_reception_s"],
                   in_trip_break_s=in_trip_break)
        row["activity_s"] = sum(row[k] for k in ("driving_s", "loading_s", "service_s", "waiting_s"))
        require(row["parcel_count"] == trip["parcels"] and row["waiting_s"] == trip["waiting_s"] and
                row["activity_s"] + in_trip_break == row["return_s"] - row["reception_s"],
                f"trip totals: {v}/{k}")
        trip_rows.append(row)
        by_driver[v].append((row, trip["visits"][-1]["service_end_s"]))

    require(Counter(row["stop_id"] for row in delivery_rows) == Counter(demand.keys()) and
            sum(row["parcel_count"] for row in delivery_rows) == sum(demand.values()), "delivery coverage or parcels")
    require(all(row["delivery_complete_s"] == row["service_end_s"] for row in delivery_rows), "delivery timestamp")
    for vehicle in problem.vehicles:
        v = vehicle.vehicle_id
        trips = by_driver[v]
        summary = dict(vehicle_id=v, active=int(bool(trips)), trip_count=len(trips),
                       **totals([row for row, _ in trips]))
        if trips:
            first = next(row["reception_s"] for row, _ in trips if row["trip_no"] == 1)
            last = max(row["return_s"] for row, _ in trips)
            rest = breaks[v]
            start, end = rest["start_s"], rest["end_s"]
            business_end = max(last, end)
            other = start - last if rest["trip_no"] is None else 0
            require(other >= 0 and end - start == duty["break_duration_s"], f"rest or other: {v}")
            add_event(events, "break", start, end, vehicle_id=v, trip_no=rest["trip_no"],
                      stop_id=rest["location_id"], break_placement=rest["placement"])
            add_event(events, "pre_reception", OPEN, first, vehicle_id=v)
            add_event(events, "other_after_return", last, last + other, vehicle_id=v)
            summary.update(pre_reception_s=first - OPEN, break_s=end - start, other_s=other,
                           first_reception_s=first, break_start_s=start, break_end_s=end,
                           break_placement=rest["placement"], final_delivery_complete_s=max(t for _, t in trips),
                           final_return_s=last, business_end_s=business_end,
                           confinement_from_0800_s=business_end - OPEN, confinement_from_reception_s=business_end - first)
            require(summary["confinement_from_reception_s"] == summary["activity_s"] + summary["break_s"] + other and
                    summary["confinement_from_0800_s"] == summary["pre_reception_s"] + summary["confinement_from_reception_s"],
                    f"confinement identity: {v}")
        driver_rows.append(summary)

    activity_by_driver = defaultdict(list)
    for event in events:
        activity_by_driver[event["vehicle_id"]].append((event["start_s"], event["end_s"]))
    for driver in driver_rows:
        intervals = sorted(activity_by_driver[driver["vehicle_id"]])
        if driver["active"]:
            require(intervals[0][0] == OPEN and intervals[-1][1] == driver["business_end_s"] and
                    all(a[1] == b[0] for a, b in zip(intervals, intervals[1:])),
                    f"non-contiguous driver ledger: {driver['vehicle_id']}")
        else:
            require(not intervals, "inactive vehicle event")

    trial = totals(trip_rows)
    require(trial == totals(driver_rows) and
            (trial["parcel_count"], trial["distance_km_exact"], trial["waiting_s"]) ==
            (plan["parcels"], Fraction(plan["D_exact"]), plan["W_total_s"]) and
            Fraction(trial["waiting_s"], 60) == Fraction(plan["W_exact"]), "trial conserved totals")
    active = [row for row in driver_rows if row["active"]]
    work = [row["activity_s"] for row in active]
    active_variance = statistics.variance(work) if len(work) > 1 else None
    with localcontext() as context:
        context.prec = 40
        active_sd = ((Decimal(active_variance.numerator) / Decimal(active_variance.denominator)).sqrt()
                     if active_variance is not None else None)
    trial.update(configured_vehicle_count=len(driver_rows), active_vehicle_count=len(active),
                 active_trip_count=len(trip_rows), model_completed_count=len(delivery_rows),
                 active_driver_activity_mean_s_exact=statistics.mean(work), active_driver_activity_max_s=max(work),
                 active_driver_activity_sample_variance_s2_exact=active_variance,
                 active_driver_activity_sample_sd_s=active_sd,
                 final_loading_end_s=max(row["loading_end_s"] for row in trip_rows),
                 final_delivery_complete_s=max(row["delivery_complete_s"] for row in delivery_rows),
                 final_return_s=max(row["final_return_s"] for row in active),
                 final_business_end_s=max(row["business_end_s"] for row in active),
                 **{k: sum(row[k] for row in active) for k in (
                     "pre_reception_s", "break_s", "other_s", "confinement_from_0800_s", "confinement_from_reception_s")})
    require((len(active), len(trip_rows), trial["final_return_s"]) ==
            (plan["active_vehicles"], plan["active_trips"], plan["final_return_s"]), "saved activity counts or return")
    if reference is not None:
        ref_id, ref_sha, ref_visits = reference
        require(set(ref_visits) == set(demand) and sum(comparisons.values()) == len(demand), "reference matching coverage")
        trial.update(reference_trial_id=ref_id, reference_plan_sha256=ref_sha, matched_delivery_count=len(demand))
        for direction in ("early", "late", "equal"):
            trial[f"{direction}_count"] = comparisons[direction]
            trial[f"{direction}_share_exact"] = Fraction(comparisons[direction], len(demand))

    require(all((b.opening_s, b.closing_s) == (OPEN, CLOSE) for b in problem.berths), "unexpected registered berth window")
    berth_rows, berth_totals = summarize_berths(plan, [b.berth_id for b in problem.berths], trip_rows, events)
    trial.update(berth_totals)
    events.sort(key=lambda row: (row["start_s"], row["end_s"], row["event_type"],
                                 row.get("vehicle_id", ""), row.get("berth_id", "")))
    return {"trial_metrics": [trial], "driver_metrics": driver_rows, "trip_metrics": trip_rows,
            "delivery_metrics": delivery_rows, "berth_metrics": berth_rows, "activity_events": events}


def load_record(path, record_type, scope, **fields):
    payload = path.read_bytes()
    return json.loads(payload), dict(record_type=record_type, scope=scope, source_path=source_name(path),
                                     source_sha256=sha256(payload).hexdigest(), **fields)


def plan_quality(plan):
    return dict(candidate_physical_hash=plan["physical_hash"], distance_km_exact=Fraction(plan["D_exact"]),
                waiting_min_exact=Fraction(plan["W_exact"]))


def or_resources(plan, plan_path, trial_dir, run_id, base, model, problem):
    work = plan_path.parent
    accounting_path = work / "WORK_ACCOUNTING.json"
    receipt = read(work / "ACCOUNTING_PUBLICATION.json")
    checked(work / "PUBLICATION.json", receipt["science_sha256"])
    checked(accounting_path, receipt["accounting_sha256"])
    account, row = load_record(accounting_path, "worker", "routing_and_cp_worker")
    job = read(work / "JOB.json")
    output = [row | dict(wall_s=account["wall_s"], cpu_s=account["cpu_s"], peak_rss_mib=account["max_RSS_MiB"],
                         memory_scope="worker_process_high_water", cpu_count=1, cpu_ids_json=json.dumps([job["cpu"]]),
                         native_threads_per_worker=1, routing_checks=account["routing_checks"],
                         route_pool_size=account["route_pool_size"])]
    supervisor_paths = sorted(trial_dir.glob("executions/*/RESOURCES.json"))
    seen_success = False
    for path in supervisor_paths:
        res, sup = load_record(path, "supervisor_attempt", "supervision_parent_plus_guard_and_workers")
        chosen = res["run_id"] == run_id
        seen_success |= chosen
        output.append(sup | dict(selected=int(chosen), status="adopted_attempt" if chosen else "other_attempt",
                                 status_detail=res["reason"], wall_s=res["wall_s"], parent_cpu_s=res["parent_CPU_s"],
                                 child_cpu_s=res["all_child_CPU_s"], cpu_s=Decimal(str(res["parent_CPU_s"])) +
                                 Decimal(str(res["all_child_CPU_s"])), peak_rss_mib=res["sampled_tree_RSS_MiB"],
                                 memory_scope="sampled_simultaneous_tree", origin=res["run_id"]))
    require(seen_success, "OR selected supervision record not found")

    science, source = load_record(work / "RESULT.json", "cp_stage", "cp_stage_terminal_solution")
    cp_candidate_path = work / "CP_CANDIDATE.json"
    cp_candidate, candidate_row = load_record(cp_candidate_path, "cp_completed_candidate", "common_physical_evaluation")
    winner = min((base, cp_candidate), key=lambda p: model.candidate_key(p, base, initial=p is base))
    require(winner == plan, "OR selected candidate differs from registered ranking")
    output.append(candidate_row | plan_quality(cp_candidate) | {"selected": int(winner is cp_candidate)})
    require(len(science["cp"]["stages"]) == len(account["cp_stages"]), "OR CP stage accounting")
    for stage, counters in zip(science["cp"]["stages"], account["cp_stages"]):
        require(stage["status"] == counters["status"], "OR CP stage status")
        metrics = stage.get("candidate_metrics") or {}
        output.append(source | dict(iteration=stage["stage"] + 1, status=stage["status"],
                                    cp_callbacks=counters["callbacks"], cp_conflicts=counters["conflicts"],
                                    cp_internal_branches=counters["internal_branches"],
                                    objective_exact_integer=stage.get("objective_exact_integer"),
                                    distance_km_exact=metrics.get("D_exact"), waiting_min_exact=metrics.get("W_exact"),
                                    calls_s_json=json.dumps(stage["group_calls_s"]) if "group_calls_s" in stage else None))
    routing = science["routing"]
    if routing["native_solution_found"]:
        # OR Routing's arc cost is measured in integer tenths of a metre.
        distance = sum(round(float(problem.od.distance_m[a, b]) * 10)
                       for route in routing["generated_slots"] if route
                       for a, b in zip([0, *route], [*route, 0]))
        output.append(source | dict(record_type="routing_endpoint", scope="routing_distance_objective_only",
                                    distance_km_exact=Fraction(distance, 10000), status=routing["native_status"]))
    return output


def q_resources(plan, trial_dir, receipt, case, observed, depth_rows, depth_sha, base, model):
    totals = Counter()
    branch_times, branch_plans, assigned_cpus, output = [], [], [], []
    for branch in range(4):
        folder = trial_dir / f"branch_{branch}"
        result, source = load_record(folder / "RESULT.json", "branch", "branch_route_and_completion",
                                     branch=branch, selected=int(receipt["branch"] == branch))
        require((result["status"], result["branch"], result["seed"], result["depth"], result["local_order_size"]) ==
                ("PASS", branch, case["branch_seeds"][branch], 2, 12), "Q branch identity")
        checked(folder / "plan.json", result["plan_sha256"])
        branch_plan = read(folder / "plan.json")
        branch_plans.append(branch_plan)
        assigned_cpus.append(result["worker_cpu"])
        branch_times.append((result["cpu_s"], result["wall_s"]))
        route, completion = result["route_generation"], result["completion"]
        require(len(route["history"]) == route["local_calls"] == 10 and
                len(completion["candidates"]) == completion["completion_attempts"], "Q history or attempt count")
        branch_row = source | plan_quality(branch_plan) | dict(
            wall_s=result["wall_s"], cpu_s=result["cpu_s"], cpu_count=1,
            cpu_ids_json=json.dumps([result["worker_cpu"]]), native_threads_per_worker=1,
            qaoa_p=2, status=result["status"], physical_evaluation_count=completion["completion_attempts"])
        output.append(branch_row)
        output.append(source | dict(record_type="branch_phase", scope="route_generation_wall",
                                    wall_s=route["wall_s"]))
        output.append(source | dict(record_type="branch_phase", scope="physical_completion_wall",
                                    wall_s=completion["completion_wall_s"]))

        branch_totals = Counter()
        previous_hash = route["initial_route_hash"]
        for step in route["history"]:
            iteration = step["iteration"] + 1
            require(step["input_route_hash"] == previous_hash, "Q route transition")
            require(step["selected_index"] == min(range(len(step["candidate_routes"])),
                    key=lambda i: step["candidate_routes"][i]["distance_tenths_m"]), "Q distance candidate rank")
            for i, candidate in enumerate(step["candidate_routes"]):
                selected = i == step["selected_index"]
                output.append(source | dict(record_type="distance_route_candidate", scope="routing_distance_objective_only",
                                            iteration=iteration, candidate_index=i + 1, selected=int(selected),
                                            origin=candidate["origin"], route_hash=candidate["route_hash"],
                                            distance_km_exact=Fraction(candidate["distance_tenths_m"], 10000)))
                if selected:
                    previous_hash = candidate["route_hash"]
            require(previous_hash == step["selected_route_hash"], "Q selected route hash")

            local = folder / f"iteration_{iteration - 1:04d}/local_000/solver/RESULT.json"
            solution, local_row = load_record(local, "local_quantum_call", "whole_local_solver",
                                              branch=branch, iteration=iteration, selected=None)
            depth = depth_rows[trial_dir.name, branch, iteration]
            require(Path(depth["record_path"]) == local.relative_to(ROOT) and
                    (depth["sdk_structure_hash"], int(depth["sdk_qubits"]), int(depth["qaoa_p"])) ==
                    (solution["sdk_structure_hash"], solution["sdk_qubits"], solution["p"]), "Q gate depth provenance")
            training, final = solution["training_shots_actual"], solution["final_shots_actual"]
            evaluations = solution["training_evaluations"]
            require(solution["status"] == "COMPLETE" and solution["cached_evaluations_reused"] == 0 and
                    training == evaluations * 1000 and final == 10000 and
                    solution["total_shots_actual"] == training + final and
                    len(step["local_calls"]) == 1 and step["local_calls"][0]["case_hash"] == solution["problem_hash"] and
                    step["local_calls"][0]["shots"] == training + final and
                    step["local_calls"][0]["training_evaluations"] == evaluations, "Q local shots or identity")
            counts = dict(local_call_count=1, evaluations=evaluations, circuit_executions=evaluations + 1,
                          training_shots=training, final_shots=final, total_shots=training + final)
            branch_totals.update(counts)
            output.append(local_row | counts | dict(
                depth_source_path=source_name(DEPTHS), depth_source_sha256=depth_sha, status=solution["status"],
                wall_s=solution["wall_s"], cpu_s=solution["CPU_s"], peak_rss_mib=solution["RSS_highwater_MiB"],
                memory_scope="worker_lifetime_high_water_at_local_end", qaoa_p=solution["p"],
                sdk_qubits=solution["sdk_qubits"], sdk_gate_depth_unmeasured=int(depth["sdk_depth_unmeasured"]),
                sdk_structure_hash=solution["sdk_structure_hash"], local_objective=solution["optimizer_fun"]))

        require(previous_hash == route["returned_route_hash"] and
                branch_totals["total_shots"] == route["shots"] and
                branch_totals["evaluations"] == route["training_evaluations"], "Q branch shots and route totals")
        totals.update(branch_totals)
        totals["physical_evaluation_count"] += completion["completion_attempts"]
        branch_row.update(branch_totals)
        for i, candidate in enumerate(completion["candidates"], 1):
            output.append(source | dict(record_type="physical_candidate", scope="postrouting_reception_evaluation",
                                        candidate_index=i, selected=int(candidate["adopted"]) if "adopted" in candidate else None,
                                        status=candidate["status"], origin=candidate["kind"], calls_s_json=json.dumps(candidate["calls"]),
                                        route_hash=candidate["route_hash"], candidate_physical_hash=candidate.get("physical_hash"),
                                        distance_km_exact=candidate.get("D_exact"), waiting_min_exact=candidate.get("W_exact"),
                                        status_detail=candidate.get("reason")))

    best = min(range(4), key=lambda b: model.candidate_key(branch_plans[b], base, branch_id=b))
    require(best == receipt["branch"] and branch_plans[best] == plan and plan["physical_hash"] == receipt["physical_hash"]
            and (Fraction(plan["D_exact"]), Fraction(plan["W_exact"])) ==
            (Fraction(receipt["D_exact"]), Fraction(receipt["W_exact"])), "Q selected branch ranking")
    require(len(set(assigned_cpus)) == 4 and totals["total_shots"] == receipt["shots"] == int(observed["shots"]) and
            totals["local_call_count"] == int(observed["local_calls"]) and
            totals["physical_evaluation_count"] == receipt["physical_attempts"] == int(observed["completion_attempts"]),
            "Q trial allocation or count totals")
    # Match the formal Python 3.12 branch sum without changing stored observations.
    require(fsum(cpu for cpu, _ in branch_times) == receipt["cpu_s"] and
            max(wall for _, wall in branch_times) == receipt["max_branch_wall_s"], "Q trial wall or CPU totals")
    _, outer = load_record(trial_dir / "TRIAL.json", "outer_branches", "sum_four_branch_cpu_and_max_branch_wall")
    return [outer | dict(cpu_s=receipt["cpu_s"], wall_s=receipt["max_branch_wall_s"], cpu_count=4,
                         cpu_ids_json=json.dumps(assigned_cpus), native_threads_per_worker=1) | totals, *output]


def write_json(path, value):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, indent=2, ensure_ascii=False)
        stream.write("\n")


def write_text(path, content):
    with path.open("x", encoding="utf-8") as stream:
        stream.write(content)


def write_dictionary(directory):
    sections = """
## 共通の識別・時刻

- `method, scale, trial_id, plan_sha256` が正式採択計画の結合キー。番号は系列内だけで使う。`problem_hash, od_hash` は凍結問題と有向ODの識別子。対象メソッドの内部ID、元計画・受領書のパスとSHA-256はマニフェストと試行表に収録した。
- 時刻の `_s` は当日00:00起点の整数秒。時間差・作業時間の `_s` は秒。原時刻と正式記録の距離は丸めずに保存した。`_exact` は `整数` または `分子/分母`。距離は km、資源表の `waiting_min_exact` は分、比率は0〜1。CPUの `_s` は積算CPU秒。`peak_rss_mib` は MiB。
- CSVはUTF-8。空欄は未定義、未保存、適用外のいずれか。区別は表と行種別の定義を参照。フラグは1/0。配完判定は固定計画上の予測。

## 配送員、配送便、配送先

- `driver_metrics` は試行×全配置車両。1車両を1モデル配送員とする。未稼働車両の件数・距離・稼働作業量は0、受付・休憩・最終配送・帰着・業務終了・拘束および受付前とその他の時間は空欄。
- `trip_metrics` は車両と便番号の組が試行内で一意。距離は凍結ODの距離の厳密和。運転は出庫から最初の配送先、配送先間、最終配送先から拠点までの各有向OD区間秒を区間ごとに切り上げて合計した値。荷待ちは受付から積込開始、積込は開始から終了、サービスは作業開始から終了の和。便内休憩は当該便に割り当てられたもの。
- `activity_s` は運転、積込、配送先サービス、荷待ちの和。拘束の終端 `business_end_s` は最終帰着と休憩終了の遅い方。第1便受付起点の拘束は活動＋休憩＋その他。8:00起点はさらに受付前を含む。その他時間は帰着後に拠点休憩を取る配送員について、帰着から休憩開始まで。受付前とその他はモデル上の経過時間。
- `delivery_metrics` は試行×凍結配送先ID。訪問順は便ごとに1始まり、積載個数は入力需要を結合した。配送完了は `service_end_s`。到着時に休憩を取れば当該配送先の作業開始を繰り下げ、作業終了後の休憩では当該配送先の完了時刻を保持する。
- Q-v7の配完比較は規模別のOR-v1共通物理計画と同じ `stop_id` を照合。照合に使った代表記録は、規模内の物理ハッシュ・全配送先完了時刻が一致したOR-v1の最小試行番号。Qの各訪問行に参照ID・計画SHA・参照時刻を保存。`delta_complete_s` はQ−OR。負が `early`、正が `late`、0が `equal`。試行の割合は照合した配送先数を分母とする。OR側の差分列は空欄。

## 拠点とイベント

- `berth_metrics` は試行×全配置バース。8:00〜20:00の43,200秒をバース1基の分母とし、未使用でも1行を持つ。試行利用率は占有秒の総和÷全配置バースの利用可能秒。占有区間は `activity_events` の `loading` 行（`berth_id, start_s, end_s`）で特定する。
- `activity_events` のすべての区間は `[start_s, end_s)`。0秒の区間は出力しない。車両の時系列は `pre_reception`、`berth_wait`、`loading`、`driving`、`delivery_service`、`break`、`other_after_return`。待機行のバースIDは後に割り当てられた設備。待機中の占有を表さない。`driving` の復路は配送先IDと訪問順の欄が空欄で、区間の両端IDに記録する。
- `facility_state` は8:00〜20:00の各区間の `concurrent_berth_count` と `waiting_vehicle_count`。イベントが同時刻なら増減を合算し、その時刻から次の時刻までの状態を記録する。区間には件数0の時間も含む。最大値と、最終積込終了・最終配送完了・最終帰着・全稼働車両の業務終了は試行表に格納した。

## 試行と集計階層

- `trial_metrics` の業務量は全稼働便の合計。 `configured_vehicle_count` と `active_vehicle_count` の両方を保存した。
- `active_driver_activity_*` は**その試行内の稼働配送員間**の指標。平均と標本分散は厳密値、最大は整数秒。標本SDは厳密分散の平方根を40有効桁で数値化し、稼働数2未満は空欄。外側試行間のばらつきは、方式・規模ごとに試行単位の値から別に計算する。配送員、配送先、枝、回路評価を外側試行の標本数に加えない。
- OR-v1で `is_or_scale_reference=1` の行が配送先比較に使った代表記録。OR-v1の同じ規模の全30試行を出力して資源や来歴を保存し、比較の参照計画は規模ごとに1件とした。

## 既存の計算資源

各行の `source_path, source_sha256` が観測や候補の出典。主キーの `plan_sha256` は同じ外側試行の採択計画を指す。候補自体のIDは `route_hash` または `candidate_physical_hash`。枝IDは0始まり、反復と候補順序は1始まり。行種別を混ぜてCPU秒・shotsを二重集計しない。

| `record_type` | 定義 |
|---|---|
| `worker`（OR） | Routing＋CP-SATを含む正式ワーカーの計時・CPU・プロセスRSS高水位・Routingカウント |
| `supervisor_attempt`（OR） | 監督処理のwall、親CPUとguard・workerの子CPU、その和、同時サンプルの木RSS最大。 `selected=1` は公開ポインタの採択試行。ワーカーCPUをこの親子和に重ねない |
| `routing_endpoint`（OR） | 保存された終端経路列のRouting距離目的。登録コードと同様、OD区間を0.1 m単位へ丸めた整数目的の変換値。物理完成のDは別行 |
| `cp_stage`／`cp_completed_candidate`（OR） | CP各段階で保存された終端品質とコールバック数・競合数等、および共通物理評価後の候補。採択と固定B保持の判断は完成候補の `selected` |
| `outer_branches`（Q） | 全4枝のCPU和、最長枝wall、割当CPU4件、局所呼出し・回路・shotsの全枝合計。親処理を含む外側wallと区別する |
| `branch`／`branch_phase`（Q） | 枝全体のwall/CPUと枝内最終計画、または距離探索／物理完成の保存wall。枝の `selected` は外側の最終採択枝 |
| `local_quantum_call`（Q） | 局所求解全体のwall/CPU、終了時点でのプロセス寿命高水位RSS、評価実行数・回路数・shots・層数・量子ビット数・最終局所目的値・測定前論理ゲート深さ。深さは保存角度から作成した既存SDK深さ台帳の値を構造ハッシュで照合 |
| `distance_route_candidate`（Q） | 距離段階の候補列と0.1 m整数目的からの距離。選択はその反復内。受付が未定義のためWは空欄 |
| `physical_candidate`（Q） | 後段の受付評価順、呼出し時刻列、可否、可行時のD/Wと採用時点のフラグ。`selected=1` はその評価での暫定最良更新。候補単位のCPUやwallは空欄 |

ORの量子欄は適用外。Qの `local_quantum_call` の回路数は実際のCOBYLA目的評価数＋最終抽出1件。shotsは最適化と最終抽出を別掲。保存済みのシミュレーション量を示す。回路層数 `qaoa_p` と、監査済みの測定前SDK論理ゲート深さを別列にする。 `resource_measurement_gaps.csv` の不足値を推定で補間していない。

## 目録・来歴

`data_inventory.csv` は各データCSVについての行数（全行と互いに分かれた行種別）、元データ、抽出・算出方法、試行キーの欄を記載した。 `experiment_manifest.json` は入力の識別・ハッシュ、実行版、公開ポインタ・受領書・元計画の台帳、出力CSV／辞書／検証レポートのハッシュを含む。
"""
    lines = ["# データ辞書", "", sections.strip(), "", "## CSV列一覧", ""]
    for name, fields in SCHEMA.items():
        lines.extend([f"- `{name}.csv` — " + "、".join(f"`{field}`" for field in fields.split())])
    write_text(directory / "data_dictionary.md", "\n".join(lines) + "\n")


def write_inventory(directory, counts):
    source = {
        "trial_metrics": ("正式採択計画・固定input/OD", "共通評価再検算と便・配送員・バースからの集計"),
        "driver_metrics": ("正式採択計画のtrips/breaksと固定の配置車両", "便の車両別集計と時刻差"),
        "trip_metrics": ("正式採択計画のtrips、固定のinput/OD", "保存時刻とOD有向区間で再構成"),
        "delivery_metrics": ("正式採択計画のvisits、固定のstops", "採択便の訪問行を展開し固定需要を結合"),
        "berth_metrics": ("正式採択計画の積込区間、固定のberths", "8:00〜20:00の全配置バースを集計"),
        "activity_events": ("採択計画の受付・訪問・積込・帰着・休憩と固定OD", "半開区間を作成し拠点状態を算出"),
        "computational_resources": ("ORの正式会計と監督記録、Qの正式枝・局所・深さ台帳", "記録の計時境界と候補順序を維持"),
    }
    with ExitStack() as stack:
        writer = csv_writer(stack, directory, "data_inventory",
                            "file method record_type row_count source extraction trace_fields")
        for (file, method, kind), count in sorted(counts.items()):
            origin, extraction = source[file]
            writer.writerow(dict(file=f"{file}.csv", method=method, record_type=kind, row_count=count,
                                 source=origin, extraction=extraction, trace_fields=KEY))
        writer.writerow(dict(file="resource_measurement_gaps.csv", method="both", record_type="all",
                             row_count=len(GAPS), source="正式保存範囲と監査報告書", extraction="取得不能な計測境界の整理",
                             trace_fields="method metric"))


def write_reports(directory, counts, accepted, errors, q_counts):
    pass_count = len(accepted)
    passed = not errors
    status = "PASS" if passed else "FAIL"
    failure_lines = ["不一致なし。"] if passed else [
        f"- {e['method']} {e['scale']} {e['trial_id']} — {e['error']}" for e in errors]
    validation = [
        "# 検証結果", "", f"**{status}**。正式採択計画との照合 {pass_count}/180件。", "",
        "## 照合内容", "",
        "- ORは方式完了台帳、公開ポインタ、公開封印と元計画のSHAを照合。Qは指定系列の正式観測表・採択受領書・採択枝・元計画のSHA、4枝からの採択を照合。",
        "- 両方式の入力指紋、問題・OD・固定Bのハッシュ、凍結ミラーと継承コードを検証。同じ保存経路・受付を固定ミラーの共通評価に入力して全フィールドを照合。",
        "- 独立のOD構築・FCFSイベント再生で訪問時刻、容量、受付、バース割当、帰着、厳密D/W、休憩位置と休憩窓、活動上限を照合。",
        "- 配送先IDの一意性と完全被覆、配送先→便→車両→試行の荷物数、便→車両→試行の厳密距離と待機秒を照合。配送完了時刻は作業終了と一致。",
        "- 配送員の活動と4構成、便内休憩の扱い、両起点の拘束と時間内訳、8:00から業務終了までのイベントの重複・空白を照合。",
        "- 拠点の占有の重複、同時利用の容量上限、占有数・待機数の時間積分と占有秒・正式待機秒の一致を照合。",
        "- 規模ごとのOR-v1共通参照の物理ハッシュと配完時刻、Q-v7の参照との配送先ID被覆、Q-v7の全枝・局所・外側試行の実評価・shots集計とSDK深さ台帳の構造ハッシュを検証。",
        "", "## 対象件数", "",
        "| 方式 | 規模 | 照合した試行数 | 物理ハッシュの異なり数 |",
        "|---|---|---:|---:|",
    ]
    for method in ("OR-v1", "Q-v7"):
        for scale in SCALES:
            group = [r for r in accepted if r["method"] == method and r["scale"] == scale]
            validation.append(f"| {method} | {scale} | {len(group)} | {len({r['physical_hash'] for r in group})} |")
    validation.extend(["", f"Q-v7の局所呼出し {q_counts['local_call_count']:,}件、回路評価 "
                       f"{q_counts['circuit_executions']:,}回、最適化shots {q_counts['training_shots']:,}、"
                       f"最終抽出shots {q_counts['final_shots']:,}。", "",
                       "## 不一致と影響範囲", "", *failure_lines, "",
                       "枝CPUの照合には補償付きの加算を使う。Python 3.11の逐次加算では、正式実行のPython 3.12で保存した合計と21件で末尾桁に差が出た。"
                       "最終照合は `math.fsum` で全件の合計を確認し、保存されている枝と試行のCPU秒をその精度で出力した。", ""])
    write_text(directory / "validation_report.md", "\n".join(validation))

    limitations = {
        "trial_metrics": "外側試行を比較単位とし、方式間の試行番号対応は使わない。",
        "driver_metrics": "実運用の給与・疲労・自由時間は別途検証。",
        "trip_metrics": "モデル上の荷物個数。重量・容積の実測は対象外。",
        "delivery_metrics": "計画上の作業終了。受取希望・実配完・満足度は別途検証。",
        "berth_metrics": "共通12時間窓。施設の実績値は別途検証。",
        "activity_events": "施設の待機・占有は半開区間。待機・休憩などは計画上の時間。",
        "computational_resources": "候補記録も含む。共通境界のwall・CPU・RSSとQの模擬／古典分離は要追加計測。",
    }
    report = [
        "# OR-v1・Q-v7の正式採択計画の詳細データ", "",
        f"**{status}**。方法1により正式採択計画を事後評価し、{pass_count}件の詳細データを取得した。", "",
        "| データ項目 | OR-v1の取得件数 | Q-v7の取得件数 | 検証結果 | 保存先 | 残存課題 |",
        "|---|---:|---:|---|---|---|",
    ]
    for f, label in LABELS.items():
        report.append(f"| {label} | {counts[f, 'OR-v1', 'all']:,} | {counts[f, 'Q-v7', 'all']:,} | "
                      f"{status} | [{f}.csv]({f}.csv) | {limitations[f]} |")
    report.extend([
        "", "## 表1〜3・図1への利用可能性", "",
        "| 用途 | 判定 | 充足範囲 |",
        "|---|---|---|",
        f"| 表1 配送員の業務時間・負荷 | {'充足' if passed else '要再検証'} | 活動の平均・最大・SD、時間内訳と両起点のモデル拘束。配置・稼働の両分母を明示可能。 |",
        f"| 表2 配送サービス水準 | {'充足' if passed else '要再検証'} | 同じ配送先IDでのモデル配完時刻・早期化／後期化／同時割合と完了率。実際の指定時刻・再配達のデータは別途必要。 |",
        "| 表3 主体間の利害 | モデル上の物理量は充足、実際の利害は検証が必要 | 配送員・配送先・拠点の指標変化と負担の移動を照合できる。給与・疲労・自由時間・満足度の評価には現場データが必要。 |",
        "| 図1 主体間の利害関係 | モデル上の関連の記述に充足 | 同じ計画から出る受付・待機・活動・配完・バースの関係を示すデータ。主体の価値判断や因果効果は形態IIIで検証する。 |",
        "", "## 追加計測", "",
        "共通の親子計時とRSS、ORのRouting／CPの排他CPU、QのMPS／模擬測定と古典側の処理内訳、候補時点の計時が不足する。"
        "各不足の目的と計測点は [resource_measurement_gaps.csv](resource_measurement_gaps.csv) に整理した。",
        "",
        "業務評価用の追加最適化は不要。資源の追加計測は各規模・各方式の登録済み1シードを用い、未計測版と計測版を同一条件で各1回比較する範囲から始める。"
        "Q-v7では毎回全4枝を対象にし、候補列・乱数来歴・停止理由・shots・採択計画・D/Wに加え、測定の欠測と計測負荷を照合する。"
        "Q-v7の既存S2工程計測3件は別の補足系列として扱う。全規模の資源分布や実機値が要る場合は別登録が必要。",
        "",
        "## 再生成と来歴", "",
        "リポジトリルートで、存在しない新規出力先を指定する。",
        "",
        "```bash",
        "env -u LD_LIBRARY_PATH -u LD_PRELOAD OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 .envs/classical/bin/python -I -B scripts/extract_or_v1_q_v7_details.py --output output/iterative_d3/or_v1_q_v7_details_recheck",
        "```",
        "",
        "実行版・入力・受領書・採択計画は [experiment_manifest.json](experiment_manifest.json)、列・単位は [data_dictionary.md](data_dictionary.md)、"
        "検証の詳細は [validation_report.md](validation_report.md)、出典と粒度別件数は [data_inventory.csv](data_inventory.csv) を参照。",
        "",
    ])
    write_text(directory / "REPORT.md", "\n".join(report))


def materialize(directory):
    original, design, mirror, cases, q_cases, q_obs, official, q_verification, depth_rows = verify_inputs()
    model, independent, recheck, decode_routes, load_problem, load_policy = load_evaluator(mirror)
    duty = load_policy() | {"loading_s": original["grouped_conditions"]["loading_s"]}
    depths_sha = digest(DEPTHS)
    problems, bases, registered = {}, {}, {}
    for scale in SCALES:
        first = cases[scale, 0]
        problem = load_problem(first["input"], original["configuration"]["rest_options"])
        problems[scale] = problem
        design_input = design["scale_inputs"][scale]
        require((problem.fingerprint, problem.od.fingerprint) == (first["problem_hash"], first["od_hash"]) ==
                (design_input["problem_hash"], design_input["od_hash"]), f"input fingerprint: {scale}")
        initial_path = OR / scale / "B/plan.json"
        checked(initial_path, first["initial_plan_sha256"])
        require(design_input["initial_sha256"] == first["initial_plan_sha256"], f"fixed initial digest: {scale}")
        bases[scale] = read(initial_path)
        require(bases[scale]["physical_hash"] == design_input["physical_hash"], f"fixed initial identity: {scale}")
        input_dir = Path(first["input"])
        registered[scale] = dict(input_path=source_name(input_dir), problem_hash=problem.fingerprint,
                                 od_hash=problem.od.fingerprint, fixed_initial_path=source_name(initial_path),
                                 fixed_initial_sha256=first["initial_plan_sha256"],
                                 files={source_name(Path(p)): v for p, v in original["input_hashes"].items()
                                        if Path(p).is_relative_to(input_dir)})

    counts, q_counts, accepted, errors = Counter(), Counter(), [], []
    references, reference_hashes = {}, {}
    with ExitStack() as stack:
        writers = {name: csv_writer(stack, directory, name, fields) for name, fields in SCHEMA.items()}
        for method in ("OR-v1", "Q-v7"):
            for scale, ordinal in ROSTER:
                problem, base, case = problems[scale], bases[scale], cases[scale, ordinal]
                trial_id = case["trial_id"] if method == "OR-v1" else f"{scale}_T{ordinal:03d}"
                try:
                    if method == "OR-v1":
                        plan_path, receipt_path, origin_dir, run_id, plan_sha = select_or(case, official)
                        plan = read(plan_path)
                        resources = or_resources(plan, plan_path, origin_dir, run_id, base, model, problem)
                        receipt = None
                        reference = None
                    else:
                        observed, q_case = q_obs[scale, ordinal], q_cases[scale, ordinal]
                        plan_path, receipt_path, origin_dir, receipt, plan_sha = select_q(q_case, observed)
                        plan = read(plan_path)
                        resources = q_resources(plan, origin_dir, receipt, q_case, observed, depth_rows, depths_sha, base, model)
                        reference = references[scale]
                    require((plan["base_problem_hash"], plan["od_hash"]) == (problem.fingerprint, problem.od.fingerprint),
                            "saved input fingerprint")
                    regenerated = model.evaluate(problem, decode_routes(plan["routes"]), plan["calls_s"], duty)
                    changed = sorted(k for k in (plan.keys() | regenerated.keys()) if plan.get(k) != regenerated.get(k))
                    require(not changed, f"deterministic replay mismatch: {changed}")
                    jobs = independent(problem, plan)
                    recheck(plan, jobs, {b.berth_id: (b.opening_s, b.closing_s) for b in problem.berths}, duty,
                            problem.rest_options, problem.depot.depot_id)
                    data = extract_business(plan, problem, jobs, duty, reference)
                    primary = data["trial_metrics"][0]
                    is_ref = method == "OR-v1" and ordinal == 0
                    if method == "OR-v1":
                        comparison_clock = {row["stop_id"]: row["delivery_complete_s"] for row in data["delivery_metrics"]}
                        if is_ref:
                            references[scale] = (trial_id, plan_sha, comparison_clock)
                            reference_hashes[scale] = plan["physical_hash"]
                        else:
                            require(plan["physical_hash"] == reference_hashes[scale] and
                                    comparison_clock == references[scale][2], "OR-v1 nonidentical scale reference")
                    primary.update(outer_index=ordinal, physical_hash=plan["physical_hash"], plan_path=source_name(plan_path),
                                   receipt_path=source_name(receipt_path), receipt_sha256=digest(receipt_path),
                                   selected_branch=receipt["branch"] if receipt else None, is_or_scale_reference=int(is_ref))
                    identity = dict(method=method, scale=scale, trial_id=trial_id, plan_sha256=plan_sha,
                                    problem_hash=problem.fingerprint, od_hash=problem.od.fingerprint)
                    resource_by_type = Counter(row["record_type"] for row in resources)
                    if method == "Q-v7":
                        q_counts.update({k: resources[0][k] for k in (
                            "local_call_count", "circuit_executions", "training_shots", "final_shots", "total_shots",
                            "physical_evaluation_count")})
                    accepted.append(identity | {k: primary[k] for k in (
                        "outer_index", "physical_hash", "plan_path", "receipt_path", "receipt_sha256", "selected_branch",
                        "is_or_scale_reference")} | {
                            "registered_method": OR_METHOD if method == "OR-v1" else Q_METHOD,
                            "publication_pointer": source_name(origin_dir / "C_PUBLICATION.json")
                            if method == "OR-v1" else None})
                    data["computational_resources"] = resources
                except (OSError, ValueError, KeyError, TypeError, ArithmeticError) as error:
                    errors.append(dict(method=method, scale=scale, trial_id=trial_id, error=str(error)))
                    continue
                for name, detail in data.items():
                    writers[name].writerows(identity | row for row in detail)
                    counts[name, method, "all"] += len(detail)
                for kind, count in resource_by_type.items():
                    counts["computational_resources", method, kind] += count
                for kind, count in Counter(row["event_type"] for row in data["activity_events"]).items():
                    counts["activity_events", method, kind] += count
                del data, regenerated, jobs, plan
            print(f"{method}: {sum(row['method'] == method for row in accepted)}/90 plans validated", flush=True)
        gaps = csv_writer(stack, directory, "resource_measurement_gaps",
                          "method metric purpose implementation_change existing_evidence minimum_validation")
        minimum = "各規模・方式で登録済み1シード。未計測版と計測版を同条件で対照。Qは各4枝"
        for method, metric, purpose, change, evidence in GAPS:
            gaps.writerow(dict(method=method, metric=metric, purpose=purpose, implementation_change=change,
                               existing_evidence=evidence, minimum_validation=minimum if not metric.startswith("qpu_")
                               else "保存回路の対象機変換を先行し、実機計測は別条件で登録"))

    if len(accepted) != 180 or (q_counts["local_call_count"], q_counts["total_shots"]) != (
            q_verification["fresh_local_calls"], q_verification["shots"]):
        errors.append(dict(method="overall", scale="all", trial_id="all", error="formal coverage or Q resource totals"))
    write_dictionary(directory)
    write_inventory(directory, counts)
    write_reports(directory, counts, accepted, errors, q_counts)
    artifact_hashes = {path.name: digest(path) for path in sorted(directory.iterdir())}
    records = [OR / "MANIFEST.json", OR / "method_execution/C_Idual/COMPLETE.json", OR / "MIRROR_BINDING.json",
               OR / "EXECUTION_SETTINGS.json", OR / "ENVIRONMENT.json", OR / "SEEDS.csv", OR / "EXECUTION_MIRROR.tar.gz",
               Q / "DESIGN.json", Q / "REGISTRATION.json", Q / "VERIFICATION.json", Q / "OBSERVATIONS.csv",
               Q_INHERITED, DEPTHS, Path(__file__), AUDIT]
    write_json(directory / "experiment_manifest.json", dict(
        schema_version="1.0", status="PASS" if not errors else "FAIL", extraction="archived_winners_only",
        trials_expected=180, trials_verified=len(accepted), git_execution_commit=None,
        git_execution_commit_note="正式入口のGitコミットは未確認。OR凍結ミラーとQ設計・継承登録のSHAで同定。",
        implementation_sources=dict(OR_v1=source_name(mirror / "scripts/run_grouped_formal_v3.py"),
                                    Q_v7="scripts/qaoa_postrouting_20261201/formal_v7_common_reception.py",
                                    shared_evaluator=source_name(mirror / "src/kmd_toc/grouped_loading_v2/model.py"),
                                    independent_check=source_name(mirror / "src/kmd_toc/grouped_loading_v2/recheck.py")),
        source_sha256={source_name(p): digest(p) for p in records if p.is_file()}, input_by_scale=registered,
        or_reference_physical_hash_by_scale=reference_hashes, trials=accepted, validation_errors=errors,
        output_sha256=artifact_hashes))
    return not errors


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="New analysis directory")
    output = parser.parse_args().output.resolve()
    require(not output.exists() and not any(output.is_relative_to(p) for p in (OR, Q)),
            "specify a new analysis output outside the formal experiment directories")
    with tempfile.TemporaryDirectory(prefix=f".{output.name}-", dir=output.parent) as staging:
        directory = Path(staging) / "export"
        directory.mkdir()
        passed = materialize(directory)
        require(not output.exists(), f"output already exists: {output}")
        directory.rename(output)
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
