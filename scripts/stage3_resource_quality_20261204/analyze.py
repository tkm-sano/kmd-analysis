"""Read the saved experiments and build the Stage 3 tables without running solvers."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from csv import DictReader, DictWriter
from decimal import Decimal, localcontext
from fractions import Fraction
from hashlib import file_digest
from pathlib import Path
from statistics import median, variance
import json
import math

from report import write_documentation

ROOT = Path(__file__).resolve().parents[2]
GROUP = ROOT / "output/iterative_d3"
OR = GROUP / "formal_J30_grouped_v7_20261126"
Q = GROUP / "qaoa_comparison_v7_common_reception_20261201"
DETAIL = GROUP / "or_v1_q_v7_details_20261203"
PILOT = GROUP / "or_v15_q_v75_resource_pilot_20261203"
STAKE = GROUP / "or_v1_q_v7_stakeholder_analysis_20261203"
SUPP = GROUP / "economic_supplementary_experiments_20261202_v1"
OUT = GROUP / "or_v1_q_v7_resource_quality_20261204"
SCALES = {"S1": (1000, 10, 2), "S2": (2000, 20, 4), "S3": (4000, 40, 8)}
METHODS = ("OR-v1", "Q-v7")
PILOT_NAMES = {"OR": "OR-v1.5", "Q": "QAOA-v7.5"}
F = Fraction
NS = 10**9
CHECKPOINTS = (0, 1, 5, 10)
RECEPTION = ("initial_reception", "routing_with_initial_calls", "routing_with_reception", "additional_reception")
BUSINESS = {
    "D_km": ("総走行距離", "km"),
    "W_min": ("総荷待ち時間", "分"),
    "driving_h": ("総運転時間", "人時"),
    "waiting_h": ("総荷待ち時間", "人時"),
    "activity_h": ("総活動時間", "人時"),
    "pre_h": ("総受付前時間", "人時"),
    "confinement_0800_h": ("総モデル拘束時間（8:00起点）", "人時"),
    "confinement_first_h": ("総モデル拘束時間（第1便受付起点）", "人時"),
    "completion_mean_s": ("平均配送完了時刻", "秒（00:00起点）"),
    "completion_last_s": ("最終配送完了時刻", "秒（00:00起点）"),
    "completion_rate_pct": ("モデル上の配送完了率", "%"),
    "late_pct": ("OR参照より後期化した配送先", "%"),
    "active": ("稼働車両数", "台"),
    "berth_utilization_pct": ("バース利用率", "%"),
    "max_queued": ("最大同時積込待機車両数", "台"),
}
QUALITY = ("D_km", "W_min", "activity_h")
COUNTS = ("local_calls", "optimization_eval", "final_eval", "circuits", "training_shots", "final_shots", "shots")


def check(test, context):
    if not test:
        raise ValueError(str(context))


def rel(path):
    return str(path.relative_to(ROOT))


def sha(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def csv_rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        yield from DictReader(stream)


def group(rows, fields):
    result = defaultdict(list)
    for r in rows:
        result[tuple(r[field] for field in fields)].append(r)
    return result


def trial_key(r):
    return (r["method"], r["scale"], r["trial_id"])


def avg(values):
    values = list(values)
    return sum(values, F(0)) / len(values)


def dec(v):
    with localcontext() as ctx:
        ctx.prec = 40
        return str(Decimal(v.numerator) / Decimal(v.denominator))


def describe(values, include_sd=True):
    values = sorted(values)
    n = len(values)
    sample_variance = variance(values) if n > 1 and include_sd else None
    with localcontext() as ctx:
        ctx.prec = 40
        sd = Decimal(dec(sample_variance)).sqrt() if sample_variance is not None else None
    return dict(n=n, mean=avg(values), sample_sd=sd, median=median(values), minimum=values[0], maximum=values[-1],
                sample_variance_exact=str(sample_variance) if sample_variance is not None else None)


def write_csv(path, rows):
    columns = list(dict.fromkeys(c for r in rows for c in r))
    exact = {c for r in rows for c,v in r.items() if isinstance(v, F)}
    all_columns = [field for c in columns for field in ([c, c + "_exact"] if c in exact else [c])]
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = DictWriter(stream, all_columns, lineterminator="\n")
        writer.writeheader()
        for row in rows:
            rendered = {}
            for name, value in row.items():
                rendered[name] = dec(value) if isinstance(value,F) else value
                if isinstance(value,F):
                    rendered[name+"_exact"] = str(value)
            writer.writerow(rendered)


def provenance_plan(p):
    return dict(plan_sha256=p["plan_sha256"], physical_hash=p["physical_hash"],
                problem_hash=p["problem_hash"], od_hash=p["od_hash"])


def plan_measure(p):
    trips, breaks = p["trips"], p["breaks"]
    activity = sum(t["return_s"]-t["departure_s"]+t["loading_s"]+t["waiting_s"] for t in trips)
    activity -= sum(b["end_s"]-b["start_s"] for b in breaks if b["trip_no"] is not None)
    starts = {t["vehicle_id"]:t["actual_reception_s"] for t in trips if t["trip_no"] == 1}
    ends = dict(starts)
    for v, end in [(t["vehicle_id"],t["return_s"]) for t in trips]+[(b["vehicle_id"],b["end_s"]) for b in breaks]:
        ends[v] = max(ends[v],end)
    service = [v["service_end_s"] for t in trips for v in t["visits"]]
    return dict(D_km=F(p["D_exact"]), W_min=F(p["W_total_s"],60), activity_h=F(activity,3600),
                pre_h=F(sum(t-28800 for t in starts.values()),3600),
                confinement_0800_h=F(sum(t-28800 for t in ends.values()),3600),
                confinement_first_h=F(sum(ends[v]-t for v,t in starts.items()),3600),
                completion_mean_s=avg(service), feasible=p["feasible"])


def formal_ledger(manifest, sources, checks):
    ledgers = {trial_key(t):t for t in manifest["trials"]}
    check(len(ledgers) == 180 and manifest["status"] == "PASS", "formal inventory")
    table = {}
    for row in csv_rows(DETAIL/"trial_metrics.csv"):
        k = trial_key(row)
        check(k not in table, k)
        t = ledgers[k]
        pr = provenance_plan(row)
        check(pr == provenance_plan(t), k)
        scale = row["scale"]
        n, cars, berths = SCALES[scale]
        check(tuple(int(row[x]) for x in ("delivery_stop_count","configured_vehicle_count","configured_berth_count"))
              == (n,cars,berths), k)
        check((pr["problem_hash"],pr["od_hash"]) ==
              tuple(manifest["input_by_scale"][scale][i] for i in ("problem_hash","od_hash")), k)
        pfile,rfile = (ROOT/t[x] for x in ("plan_path","receipt_path"))
        check(sha(pfile) == pr["plan_sha256"] and sha(rfile) == t["receipt_sha256"], k)
        sources[rel(pfile)] = pr["plan_sha256"]
        sources[rel(rfile)] = t["receipt_sha256"]
        rec, plan = load(rfile), load(pfile)
        if k[0] == "OR-v1":
            ptr = ROOT / t["publication_pointer"]
            pointer = load(ptr)
            check(pfile.is_relative_to(OR) and t["registered_method"]=="C_Idual"
                  and pointer["run_id"] == pfile.parents[1].name and rec["files"]["plan.json"] == pr["plan_sha256"]
                  and pointer["publication_sha256"] == t["receipt_sha256"]
                  and rec["identity"]["trial_id"] == k[2], k)
            sources[rel(ptr)] = sha(ptr)
        else:
            check(pfile.is_relative_to(Q) and t["registered_method"]=="D_quantum_common_reception_p2_v7"
                  and rec["status"]=="PASS" and rec["plan_sha256"]==pr["plan_sha256"] and rec["branch_count"] == 4
                  and rec["branch"]==int(row["selected_branch"]) and rec["physical_hash"]==pr["physical_hash"], k)
        check((plan["physical_hash"],plan["base_problem_hash"],plan["od_hash"]) ==
              (pr["physical_hash"],pr["problem_hash"],pr["od_hash"]), k)
        physical = plan_measure(plan)
        check(physical["feasible"] and physical["D_km"]==F(row["distance_km_exact"])
              and physical["W_min"]==F(row["waiting_s"])/60, k)
        for metric, col in (("activity_h","activity_s"),("pre_h","pre_reception_s"),
                            ("confinement_0800_h","confinement_from_0800_s"),("confinement_first_h","confinement_from_reception_s")):
            check(physical[metric]==F(row[col])/3600, (k,metric))
        table[k] = dict(row, **physical, driving_h=F(row["driving_s"])/3600,waiting_h=F(row["waiting_s"])/3600,
                        completion_last_s=F(row["final_delivery_complete_s"]),
                        completion_rate_pct=F(100*int(row["model_completed_count"]),n),
                        late_pct=100*F(row["late_share_exact"] or 0),
                        active=F(row["active_vehicle_count"]), max_queued=F(row["max_waiting_vehicle_count"]),
                        berth_utilization_pct=100*F(row["berth_utilization_exact"]), receipt=rec)
    check(table.keys()==ledgers.keys(), "formal keys")
    for scale in SCALES:
        for method in METHODS:
            series = [r for (m,s,_),r in table.items() if (m,s)==(method,scale)]
            check(sorted(int(r["outer_index"]) for r in series)==list(range(30)), (method,scale))
        hashes = {r["physical_hash"] for (m,s,_),r in table.items() if (m,s)==("OR-v1",scale)}
        check(hashes == {manifest["or_reference_physical_hash_by_scale"][scale]}, scale)
    checks["formal_adopted_plans"] = len(table)
    return table


def detail_checks(formal, checks):
    elapsed_fields = dict(driving="driving_s",loading="loading_s",delivery_service="service_s",berth_wait="waiting_s",
                          pre_reception="pre_reception_s",break_="break_s",other_after_return="other_s")
    duration_totals = defaultdict(Counter)
    stops = defaultdict(set)
    received = defaultdict(Counter)
    record_counts = Counter()
    sum_fields = {
        "driver_metrics": ("parcel_count","delivery_stop_count","trip_count","driving_s","waiting_s","activity_s",
                           "pre_reception_s","confinement_from_0800_s","confinement_from_reception_s"),
        "trip_metrics": ("parcel_count","delivery_stop_count","driving_s","waiting_s","activity_s"),
        "berth_metrics": ("occupied_s","available_s"),
    }
    for name in (*sum_fields, "delivery_metrics", "activity_events"):
        sums = defaultdict(Counter)
        for r in csv_rows(DETAIL/(name+".csv")):
            k = trial_key(r)
            t = formal[k]
            check(r["plan_sha256"] == t["plan_sha256"] and r["problem_hash"]==t["problem_hash"]
                  and r["od_hash"]==t["od_hash"], (name,k))
            record_counts[name] += 1
            c = sums[k]
            c["rows"] += 1
            for col in sum_fields.get(name, ()):
                c[col] += int(r[col] or 0)
            if name in ("driver_metrics","trip_metrics"):
                c["distance"] += F(r["distance_km_exact"] or 0)
                if name == "driver_metrics":
                    c["active"] += int(r["active"])
            if name=="delivery_metrics":
                stop = r["stop_id"]
                check(stop not in stops[k] and r["delivery_complete_s"] == r["service_end_s"]
                      and r["model_completed"]=="1", (k,stop))
                stops[k].add(stop)
                received[k]["time"] += int(r["delivery_complete_s"])
                received[k]["load"] += int(r["parcel_count"])
                received[k][r["completion_comparison"]] += 1
            if name=="activity_events":
                e = r["event_type"]
                if e != "facility_state":
                    check(int(r["end_s"])-int(r["start_s"])==int(r["duration_s"]), (k,e))
                    duration_totals[k][e] += int(r["duration_s"])
                else:
                    c["max_wait"] = max(c["max_wait"],int(r["waiting_vehicle_count"]))
        check(sums.keys()==formal.keys(), name)
        for k,c in sums.items():
            t=formal[k]
            for field in sum_fields.get(name,()):
                target={"trip_count":"active_trip_count","occupied_s":"occupied_berth_s",
                        "available_s":"available_berth_s"}.get(field,field)
                check(c[field]==int(t[target]),(name,k,field))
            if name in ("driver_metrics","trip_metrics"):
                check(c["distance"]==t["D_km"],(name,k))
                check(c["rows"]==int(t["configured_vehicle_count" if name=="driver_metrics" else "active_trip_count"]),k)
            if name=="driver_metrics":
                check(c["active"]==t["active"], k)
            if name=="berth_metrics":
                check(c["rows"]==int(t["configured_berth_count"]),k)
            if name=="delivery_metrics":
                check(c["rows"]==len(stops[k])==int(t["model_completed_count"]) and received[k]["load"]==int(t["parcel_count"])
                      and F(received[k]["time"],c["rows"])==t["completion_mean_s"],k)
                if k[0] == "Q-v7":
                    check(all(received[k][x]==int(t[x+"_count"]) for x in ("early","late","equal")), k)
            if name=="activity_events":
                check(c["max_wait"]==t["max_queued"], k)
                for event,col in elapsed_fields.items():
                    check(duration_totals[k][event.removesuffix("_")]==int(t[col]), (k,event))
    for scale in SCALES:
        ref = next(stops[k] for k in stops if k[:2]==("OR-v1",scale))
        check(all(ids==ref for k,ids in stops.items() if k[1]==scale), (scale,"delivery IDs"))
    checks.update(record_counts)


def pilot_ledger(formal, checks):
    row_by = {}
    for r in csv_rows(PILOT/"trial_resources.csv"):
        code,scale,arm = r["method"],r["scale"],r["arm"]
        mid = (code,scale,arm)
        check(mid not in row_by and r["status"]=="PASS",mid)
        ref = next(t for (m,s,_),t in formal.items() if (m,s,int(t["outer_index"]))==
                   (METHODS[code=="Q"],scale,0))
        check((r["physical_hash"],F(r["D_exact"]),F(r["W_seconds"])/60,F(r["activity_seconds"])/3600)==
              (ref["physical_hash"],ref["D_km"],ref["W_min"],ref["activity_h"]), mid)
        check(int(r["outer_wall_ns"])==int(r["end_ns"])-int(r["receive_ns"]),mid)
        row_by[mid] = r
    reg = list(csv_rows(PILOT/"regression_check.csv"))
    check(len(row_by)==12 and len(reg)==6 and all(r["status"]=="PASS" for r in reg),"pilot regressions")
    overhead = list(csv_rows(PILOT/"measurement_overhead.csv"))
    for r in overhead:
        a,b = [row_by[r["method"],r["scale"],arm] for arm in ("baseline","measured")]
        for resource in ("outer_cpu","outer_wall"):
            check(int(b[resource+"_ns"])-int(a[resource+"_ns"])==int(r[resource+"_delta_ns"]),r["trial_id"])
    stages = group(csv_rows(PILOT/"stage_resources.csv"),("method","scale"))
    for (code,scale), rows in stages.items():
        r = row_by[code,scale,"measured"]
        check(all(0<=int(x["exclusive_cpu_ns"])<=int(x["cpu_ns"]) for x in rows), (code,scale))
        check(sum(int(x["exclusive_cpu_ns"]) for x in rows)+int(r["outside_instrumented_stage_cpu_ns"])==
              int(r["outer_cpu_ns"]), (code,scale))
    proc = group(csv_rows(PILOT/"process_resources.csv"),("method","scale","arm"))
    for k,r in row_by.items():
        check(sum(int(x["cpu_ns"]) for x in proc[k])==int(r["outer_cpu_ns"]), k)
    mem = group(csv_rows(PILOT/"memory_samples.csv"),("method","arm"))
    for (code,scale,arm),r in row_by.items():
        if code=="OR":
            vals = [int(x["rss_bytes"]) for x in mem[code,arm] if x["scale"]==scale and
                    x["scope"]=="OR_parent_plus_guarded_descendants_aggregate" and x["rss_bytes"]]
        else:
            frames = group((x for x in mem[code,arm] if x["trial_id"]==r["trial_id"]),("sample_no",))
            vals = [sum(int(x["rss_bytes"]) for x in v) for v in frames.values() if all(x["rss_bytes"] for x in v)]
        check(max(vals)==int(r["rss_peak_bytes"]),(code,scale,arm,"peak RSS"))
    trace = group(csv_rows(PILOT/"search_trace.csv"),("method","scale"))
    checks.update(pilot_trials=len(row_by), pilot_regression_pairs=len(reg), pilot_stage_spans=sum(map(len,stages.values())),
                  pilot_rss_rows=sum(map(len,mem.values())), pilot_trace_rows=sum(map(len,trace.values())))
    return row_by, stages, trace


def phys_event(r):
    return dict(D_km=F(r["D_exact"]) if r["D_exact"] else None,
                W_min=F(r["W_seconds"])/60 if r["W_seconds"] else None,
                activity_h=F(r["activity_seconds"])/3600 if r["activity_seconds"] else None,
                feasible=True if r["physical_hash"] else False if r["feasible"]=="False" and
                r["stage"]=="reception_evaluation" else None, physical_hash=r["physical_hash"] or None)


def reduced(a,b,metrics=QUALITY):
    return {m+"_reduced":a[m]-b[m] if a.get(m) is not None and b.get(m) is not None else None for m in metrics}


def pilot_trace(trace):
    data=[]
    for (code,scale),rows in trace.items():
        for r in rows:
            physical = phys_event(r)
            source=r | physical
            source["source_method"],source["method"]=code,PILOT_NAMES[code]
            source["series"]="pilot_measured_T000"
            source["physical_feasibility"] = physical["feasible"]
            data.append(source)
    return data


def classical(trace, stages, pilot, out):
    rows, intervals, focus = [], [], []
    for scale in SCALES:
        entries=[]
        raw=trace["OR",scale]
        for event in raw:
            item=dict(scale=scale, trial_id=event["trial_id"], stage=event["stage"],
                      event_order=int(event["observed_event_order"]), cpu_s=F(event["cumulative_process_cpu_ns"])/NS,
                      wall_outer_s=F(event["cumulative_outer_wall_ns"])/NS,
                      wall_worker_s=F(event["cumulative_process_wall_ns"])/NS,
                      routing_objective_km=F(event["D_routing_objective_exact"]) if event["D_routing_objective_exact"] else None,
                      cp_D_km=F(event["cp_D_exact"]) if event["cp_D_exact"] else None,
                      cp_W_min=F(event["cp_W_seconds"])/60 if event["cp_W_seconds"] else None,
                      cp_model_feasible=event["feasible"] if event["stage"]=="cp_sat_stage_end" else event["cp_model_feasible"],
                      objective_stage=event["objective_stage"],
                      search_count=event["search_count"], raw_candidate_id=event["candidate_id"],
                      cpu_scope="OR worker from adapter work entry", **phys_event(event))
            entries.append(item)
        rows += entries
        def difference(a,b,kind):
            dc=b["cpu_s"]-a["cpu_s"]
            reductions=reduced(a,b)
            return dict(scale=scale, trial_id=b["trial_id"], interval_kind=kind, start_stage=a["stage"],
                        end_stage=b["stage"], start_event=a["event_order"], end_event=b["event_order"], added_cpu_s=dc,
                        added_worker_wall_s=b["wall_worker_s"]-a["wall_worker_s"], **reductions,
                        km_per_cpu_s=reductions["D_km_reduced"]/dc if dc and reductions["D_km_reduced"] is not None else None,
                        wait_min_per_cpu_s=reductions["W_min_reduced"]/dc if dc and reductions["W_min_reduced"] is not None else None)
        intervals += [difference(a,b,"adjacent_observations") for a,b in zip(entries,entries[1:])]
        b_start=entries[0]
        common=next(r for r in entries if r["stage"]=="common_evaluation_end")
        final=entries[-1]
        check(b_start["stage"]=="optimization_start" and final["stage"]=="final_selection",scale)
        intervals += [difference(b_start,common,"physical_endpoints"),difference(b_start,final,"physical_endpoints")]
        by_phase=Counter()
        for r in stages["OR",scale]:
            by_phase[r["phase"]] += int(r["exclusive_cpu_ns"])
        total=int(pilot["OR",scale,"measured"]["outer_cpu_ns"])
        routing=sum(v for k,v in by_phase.items() if k.startswith("routing_"))
        cpsat=sum(v for k,v in by_phase.items() if k.startswith("cp_sat_"))
        focus.append(dict(scale=scale,trial_id=final["trial_id"],routing_cpu_s=F(routing,NS),
                          cp_sat_cpu_s=F(cpsat,NS),routing_search_only_cpu_s=F(by_phase["routing_native"],NS),
                          cp_sat_solve_exclusive_cpu_s=F(by_phase["cp_sat_native"],NS),
                          inside_unclassified_cpu_s=F(by_phase["unclassified"],NS),
                          outer_cpu_s=F(total,NS),cp_share_pct=F(100*cpsat,total),routing_share_pct=F(100*routing,total),
                          **reduced(b_start,final)))
    out["table01_classical_resource_quality"]=rows
    out["table01b_classical_intervals"]=intervals
    out["table01c_classical_stage_cpu"]=focus
    return focus


def resource_counts(r):
    return dict(local_calls=int(r["local_call_count"]), optimization_eval=int(r["evaluations"]),
                final_eval=int(r["circuit_executions"])-int(r["evaluations"]),circuits=int(r["circuit_executions"]),
                training_shots=int(r["training_shots"]),final_shots=int(r["final_shots"]),shots=int(r["total_shots"]))


def formal_resource_boundaries(formal, sources, out, statistics, checks):
    records={}
    for r in csv_rows(DETAIL/"computational_resources.csv"):
        valid_or = r["method"]=="OR-v1" and r["record_type"]=="supervisor_attempt" and r["selected"]=="1"
        valid_q = r["method"]=="Q-v7" and r["record_type"]=="outer_branches"
        if not (valid_or or valid_q):
            continue
        k=trial_key(r)
        source=ROOT/r["source_path"]
        check(source.is_relative_to(OR if valid_or else Q) and sha(source)==r["source_sha256"],rel(source))
        sources[rel(source)]=r["source_sha256"]
        check(k not in records and formal[k]["plan_sha256"]==r["plan_sha256"],k)
        record=dict(method=k[0],scale=k[1],trial_id=k[2],source_path=r["source_path"],
                    source_sha256=r["source_sha256"],formal_resource_scope=r["scope"],
                    formal_archived_cpu_s=F(r["cpu_s"]) if r["cpu_s"] else None,
                    formal_archived_wall_s=F(r["wall_s"]) if r["wall_s"] else None,
                    formal_archived_RSS_mib=F(r["peak_rss_mib"]) if r["peak_rss_mib"] else None,
                    formal_archived_RSS_scope=r["memory_scope"],
                    **{x:formal[k][x] for x in QUALITY})
        records[k]=record
    check(records.keys()==formal.keys(),"formal resource boundaries coverage")
    for (method,scale),rows in group(records.values(),("method","scale")).items():
        scope=rows[0]["formal_resource_scope"]
        check(all(r["formal_resource_scope"]==scope for r in rows),(method,scale))
        for metric in ("formal_archived_cpu_s","formal_archived_wall_s","formal_archived_RSS_mib"):
            known=[r[metric] for r in rows if r[metric] is not None]
            if known:
                statistics.append(dict(series="formal_legacy_resource_boundary",method=method,scale=scale,metric=metric,
                                  scope=scope,planned_n=len(rows),**describe(known)))
    out["formal_resource_boundaries"]=list(records.values())
    checks["formal_archive_resource_records"]=len(records)
    return records


def sum_counts(rows):
    return {k:sum(r[k] for r in rows) for k in COUNTS}


def archived_quantum(formal, fixed, trace, sources, out, statistics, checks):
    ledger = defaultdict(dict)
    usage=[]
    for r in csv_rows(DETAIL/"computational_resources.csv"):
        kind=r["record_type"]
        if kind not in ("outer_branches","branch","local_quantum_call","distance_route_candidate"):
            continue
        scale, tid = r["scale"],r["trial_id"]
        check(r["plan_sha256"]==formal["Q-v7",scale,tid]["plan_sha256"],(tid,kind))
        if kind=="distance_route_candidate" and r["selected"]!="1":
            continue
        branch=int(r["branch"]) if r["branch"] else None
        it=int(r["iteration"]) if r["iteration"] else None
        key=(branch,it)
        check(key not in ledger[tid,kind],(tid,kind,key))
        ledger[tid,kind][key]=r
        if kind=="local_quantum_call":
            source=ROOT/r["source_path"]
            check(source.is_relative_to(Q) and sha(source)==r["source_sha256"],rel(source))
            p=load(source)
            count=resource_counts(r)
            check((count["optimization_eval"],count["training_shots"],count["final_shots"],count["shots"])==
                  (p["training_evaluations"],p["training_shots_actual"],p["final_shots_actual"],p["total_shots_actual"]),rel(source))
            check(p["cached_evaluations_reused"]==0 and (p["p"],p["sdk_qubits"])==(2,49)
                  and count["training_shots"]==1000*count["optimization_eval"] and count["final_shots"]==10000
                  and count["final_eval"]==1,rel(source))
            sources[rel(source)]=r["source_sha256"]
            usage.append(dict(scale=scale,trial_id=tid,branch=branch,iteration=it,p=2,local_n=12,logical_qubits=49,
                              logical_depth=int(r["sdk_gate_depth_unmeasured"]),logical_structure_hash=r["sdk_structure_hash"],
                              source_path=r["source_path"],source_sha256=r["source_sha256"], **count))
    q_pilot=group(csv_rows(PILOT/"quantum_resources.csv"),("arm","grain"))
    pilot_local={(r["trial_id"],int(r["branch"]),int(r["iteration"])):r for r in q_pilot["measured","local"]}
    pilot_route={(r["trial_id"], int(r["branch"]), int(r["iteration"]), int(r["candidate_id"])):r
                 for (code,_),rows in trace.items() if code=="Q" for r in rows if r["stage"]=="distance_iteration"}
    pilot_starts={(r["trial_id"],int(r["branch"])):r for (code,_),rows in trace.items() if code=="Q"
                  for r in rows if r["stage"]=="optimization_start"}
    paths=group(usage,("trial_id","branch"))
    qtrace, br_margins, outer_margins, endpoints, branch_receipts = [],[],[],[],{}
    for (method,scale,tid),plan in formal.items():
        if method!="Q-v7":
            continue
        by_branch, maxima = [], []
        for branch in range(4):
            saved=ledger[tid,"branch"][branch,None]
            file=ROOT/saved["source_path"]
            check(file.is_relative_to(Q) and sha(file)==saved["source_sha256"], rel(file))
            sources[rel(file)] = saved["source_sha256"]
            record = load(file)
            branch_receipts[tid,branch] = record
            generation=record["route_generation"]
            check(record["status"]=="PASS" and record["branch"]==branch and len(generation["history"])==10, (tid,branch))
            local=sorted(paths[tid,branch],key=lambda r:r["iteration"])
            check([r["iteration"] for r in local]==list(range(1,11)), (tid,branch))
            totals=Counter()
            checkpoints={}
            prev_hash=generation["initial_route_hash"]
            start_score=generation["history"][0]["input_distance_tenths_m"]
            score=start_score
            maxima.extend(r["logical_depth"] for r in local)
            for i in range(11):
                measured=None
                if i==0 and plan["outer_index"]=="0":
                    measured=pilot_starts[tid,branch]
                if i:
                    history=generation["history"][i-1]
                    chosen=history["candidate_routes"][history["selected_index"]]
                    check((history["iteration"],history["input_route_hash"],history["input_distance_tenths_m"])==
                          (i-1,prev_hash,score),(tid,branch,i))
                    call=local[i-1]
                    [invocation]=history["local_calls"]
                    check((invocation["n"],invocation["p"],invocation["shots"],invocation["training_evaluations"])==
                          (call["local_n"],call["p"],call["shots"],call["optimization_eval"]),(tid,branch,i))
                    totals.update({k:call[k] for k in COUNTS})
                    prev_hash = chosen["route_hash"]
                    score = chosen["distance_tenths_m"]
                    l=ledger[tid,"distance_route_candidate"][branch,i]
                    check(prev_hash==history["selected_route_hash"]==l["route_hash"]
                          and F(score,10000)==F(l["distance_km_exact"]), (tid,branch,i))
                    if plan["outer_index"]=="0":
                        measured=pilot_route[tid,branch,i,history["selected_index"]]
                        measured_call=pilot_local[tid,branch,i]
                        check((F(measured["D_routing_objective_exact"]),measured["route_hash"],
                               int(measured["circuits"]),int(measured["shots"]))==
                              (F(score,10000),prev_hash,totals["circuits"],totals["shots"]),(tid,branch,i))
                        check((measured_call["structure_hash"],int(measured_call["shots"]))==
                              (call["logical_structure_hash"],call["shots"]),(tid,branch,i))
                r=dict(series="formal_Q-v7",scale=scale,trial_id=tid,branch=branch,iteration=i,
                       route_hash=prev_hash, routing_D_km=F(score,10000), base_routing_D_km=F(start_score,10000),
                       route_D_reduced_km=F(start_score-score,10000), final_selected_branch=record["branch"]==plan["receipt"]["branch"],
                       plan_sha256=plan["plan_sha256"], problem_hash=plan["problem_hash"],od_hash=plan["od_hash"],
                       source_path=rel(file),source_sha256=saved["source_sha256"],
                       **{k:totals[k] for k in COUNTS})
                if measured:
                    r.update(pilot_worker_cpu_s=F(measured["cumulative_process_cpu_ns"])/NS,
                             pilot_outer_wall_s=F(measured["cumulative_outer_wall_ns"])/NS,
                             pilot_event_order=int(measured["observed_event_order"]))
                qtrace.append(r)
                if i in CHECKPOINTS:
                    checkpoints[i]=r
            check(prev_hash==generation["returned_route_hash"] and totals==resource_counts(saved), (tid,branch))
            by_branch.append(totals)
            for a,b in zip(CHECKPOINTS,CHECKPOINTS[1:]):
                x,y=checkpoints[a],checkpoints[b]
                dist=x["routing_D_km"]-y["routing_D_km"]
                shots=y["shots"]-x["shots"]
                circuits=y["circuits"]-x["circuits"]
                check(shots>0 and circuits>0 and dist>=0,(tid,branch,a,b))
                br_margins.append(dict(scale=scale,trial_id=tid,branch=branch,interval=f"{a}→{b}",added_shots=shots,
                                       added_circuits=circuits,distance_reduced_km=dist,km_per_million_shots=10**6*dist/shots,
                                       km_per_eval=dist/circuits,zero_gain=(dist==0)))
        total=sum_counts(by_branch)
        r=ledger[tid,"outer_branches"][None,None]
        check(total == resource_counts(r) and total["shots"]==plan["receipt"]["shots"],tid)
        check(sum(branch_receipts[tid,b]["completion"]["completion_attempts"] for b in range(4))==
              plan["receipt"]["physical_attempts"],tid)
        base=fixed[scale]
        d_pct=100*(base["D_km"]-plan["D_km"])/base["D_km"]
        w_pct=100*(base["W_min"]-plan["W_min"])/base["W_min"]
        dual=min(d_pct,w_pct)
        check(math.isclose(float(dual),plan["receipt"]["I_dual_B_pct"],rel_tol=1e-10,abs_tol=1e-12),tid)
        endpoints.append(dict(scale=scale,trial_id=tid,selected_branch=plan["selected_branch"],D_km=plan["D_km"],
                              W_min=plan["W_min"], dual_B_pct=dual, D_reduction_B_pct=d_pct,W_reduction_B_pct=w_pct,
                              logical_depth_max=max(maxima), quantum_branches=4, **total, **provenance_plan(plan)))
    for (scale,tid,interval), rows in group(br_margins,("scale","trial_id","interval")).items():
        check(len(rows)==4, (tid,interval))
        gain=sum(r["distance_reduced_km"] for r in rows)
        shots=sum(r["added_shots"] for r in rows)
        circuits=sum(r["added_circuits"] for r in rows)
        outer_margins.append(dict(scale=scale,trial_id=tid,interval=interval,branches=4,
                                  mean_distance_reduced_km=gain/4,sum_distance_reduced_km=gain,
                                  added_shots=shots,added_circuits=circuits,ratio_sum_km_per_million=10**6*gain/shots,
                                  mean_branch_km_per_million=avg(r["km_per_million_shots"] for r in rows),
                                  ratio_sum_km_per_eval=gain/circuits,zero_gain_branches=sum(r["zero_gain"] for r in rows)))
    marginal=[]
    for (scale,interval),rows in group(outer_margins,("scale","interval")).items():
        check(len(rows)==30, (scale,interval))
        gain = sum(r["sum_distance_reduced_km"] for r in rows)
        shots = sum(r["added_shots"] for r in rows)
        circuits = sum(r["added_circuits"] for r in rows)
        marginal.append(dict(scale=scale,interval=interval,n_outer=len(rows),branches_per_outer=4,
                             mean_added_shots_all4=avg(r["added_shots"] for r in rows),
                             mean_added_circuits_all4=avg(r["added_circuits"] for r in rows),
                             mean_distance_reduced_per_branch_km=avg(r["mean_distance_reduced_km"] for r in rows),
                             mean_sum_distance_reduced_four_branches_km=avg(r["sum_distance_reduced_km"] for r in rows),
                             ratio_pooled_km_per_million=10**6*gain/shots,ratio_pooled_km_per_eval=gain/circuits,
                             mean_outer_ratio_km_per_million=avg(r["ratio_sum_km_per_million"] for r in rows),
                             mean_branch_ratio_km_per_million=avg(r["mean_branch_km_per_million"] for r in rows),
                             no_gain_branches=sum(r["zero_gain_branches"] for r in rows),
                             no_gain_outer=sum(r["sum_distance_reduced_km"]==0 for r in rows)))
        for key in ("added_circuits","added_shots","mean_distance_reduced_km","sum_distance_reduced_km",
                    "ratio_sum_km_per_million","mean_branch_km_per_million","ratio_sum_km_per_eval"):
            statistics.append(dict(series="formal_Q-v7_marginal",scale=scale,interval=interval,metric=key,
                                   **describe(F(r[key]) for r in rows)))
    outer_summary=[]
    for (scale,),rows in group(endpoints,("scale",)).items():
        summary=dict(scale=scale,n_outer=len(rows))
        for key in (*COUNTS,"D_km","W_min","dual_B_pct","D_reduction_B_pct","W_reduction_B_pct","logical_depth_max"):
            stat=describe(F(r[key]) for r in rows)
            statistics.append(dict(series="formal_Q-v7_quantum_endpoint",scale=scale,metric=key,**stat))
            summary[key+"_mean"]=stat["mean"]
            if key in ("circuits","shots","D_km","W_min","dual_B_pct"):
                summary[key+"_sample_sd"]=stat["sample_sd"]
        outer_summary.append(summary)
    out.update(table02_quantum_resource_quality=[r for r in qtrace if r["iteration"] in CHECKPOINTS],
               table02b_quantum_marginal=marginal, table02b_quantum_marginal_outer=outer_margins,
               table02b_quantum_marginal_branch=br_margins,table02c_quantum_formal_outcomes=outer_summary,
               table02c_quantum_formal_trials=endpoints,quantum_local_resources=usage)
    checks.update(quantum_local_calls=len(usage),quantum_branches=len(branch_receipts),
                  quantum_circuits=sum(r["circuits"] for r in endpoints),quantum_shots=sum(r["shots"] for r in endpoints),
                  quantum_distance_points=len(qtrace))
    check((len(endpoints),len(usage),len(br_margins))==(90,3600,1080),"formal quantum accounting")
    return qtrace, branch_receipts, endpoints


def hybrid_stages(formal, fixed, records, trace, stages, qtrace, out, checks):
    stages_out, intervals, formal_pairs, formal_roll = [],[],[],[]
    formal_routes={(r["trial_id"],r["branch"],r["iteration"]):r for r in qtrace}
    measured_candidates=0
    for (method,scale,tid), trial in formal.items():
        if method!="Q-v7":
            continue
        chosen=int(trial["selected_branch"])
        measured=trial["outer_index"]=="0"
        rows = trace["Q",scale] if measured else []
        base = fixed[scale]
        if measured:
            by_branch=group(rows,("branch",))
            stages_for_branch=group(stages["Q",scale],("branch",))
        for branch in range(4):
            br=records[tid,branch]
            archival=br["completion"]["candidates"]
            check(len(archival)==br["completion"]["completion_attempts"],(tid,branch))
            check([RECEPTION.index(c["kind"]) for c in archival]==sorted(RECEPTION.index(c["kind"]) for c in archival),
                  (tid,branch,"phase order"))
            archived_groups=group(enumerate_rows(archival),("kind",))
            if measured:
                events=by_branch[str(branch),]
                p={r["stage"]: r for r in events if r["stage"] in ("optimization_start","distance_phase_end","branch_end")}
                measured_by_idx={int(r["candidate_id"]):r for r in events if r["stage"]=="reception_evaluation"}
                check(len(measured_by_idx)==len(archival) and set(measured_by_idx)==set(range(1,len(archival)+1)),(tid,branch))
                for index,a in enumerate(archival,1):
                    m=measured_by_idx[index]
                    check((m["origin"],m["route_hash"],m["physical_hash"],m["incumbent_updated"])==
                          (a["kind"],a["route_hash"],a.get("physical_hash",""),str(a["adopted"]) if "adopted" in a else ""),
                          (tid,branch,index))
                    if a["status"]=="FEASIBLE":
                        check((F(m["D_exact"]),F(m["W_seconds"])/60)==(F(a["D_exact"]),F(a["W_exact"])),(tid,branch,index))
                    check((m["shots"],m["circuits"])==(p["distance_phase_end"]["shots"],p["distance_phase_end"]["circuits"]),
                          (tid,branch,"post-routing resources"))
                measured_candidates+=len(archival)
            key = dict(scale=scale,trial_id=tid,branch=branch,final_selected_branch=(branch==chosen))
            incumbent=dict(D_km=base["D_km"],W_min=base["W_min"],activity_h=base["activity_h"],physical_hash=base["physical_hash"],
                           candidate_index=0,route_hash=br["route_generation"]["initial_route_hash"])
            incumbent_before = incumbent
            if measured:
                start,end = p["optimization_start"],p["distance_phase_end"]
                r=formal_routes[tid,branch,10]
                check((int(end["circuits"]),int(end["shots"]),F(end["D_routing_objective_exact"]),end["route_hash"])==
                      (r["circuits"],r["shots"],r["routing_D_km"],r["route_hash"]),(tid,branch))
                # Sum complete recorded classical spans in the distance window.
                # Inclusive boundary-straddling work remains outside this subtotal.
                classic=sum(int(s["exclusive_cpu_ns"]) for s in stages_for_branch[str(branch),]
                            if s["phase"].startswith("classical") and
                            int(start["at_ns"])<=int(s["start_ns"])<=int(s["end_ns"])<=int(end["at_ns"]))
                branch_distance_cpu=F(int(end["cumulative_process_cpu_ns"])-int(start["cumulative_process_cpu_ns"]),NS)
                check(0<=F(classic,NS)<=branch_distance_cpu,(tid,branch,"classical subtotal"))
                stages_out += [
                    key | dict(stage="common_initial_plan",added_circuits=0,added_shots=0,
                               D_km=base["D_km"],W_min=base["W_min"],activity_h=base["activity_h"],physical_hash=base["physical_hash"],
                               through_event=int(start["observed_event_order"]), cpu_scope="fixed input; preparation cost outside scope"),
                    key | dict(stage="distance_phase_end", classical_cpu_s=F(classic,NS),process_cpu_interval_s=branch_distance_cpu,
                               added_circuits=r["circuits"],added_shots=r["shots"], routing_D_km=r["routing_D_km"], route_hash=r["route_hash"],
                               through_event=int(end["observed_event_order"]),cpu_scope="complete A-class spans inside branch distance window"),
                ]
                prev_edge=end
            for phase in RECEPTION:
                a=incumbent
                candidates=archived_groups.get((phase,),[])
                for c in candidates:
                    if c.get("adopted"):
                        m=measured_by_idx[c["candidate_index"]] if measured else None
                        incumbent=dict(D_km=F(c["D_exact"]),W_min=F(c["W_exact"]),physical_hash=c["physical_hash"],
                                       route_hash=c["route_hash"],candidate_index=c["candidate_index"],
                                       activity_h=F(m["activity_seconds"])/3600 if m else None)
                if not candidates:
                    continue
                d=reduced(a,incumbent)
                formal_roll.append(key | dict(phase=phase, before_candidate=a["candidate_index"],
                    after_candidate=incumbent["candidate_index"], D_km_reduced=d["D_km_reduced"],
                    W_min_reduced=d["W_min_reduced"]))
                if measured:
                    next_edge=measured_by_idx[candidates[-1]["candidate_index"]]
                    dc=F(int(next_edge["cumulative_process_cpu_ns"])-int(prev_edge["cumulative_process_cpu_ns"]),NS)
                    check(dc>=0,(tid,branch,phase))
                    stages_out.append(key | incumbent | dict(stage=phase,classical_cpu_s=dc,process_cpu_interval_s=dc,
                                      added_circuits=0,added_shots=0,candidates=len(candidates),
                                      feasible_candidates=sum(c["status"]=="FEASIBLE" for c in candidates),
                                      through_event=int(next_edge["observed_event_order"]),
                                      cpu_scope="branch CPU between evaluation boundaries; includes intervening work"))
                    intervals.append(key | dict(interval=phase,kind="formal_incumbent_across_phase",
                                                route_fixed=a["route_hash"]==incumbent["route_hash"],
                                                before_candidate=a["candidate_index"],after_candidate=incumbent["candidate_index"],
                                                before_hash=a["physical_hash"],after_hash=incumbent["physical_hash"],
                                                added_cpu_s=dc,added_shots=0,added_circuits=0, **d))
                    prev_edge=next_edge
            feasible=[c for c in enumerate_rows(archival) if c["status"]=="FEASIBLE"]
            by_route=group(feasible,("route_hash",))
            for (route,), candidates in by_route.items():
                for phase,prior in (("routing_with_reception", ("routing_with_initial_calls",)),
                                    ("additional_reception", ("routing_with_initial_calls","routing_with_reception"))):
                    earlier=[c for c in candidates if c["kind"] in prior]
                    later=[c for c in candidates if c["kind"]==phase]
                    if not earlier or not later:
                        continue
                    # Compare the best observed W among each phase set for this exact route.
                    a,b=[min(series,key=lambda c:(F(c["W_exact"]),c["candidate_index"])) for series in (earlier,later)]
                    check(F(a["D_exact"])==F(b["D_exact"]) and a["candidate_index"]<b["candidate_index"],(tid,branch,route))
                    d=F(a["W_exact"])-F(b["W_exact"])
                    pair=key | dict(interval=phase,kind="same_route_best_candidate",route_hash=route,route_fixed=True,
                                    before_candidate=a["candidate_index"],after_candidate=b["candidate_index"],
                                    before_hash=a["physical_hash"],after_hash=b["physical_hash"],
                                    before_W_min=F(a["W_exact"]),after_W_min=F(b["W_exact"]),D_km_reduced=F(0),W_min_reduced=d,
                                    W_min_reduced_keep_incumbent=max(F(0),d),added_shots=0,added_circuits=0)
                    formal_pairs.append(pair)
                    if measured:
                        am,bm=[measured_by_idx[x["candidate_index"]] for x in (a,b)]
                        dc=F(int(bm["cumulative_process_cpu_ns"])-int(am["cumulative_process_cpu_ns"]),NS)
                        check(dc>=0,(tid,branch,route))
                        intervals.append(pair | dict(added_cpu_s=dc,activity_h_reduced=F(int(am["activity_seconds"])-int(bm["activity_seconds"]),3600),
                                                     cpu_scope="branch CPU between candidate evaluations; intervening candidates included"))
            if measured:
                finish=p["branch_end"]
                tail=F(int(finish["cumulative_process_cpu_ns"])-int(prev_edge["cumulative_process_cpu_ns"]),NS)
                check(tail>=0 and finish["physical_hash"]==incumbent["physical_hash"],(tid,branch))
                stages_out.append(key | phys_event(finish) | dict(stage="branch_end",classical_cpu_s=tail,
                                  process_cpu_interval_s=tail,added_circuits=0,added_shots=0,
                                  through_event=int(finish["observed_event_order"]),cpu_scope="branch CPU from last candidate to return"))
            elif branch==chosen:
                check(incumbent["physical_hash"]==trial["physical_hash"],tid)
        if measured:
            [final]=[r for r in rows if r["stage"]=="final_selection"]
            [selection]=[s for s in stages["Q",scale] if s["phase"]=="classical_final_selection"]
            dc=F(int(selection["exclusive_cpu_ns"]),NS)
            stages_out.append(dict(scale=scale,trial_id=tid,branch="parent",stage="outer_final_selection",classical_cpu_s=dc,
                                   process_cpu_interval_s=F(final["cumulative_process_cpu_ns"])/NS,
                                   known_workers_plus_parent_cpu_s=F(final["cumulative_known_outer_cpu_ns"])/NS,
                                   added_circuits=0,added_shots=0,through_event=int(final["observed_event_order"]),
                                   cpu_scope="exclusive parent selection span; parent cumulative through selection separately",**phys_event(final)))
    formal_summary=[]
    for (scale,phase),rows in group(formal_roll,("scale","phase")).items():
        per_trial=group(rows,("trial_id",))
        for metric in ("D_km_reduced","W_min_reduced"):
            values=[avg(r[metric] for r in rrs) for rrs in per_trial.values()]
            formal_summary.append(dict(scale=scale,phase=phase,metric=metric,
                                       estimand="mean of applicable branch incumbent changes within trial",branches=len(rows),**describe(values)))
    for (scale,phase),rows in group(formal_pairs,("scale","interval")).items():
        per_trial=group(rows,("trial_id",))
        # Give equal weight to branches with applicable comparisons inside each trial.
        vals=[avg(avg(r["W_min_reduced_keep_incumbent"] for r in b)
                  for b in group(rrs,("branch",)).values()) for rrs in per_trial.values()]
        formal_summary.append(dict(scale=scale,phase=phase,metric="W_min_reduced_keep_incumbent",
            estimand="equal-trial average of branch means of comparable route-pair hold-or-improve",
            route_pairs=len(rows),improved_pairs=sum(r["W_min_reduced"]>0 for r in rows),
            positive_pair_min=min((r["W_min_reduced"] for r in rows if r["W_min_reduced"]>0),default=None),
            positive_pair_max=max((r["W_min_reduced"] for r in rows if r["W_min_reduced"]>0),default=None),**describe(vals)))
    out.update(table03_hybrid_stage_quality=stages_out,table03b_hybrid_intervals=intervals,
               table03c_formal_same_route_pairs=formal_pairs,table03c_formal_incumbent_changes=formal_roll,
               table03c_formal_hybrid_statistics=formal_summary)
    checks.update(pilot_reception_candidates=measured_candidates,formal_fixed_route_pairs=len(formal_pairs))
    return formal_summary


def enumerate_rows(rows):
    return [r | {"candidate_index":i} for i,r in enumerate(rows,1)]


def cpu_tables(pilot, out):
    partition = {r["scale"]:r for r in csv_rows(PILOT/"hybrid_cpu_partition.csv")}
    shots = {r["scale"]:r for r in csv_rows(PILOT/"quantum_resources.csv") if r["arm"]=="measured" and r["grain"]=="outer"}
    comparisons, shares, ratios = [], [], []
    for scale in SCALES:
        orr,q=[pilot[code,scale,"measured"] for code in ("OR","Q")]
        p=partition[scale]
        o_total,q_total=[F(r["outer_cpu_ns"])/NS for r in (orr,q)]
        a,b,u=[F(p[field])/NS for field in ("classical_retained_cpu_ns","simulator_cpu_ns","unclassified_cpu_ns")]
        check(a+b+u==q_total and not p["hardware_dependent_cpu_ns"], scale)
        # The entire OR runtime is classical. Only the recorded scientific phases are classified below.
        or_unknown=F(orr["outside_instrumented_stage_cpu_ns"])/NS
        stage_file=out["table01c_classical_stage_cpu"]
        sf=next(r for r in stage_file if r["scale"]==scale)
        shares.append(dict(scale=scale,trial_id=q["trial_id"],A_classical_cpu_s=a,B_simulator_cpu_s=b,C_observed_cpu_s=None,
                           C_status="実機移行方法の処理は未観測",U_unclassified_cpu_s=u,total_cpu_s=q_total,
                           A_pct=100*a/q_total,B_pct=100*b/q_total,U_pct=100*u/q_total))
        ratios.append(dict(scale=scale,trial_id=q["trial_id"],or_outer_cpu_s=o_total,Q_classical_A_cpu_s=a,
                           ratio_A_to_OR_pct=100*a/o_total,ratio_A_plus_U_to_OR_pct=100*(a+u)/o_total))
        or_unclassified=or_unknown+sf["inside_unclassified_cpu_s"]
        for metric,or_value,q_value,unit,scope in [
            ("outer_wall",F(orr["outer_wall_ns"])/NS,F(q["outer_wall_ns"])/NS,"秒","受付〜最終検証・公開"),
            ("optimization_wall",F(orr["optimization_wall_ns"])/NS,F(q["optimization_wall_ns"])/NS,"秒","探索開始〜採択"),
            ("total_cpu",o_total,q_total,"CPU秒","OR親子。Q全4枝＋専用親区間"),
            ("classified_classical_cpu",o_total-or_unclassified,a,"CPU秒","OR分類済みの古典工程。QはA"),
            ("simulator_cpu",None,b,"CPU秒","OR適用外。QはB"),
            ("unclassified_cpu",or_unclassified,u,"CPU秒","ORの計測内未分類と計測工程外。QはU"),
            ("worker_cores",int(orr["worker_cores"]),int(q["worker_cores"]),"物理コア","探索ワーカー。親割当は別"),
            ("rss_peak",F(orr["rss_peak_bytes"])/2**20,F(q["rss_peak_bytes"])/2**20,"MiB",
             "OR監督木、Q活動枝。異なる包含プロセス"),
            ("shots",None,int(shots[scale]["shots"]),"shots","Q全4枝。OR適用外"),
        ]:
            comparisons.append(dict(scale=scale,trial_id=q["trial_id"],metric=metric,unit=unit,OR_v15=or_value,
                                    QAOA_v75=q_value,scope=scope,sample_n_each=1))
    out.update(table04_cpu_partition=comparisons,table04b_q_cpu_composition=shares,table04c_cpu_ratios=ratios)
    return shares,ratios


def quality_business(formal, fixed, out, statistics, checks):
    comparison, formal_quality, joint = [], [], []
    method_means={}
    stakeholders={(r["scale"],r["metric_id"]):F(r["value_exact_or_40digit_sd"]) for r in
                  csv_rows(STAKE/"analysis_metrics.csv") if r["statistic"]=="difference_of_outer_means"}
    stakeholder_map=dict(D_km="distance_km",W_min="total_wait_min",activity_h="total_activity_h",pre_h="total_preact_h",
                         confinement_0800_h="total_confinement_0800_h",confinement_first_h="total_confinement_reception_h",
                         completion_mean_s="completion_mean",completion_last_s="completion_last",
                         late_pct="late",berth_utilization_pct="berth_usage_pct",max_queued="max_waiting")
    raw_stats=[("D_km","km"),("W_min","min")]
    ref = {s:next(r for (m,ss,_),r in formal.items() if (m,ss)==("OR-v1",s)) for s in SCALES}
    for (method,scale,tid),row in formal.items():
        r=dict(series="formal_final_quality",method=method,scale=scale,trial_id=tid,
               **provenance_plan(row),feasible=True,**{k:row[k] for k in BUSINESS})
        for label,anchor in (("B",fixed[scale]),("OR",ref[scale])):
            for metric,_ in raw_stats:
                delta=anchor[metric]-row[metric]
                r[f"{metric}_reduced_vs_{label}"]=delta
                r[f"{metric}_reduction_vs_{label}_pct"]=100*delta/anchor[metric] if anchor[metric] else None
            r[f"dual_vs_{label}_pct"]=min(r[f"{k}_reduction_vs_{label}_pct"] for k,_ in raw_stats)
        formal_quality.append(r)
    by=group(formal_quality,("method","scale"))
    for scale in SCALES:
        for metric,(label,unit) in BUSINESS.items():
            vals={m:avg(r[metric] for r in by[m,scale]) for m in METHODS}
            delta=vals["Q-v7"]-vals["OR-v1"]
            if metric in stakeholder_map:
                check(stakeholders[scale,stakeholder_map[metric]]==delta,(scale,metric,"stakeholder match"))
            comparison.append(dict(scale=scale,metric=metric,label=label,unit=unit,n_OR=30,n_Q=30,
                                   OR_v1=vals["OR-v1"], Q_v7=vals["Q-v7"],Q_minus_OR=delta,
                                   statistical_unit="outer trial",basis="formal adopted; change = Q minus OR"))
        q=by["Q-v7",scale]
        for metric in ("activity_h","confinement_0800_h","confinement_first_h","completion_mean_s"):
            for condition, subset in (
                ("wait_reduced", [r for r in q if r["W_min"]<ref[scale]["W_min"]]),
                ("D_and_W_reduced", [r for r in q if r["W_min"]<ref[scale]["W_min"] and r["D_km"]<ref[scale]["D_km"]]),
            ):
                delta = [r[metric]-ref[scale][metric] for r in subset]
                joint.append(dict(scale=scale,quality_condition=condition,metric=metric,n_Q=30,n_condition=len(subset),
                                  lower_or_earlier=sum(d<0 for d in delta),same=sum(d==0 for d in delta),
                                  higher_or_later=sum(d>0 for d in delta)))
    for (method,scale),rows in by.items():
        for metric in (*BUSINESS, *(k for k in rows[0] if "_vs_" in k)):
            summary=describe(r[metric] for r in rows)
            statistics.append(dict(series="formal_adopted",method=method,scale=scale,metric=metric,**summary))
            method_means[method,scale,metric]=summary["mean"]
    checks["stakeholder_exact_aggregate_matches"]=len(SCALES)*len(stakeholder_map)
    out.update(table05_quality_business_metrics=comparison,table05b_quality_business_joint=joint,
               formal_plan_quality=formal_quality)
    return method_means


def supplementary_checks(fixed, formal, checks):
    # Only Q-v7 saved retrospective S2 completions provide cross-validation.
    data=list(csv_rows(SUPP/"checkpoint_plan_metrics.csv"))
    [base]=[r for r in data if r["series"]=="fixed_B" and r["scale"]=="S2"]
    b=fixed["S2"]
    check((base["physical_hash"],F(base["distance_km_exact"]),F(base["waiting_min_exact"]),F(base["activity_s"])/3600,
           F(base["constrained_s"])/3600)==
          (b["physical_hash"],b["D_km"],b["W_min"],b["activity_h"],b["confinement_0800_h"]),"supplement fixed B")
    same=[r for r in data if r["series"]=="Q-v7" and r["scale"]=="S2" and r["checkpoint"]=="10"]
    check(len(same)==30,"supplement S2 checkpoint 10")
    for r in same:
        t=formal["Q-v7","S2",r["trial_id"]]
        check((r["physical_hash"], F(r["distance_km_exact"]),F(r["waiting_min_exact"]), F(r["activity_s"])/3600)==
              (t["physical_hash"],t["D_km"],t["W_min"],t["activity_h"]),r["trial_id"])
    checks["supplement_S2_checkpoint10_matches"]=len(same)
    checkpoints=[r for r in data if r["series"]=="Q-v7" and r["scale"]=="S2"]
    return [dict(scale="S2", checkpoint=int(cp), n_outer=len(rows),
                 D_km_mean=avg(F(r["distance_km_exact"]) for r in rows),
                 W_min_mean=avg(F(r["waiting_min_exact"]) for r in rows),
                 activity_h_mean=avg(F(r["activity_s"])/3600 for r in rows),
                 series="existing retrospective completion; never merged with online observations")
            for (cp,),rows in group(checkpoints,("checkpoint",)).items()]


def economic_inputs(pilot, shares, q_endpoints, means, out):
    rows=[]
    for scale in SCALES:
        a,b=[pilot[code,scale,"measured"] for code in ("OR","Q")]
        p=next(r for r in shares if r["scale"]==scale)
        q=[r for r in q_endpoints if r["scale"]==scale]
        standby=F(a["outer_cpu_ns"])/NS
        for name, unit, o, v, purpose, basis in (
            ("CPU時間", "CPU秒／試行", standby,F(b["outer_cpu_ns"])/NS, "CPU計算量。請求時間は運用の計時・課金単位を指定", "T000計測、OR親子とQ全枝＋専用親"),
            ("探索ワーカー割当", "物理コア",a["worker_cores"],b["worker_cores"],"計算環境","T000計測、親コア別"),
            ("外側実経過", "秒／試行",F(a["outer_wall_ns"])/NS,F(b["outer_wall_ns"])/NS,"計画策定時間、課金対象区間の検討","T000計測、負荷と並列構成付き"),
            ("探索実経過", "秒／試行",F(a["optimization_wall_ns"])/NS,F(b["optimization_wall_ns"])/NS,"探索部分の締切","T000計測"),
            ("同時観測RSS最大値", "MiB",F(a["rss_peak_bytes"])/2**20,F(b["rss_peak_bytes"])/2**20,"計算環境の容量。共有ページとサンプル間の未観測に留意","T000計測、OR監督木とQ活動中の枝"),
            ("分類AのCPU時間", "CPU秒／試行",None,p["A_classical_cpu_s"],"実機移行時の処理量の条件付き参照","T000計測、Q共有親と移行依存Cは別"),
            ("全枝論理回路評価", "回／試行",None,avg(r["circuits"] for r in q),"回路課金候補の使用量","Q正式30試行の平均・保存記録"),
            ("全枝総shots", "shots／試行",None,avg(r["shots"] for r in q),"shots課金候補の使用量","Q正式30試行の平均・保存記録"),
            ("実行当たりの論理量子ビット数", "qubits",None,49,"論理回路を表現する資源","正式3,600局所記録、物理量子ビット未取得"),
            ("論理ゲート深さ", "depth",None,max(r["logical_depth_max"] for r in q),"実機向けの回路変換入力","Q正式30試行の局所テンプレートの最大値"),
            ("QPU実行・通信・キュー", "秒／試行",None,None,"計画策定の締切、実機の利用費","未取得。対象環境での実機観測が必要"),
            ("課金対象秒と実請求額", "秒、円／試行",None,None,"経済性の実測","未取得。利用契約・対象サービスの計測境界が必要"),
        ):
            rows.append(dict(scale=scale,variable=name,unit=unit,OR_Tools=o,QAOA=v,
                             origin=basis,purpose=purpose,OR_minus_Q=None))
        for metric,label,unit,use in (
            ("D_km","総走行距離の削減量","km／計画","車両運行"),
            ("activity_h","総活動時間の削減量","人時／計画","業務効率"),
            ("confinement_0800_h","モデル拘束時間の削減量（8:00起点）","人時／計画","労働費用の条件付き評価"),
            ("confinement_first_h","モデル拘束時間の削減量（受付起点）","人時／計画","労働費用の条件付き評価"),
        ):
            # Q minus OR is not used here. Positive values are savings relative to B.
            anchor=out["fixed_initial_plans"][list(SCALES).index(scale)][metric]
            or_mean=means["OR-v1",scale,metric]
            q_mean=means["Q-v7",scale,metric]
            rows.append(dict(scale=scale,variable=label,unit=unit,OR_Tools=anchor-or_mean,QAOA=anchor-q_mean,
                             origin="正式各30計画の平均。方式別値はB−計画、右列はOR−Q（正が削減）",
                             purpose=use,OR_minus_Q=or_mean-q_mean))
    out["table06_economic_inputs"]=rows


def main():
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("--output-dir",type=Path,default=OUT)
    opts=cli.parse_args()
    dest=opts.output_dir.resolve()
    check(dest!=GROUP and not any(dest.is_relative_to(p.resolve()) for p in (OR,Q,DETAIL,PILOT,STAKE,SUPP)),
          "analysis output directory")
    wanted = (
        (OR,"MANIFEST.json MIRROR_BINDING.json ALL_METHODS_COMPLETE.json EXECUTION_SETTINGS.json"),
        (Q,"DESIGN.json REGISTRATION.json OBSERVATIONS.csv VERIFICATION.json"),
        (DETAIL,"experiment_manifest.json data_dictionary.md trial_metrics.csv driver_metrics.csv trip_metrics.csv delivery_metrics.csv berth_metrics.csv activity_events.csv computational_resources.csv validation_report.md"),
        (PILOT,"experiment_manifest.json measurement_spec.md data_dictionary.md trial_resources.csv stage_resources.csv process_resources.csv memory_samples.csv quantum_resources.csv hybrid_cpu_partition.csv search_trace.csv measurement_overhead.csv regression_check.csv resource_measurement_gaps.csv validation_report.md REPORT.md"),
        (STAKE,"REPORT.md analysis_metrics.csv sources.md"),
        (SUPP,"REPORT.md PROTOCOL.md checkpoint_plan_metrics.csv profile_validation.csv"),
    )
    sources={rel(path):sha(path) for d,names in wanted for name in names.split() for path in [d/name]}
    manifest=load(DETAIL/"experiment_manifest.json")
    for name,digest in manifest["output_sha256"].items():
        if rel(DETAIL/name) in sources:
            check(sources[rel(DETAIL/name)]==digest,(name,"detail output pin"))
    freeze=ROOT/"docs/research/statistical_scope_20261125_grouped_formal_v3/FREEZE_SPEC.md"
    sources[rel(freeze)] = sha(freeze)
    fixed={}
    for scale,r in manifest["input_by_scale"].items():
        path=ROOT/r["fixed_initial_path"]
        digest=sha(path)
        check(digest==r["fixed_initial_sha256"],scale)
        sources[rel(path)]=digest
        plan=load(path)
        check((plan["base_problem_hash"],plan["od_hash"])==(r["problem_hash"],r["od_hash"]),scale)
        fixed[scale]=dict(scale=scale, source_path=rel(path), plan_sha256=digest,physical_hash=plan["physical_hash"],
                          problem_hash=r["problem_hash"],od_hash=r["od_hash"],**plan_measure(plan))
    out={"fixed_initial_plans":list(fixed.values())}
    statistics, checks = [], {}
    formal=formal_ledger(manifest,sources,checks)
    detail_checks(formal,checks)
    pilot, stages, trace=pilot_ledger(formal,checks)
    classical(trace,stages,pilot,out)
    archive_resources=formal_resource_boundaries(formal,sources,out,statistics,checks)
    qt,records,ends=archived_quantum(formal,fixed,trace,sources,out,statistics,checks)
    selected=[r for r in csv_rows(Q/"OBSERVATIONS.csv") if r["method"]=="D_quantum_common_reception_p2_v7"]
    observations={r["trial_id"]:r for r in selected}
    check(len(selected)==len(observations)==90,"Q formal observations")
    for r in ends:
        a=observations[r["trial_id"]]
        check(a["method"]=="D_quantum_common_reception_p2_v7" and
              (a["physical_hash"],F(a["D_km_exact"]),F(a["W_min_exact"]),F(a["I_dual_B_pct_exact"]),int(a["shots"]))==
              (r["physical_hash"],r["D_km"],r["W_min"],r["dual_B_pct"],r["shots"]),r["trial_id"])
    hybrid_stages(formal,fixed,records,trace,stages,qt,out,checks)
    shares,_=cpu_tables(pilot,out)
    means=quality_business(formal,fixed,out,statistics,checks)
    out["supplement_s2_checkpoint_reference"]=supplementary_checks(fixed,formal,checks)
    economic_inputs(pilot,shares,ends,means,out)
    quantum_outer={r["trial_id"]:{k:r[k] for k in COUNTS} for r in ends}
    formal_endpoints=[r | archive_resources[trial_key(r)] |
                      (quantum_outer[r["trial_id"]] if r["method"]=="Q-v7" else {}) for r in out["formal_plan_quality"]]
    out["resource_quality_trace"]=pilot_trace(trace)+qt+formal_endpoints
    out["descriptive_statistics"]=statistics
    out["data_gaps"]=[
        dict(item="OR Routing内部受理解・CP完成前の配送業務品質",status="部分取得",boundary="既存Routing終端・CP内部目標のみ",
             consequence="物理W・活動、途中の改善効率は未定義",minimum_follow_up="研究上必要な場合のみ候補履歴の取得と回帰検証"),
        dict(item="候補時点の他枝同時累積CPU",status="未取得",boundary="Q枝内CPU・外側最終値",
             consequence="候補ごとの外側全資源は未取得",minimum_follow_up="同時刻の全枝CPUの観測と負荷測定"),
        dict(item="Q共有親のCPU・RSS",status="波単位",boundary="受付前初期化、プール起動終了を含む試行帰属は未確定",
             consequence="方法間の完全な同一境界課金は未確定",minimum_follow_up="S2で親込みの単独外側、同じホスト・並行構成を事前登録"),
        dict(item="計算資源の分布と同一予算比較",status="部分取得",boundary="尺度別T000が各方式1、正式計時の境界は別",
             consequence="T000の分布と同一予算での優位性は未取得",minimum_follow_up="S2で規模を固定し独立シード反復。必要精度に従い他規模へ拡張"),
        dict(item="量子実機の回路・通信・キュー・費用",status="未取得",boundary="論理深さ・shotsを取得",
             consequence="実機向け変換・実行・課金と同等品質を判定できない",minimum_follow_up="別工程で対象機・変換・通信・課金と品質の判定条件を登録"),
        dict(item="実際の支払・勤務・受取への影響",status="未取得",boundary="モデル上の拘束・配完",
             consequence="貨幣便益・実際のサービスの良否は条件付き",minimum_follow_up="既存経済条件から入力を引き継ぎ、実環境で勤務実績・受取条件を観測"),
    ]
    opts.output_dir.mkdir(parents=True,exist_ok=True)
    for name,rows in out.items():
        check(rows,name)
        write_csv(opts.output_dir/(name+".csv"),rows)
    write_documentation(opts.output_dir,out,checks)
    generated=[opts.output_dir/(n+".csv") for n in out]+[opts.output_dir/n for n in
               ("REPORT.md","data_dictionary.md","validation_report.md")]
    artifacts={p.name:sha(p) for p in sorted(generated)}
    analysis=dict(analysis="Stage 3 saved-record descriptive analysis", scale_design=SCALES,
                  sources=sources, frozen_inputs=manifest["input_by_scale"], implementation=manifest["implementation_sources"],
                  upstream_input_and_source_sha256=manifest["source_sha256"],
                  scripts={rel(p):sha(p) for p in sorted(Path(__file__).parent.glob("*.py"))}, checks=checks,
                  output_sha256=artifacts)
    (opts.output_dir/"analysis_manifest.json").write_text(json.dumps(analysis,ensure_ascii=False,sort_keys=True,indent=2)+"\n",
                                                         encoding="utf-8")
    print(json.dumps(checks,ensure_ascii=False,sort_keys=True))


if __name__=="__main__":
    main()
