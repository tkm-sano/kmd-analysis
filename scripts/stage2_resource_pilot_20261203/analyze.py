"""Regenerate pilot CSVs and reports from the raw experiment directories."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from decimal import Decimal
from fractions import Fraction
from hashlib import sha256
from pathlib import Path
import csv
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import OR, Q, OUT, ROOT, GROUP, SCALES, read, require, sha


DEPTH = GROUP/"economics_evidence_audit_20261201_v1/qaoa_sdk_depth_v7.csv"
DETAIL_TRIALS = GROUP/"or_v1_q_v7_details_20261203/trial_metrics.csv"
ARMS = ("baseline", "measured")
GAUGES = ("optimization_executions", "final_executions", "training_shots", "final_shots", "shots", "local_calls")
NAMES = ("trial_resources","stage_resources","process_resources","memory_samples","quantum_resources",
         "hybrid_cpu_partition","search_trace","measurement_overhead","regression_check","resource_measurement_gaps")
OR_COUNTERS = ("common_evaluator_actual_calls", "explicit_I_dual_actual_calls")
MEASURED_LABEL = {"OR":"OR-v1.5","Q":"QAOA-v7.5"}
PAIR_LABEL = {"OR":"OR-v1 / OR-v1.5","Q":"Q-v7 / QAOA-v7.5"}
PHASE_LABELS = {
    "classical_cobyla": "COBYLAパラメータ更新",
    "classical_common_evaluation": "共通配送業務評価",
    "classical_completion_other": "受付・計画完成のその他",
    "classical_decode": "測定結果の復号・候補抽出",
    "classical_final_selection": "全枝の比較・最終採択",
    "classical_io": "枝の入出力",
    "classical_local_prepare": "局所求解の準備",
    "classical_local_target": "局所問題の選択",
    "classical_numeric_representation": "局所問題の数理表現",
    "classical_objective": "測定結果からの目的値計算",
    "classical_optimization_boundary": "探索開始の記録",
    "classical_publication": "結果の保存・公開",
    "classical_reallocation": "配送先の再割当",
    "classical_rebuild_route": "経路の再構築",
    "classical_reception_candidates": "受付候補の生成",
    "classical_reception_evaluation_and_rank": "受付候補の評価・採否",
    "classical_route_candidate": "経路候補の記録",
    "classical_route_selection": "経路候補の選択",
    "classical_route_stage_other": "距離探索のその他",
    "classical_schedule_route_choices": "配車に用いる経路の選択",
    "classical_sdk_circuit": "SDK論理回路の構築",
    "classical_sdk_record": "SDK回路構造の記録",
    "classical_validation": "枝・最終計画の検証",
    "common_evaluation": "共通配送業務評価",
    "cp_sat_callback_observation": "CP-SATの既存通知の観測",
    "cp_sat_native": "CP-SATの求解",
    "cp_sat_other": "CP-SATのモデル構築・結果処理",
    "cp_sat_stage_summary": "CP-SAT目的段階の終了処理",
    "final_selection": "最終採択",
    "final_validation": "最終計画の独立検証",
    "input_io": "入力・初期計画の読み込み",
    "local_quantum_call_other": "局所求解の未分類処理",
    "mps_diagnostics": "MPS固有の診断",
    "mps_initialization": "MPSの初期化",
    "mps_other": "その他のMPS処理",
    "mps_prepare_and_evolve": "MPSの準備・状態発展",
    "mps_sample": "模擬測定・サンプリング",
    "mps_state": "MPS状態の取得",
    "optimization_boundary": "探索開始の記録",
    "or_parent_publication": "親での受領書確認・公開",
    "or_parent_supervision": "監督・監視",
    "publication_io": "結果・資源ログの保存",
    "routing_native": "Routingの経路探索",
    "routing_other": "Routingの準備・終了処理",
    "routing_pool": "経路プールの生成・重複除去",
    "unclassified": "計測境界内の未分類処理",
    "unclassified_mixed_quantum_sample_io": "測定記録とMPS診断の一括保存",
}


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def as_second(ns):
    if ns is None:
        return None
    sign = "-" if ns < 0 else ""
    whole, remainder = divmod(abs(ns),10**9)
    return f"{sign}{whole}.{remainder:09d}"


def exact_difference(lhs, rhs):
    return lhs-rhs if lhs is not None and rhs is not None else None


def add_seconds(row):
    return row | {f.removesuffix("_ns")+"_s": as_second(v)
                  for f,v in row.items() if f.endswith("_ns") and f not in (
                      "start_ns","end_ns","cpu_clock_ns","at_ns","receive_ns","monotonic_ns")}


def write_csv(name, rows, out):
    columns = list(dict.fromkeys(field for row in rows for field in row))
    if not columns:
        columns = ["method","arm","scale","trial_id","status"]
    with (out/f"{name}.csv").open("w",encoding="utf-8",newline="") as stream:
        writer=csv.DictWriter(stream,fieldnames=columns)
        writer.writeheader()
        for row in rows:
            writer.writerow({k:json.dumps(v,ensure_ascii=False) if isinstance(v,(list,dict)) else v for k,v in row.items()})


def base(method,arm,scale):
    return dict(method=method,arm=arm,scale=scale,trial_id=f"{scale}_T000")


def act(plan):
    return sum(t["return_s"]-t["departure_s"]+t["loading_s"]+t["waiting_s"] for t in plan["trips"])-sum(
        b["end_s"]-b["start_s"] for b in plan["breaks"] if b["trip_no"] is not None)


def quality(plan):
    return dict(D_exact=plan["D_exact"],W_seconds=plan["W_total_s"],activity_seconds=act(plan),
                physical_hash=plan["physical_hash"],feasible=True)


def quantum_key(folder):
    receipt = read(folder/"RESULT.json")
    stable={k:v for k,v in receipt.items() if k not in ("cpu_s","wall_s","worker_cpu")}
    stable["route_generation"].pop("wall_s")
    stable["completion"].pop("completion_wall_s")
    local = []
    for i in range(10):
        place = folder/f"iteration_{i:04d}/local_000"
        solver = place/"solver"
        info = read(solver/"RESULT.json")
        stable_local={k:v for k,v in info.items() if k not in ("wall_s","CPU_s","RSS_highwater_MiB")}
        selector=read(place/"SELECTOR.json")
        source=selector["binding"]["source"]
        require(Path(source["result"])==solver/"RESULT.json" and source["sha256"]==sha(solver/"RESULT.json"),
                "selector source content binding")
        source.pop("result")
        source.pop("sha256")
        selector.pop("wall_s")
        samples=[]
        for path in (*sorted(solver.glob("EVAL_*.json")),solver/"FINAL_SAMPLE.json"):
            record=read(path)
            for diagnostics in record["updates"]:
                for key in ("wall_s","svd_s","RSS_highwater_MiB"):
                    diagnostics.pop(key,None)
            signature=sha256(json.dumps(record,sort_keys=True,separators=(",",":")).encode()).hexdigest()
            samples.append((path.name,signature))
        local.append((sha(place/"CASE.json"),selector,sha(solver/"CALL.json"),stable_local,samples))
    bank=read(folder/"ROUTE_BANK.json")
    bank["trace"].pop("wall_s")
    return stable, bank, sha(folder/"TARGET_RANKING.json"), local


def compare_detailed_reference(method,scale,plans):
    expected_method={"OR":"OR-v1","Q":"Q-v7"}[method]
    [row]=[r for r in read_csv(DETAIL_TRIALS) if (r["method"],r["scale"],r["outer_index"])==
           (expected_method,scale,"0")]
    return all((sha(path),plan["physical_hash"],Fraction(plan["D_exact"]),plan["W_total_s"],act(plan))==
               (row["plan_sha256"],row["physical_hash"],Fraction(row["distance_km_exact"]),
                int(row["waiting_s"]),int(row["activity_s"])) for path,plan in plans)


def or_official(scale):
    home=OR/"trials"/f"iterative-d3-v2_formal_{scale}_T000/C_Idual"
    return home/"attempts"/read(home/"C_PUBLICATION.json")["run_id"]/"work"


def or_pilot_counters(home):
    """Read the registered pilot attempt; the archived aggregator expects a run-id directory."""
    identity = read(home/"JOB.json")["identity"]
    run_id = read(home.parent/"C_PUBLICATION.json")["run_id"]
    require(len(run_id)==32 and all(c in "0123456789abcdef" for c in run_id), "OR pilot run ID")
    require(read(home/"PUBLICATION.json")["identity"]==identity, "OR pilot publication identity")
    require(sha(home/"PUBLICATION.json")==read(home.parent/"C_PUBLICATION.json")["publication_sha256"],
            "OR pilot publication pin")
    directory = home/"telemetry"
    result = directory/f"{run_id}.result.json"
    committed = directory/".committed"/result.name
    require(read(result)==read(committed), "OR pilot result replicas disagree")
    fields = {}
    for kind,path in (("start", directory/f"{run_id}.start.json"), ("result", committed)):
        item = read(path)
        require(sha256(item["payload"].encode()).hexdigest()==item["sha256"], "OR counter envelope SHA-256")
        body = json.loads(item["payload"])
        require(body["identity"]==identity and body["run_id"]==run_id and body["kind"]==kind,
                "OR counter attempt identity")
        if kind=="start":
            require(body["measurements"] is None, "OR counter start contents")
        else:
            require(read(committed.with_suffix(".pin.json"))==dict(identity=identity, run_id=run_id, kind=kind,
                                                              sha256=item["sha256"]), "OR counter result pin")
            fields = {key: body["measurements"][key] for key in OR_COUNTERS}
    require(all(type(v) is int and v>=0 for v in fields.values()), "OR counter values")
    return fields


def or_signature(home):
    a=read(home/"WORK_ACCOUNTING.json")
    doc=read(home/"RESULT.json")
    metrics={key:a[key] for key in ("routing_checks","routing_limit","route_pool_size","cp_stages",
        "cp_internal_conflict_parameter", *OR_COUNTERS)}
    if home.is_relative_to(OUT/"OR-pilot"):
        metrics.update(or_pilot_counters(home))
    signature=doc,metrics,sha(home/"plan.json"),sha(home/"CP_CANDIDATE.json")
    return signature


def q_official(scale):
    return Q/f"p2/trials/{scale}_T000"


def q_path(arm,scale):
    return OUT/f"Q-{arm}"/f"p2/trials/{scale}_T000"


def or_path(arm,scale):
    return OUT/"OR-pilot"/scale/arm


def regression(scale, method):
    if method=="OR":
        raw=[or_path(arm,scale)/"work" for arm in ARMS]
        official=or_official(scale)
        old=or_signature(official)
        sig=[or_signature(p) for p in raw]
        candidate=all(x[:2]==old[:2] and x[3]==old[3] for x in sig)
        plans=[read(p/"plan.json") for p in raw]
        ref=read(official/"plan.json")
        unchanged=all(x==old for x in sig)
        detail_match=compare_detailed_reference(method,scale,[(official/"plan.json",ref),
            *((p/"plan.json",v) for p,v in zip(raw,plans))])
        input_hash_ok=all(read(p/"JOB.json")["identity"]==read(official/"PUBLICATION.json")["identity"] for p in raw)
        events=read(raw[1]/"EVENTS.json")
        count=sum(r["stage"]=="cp_sat_callback" for r in events["trace"])
        observation_match=count==sum(s["callbacks"] for s in old[1]["cp_stages"])
        limit_status=all(not read(or_path(arm,scale)/"OUTER.json")["alarm"] for arm in ARMS)
        return dict(method=method,scale=scale,trial_id=f"{scale}_T000",input_seed_settings_match=input_hash_ok,
                    comparable_candidate_order_stop_same=candidate,cp_callback_count_same=observation_match,
                    routing_checks_reference=old[1]["routing_checks"],
                    common_evaluator_calls_reference=old[1][OR_COUNTERS[0]],
                    idual_calls_reference=old[1][OR_COUNTERS[1]],
                    telemetry_validation="verified pilot job identity, start, result replicas and result pin",
                    detailed_reference_quality_match=detail_match,
                    complete_physical_hash_same=all(p["physical_hash"]==ref["physical_hash"] for p in plans),
                    exact_D_W_same=all((p["D_exact"],p["W_exact"])==(ref["D_exact"],ref["W_exact"]) for p in plans),
                    resource_guard_ok=limit_status,status="PASS" if all(
                        (unchanged,input_hash_ok,observation_match,limit_status,detail_match)) else "FAIL")
    homes=[q_path(arm,scale) for arm in ARMS]
    old=q_official(scale)
    receipts=[read(p/"TRIAL.json") for p in (old,*homes)]
    stable=("status","branch","physical_hash","plan_sha256","shots","physical_attempts","D_exact","W_exact","branch_count")
    final=all(tuple(receipt[k] for k in stable)==tuple(receipts[0][k] for k in stable) for receipt in receipts[1:])
    detail_match=compare_detailed_reference(method,scale,[(p/"plan.json",read(p/"plan.json")) for p in (old,*homes)])
    equal=True
    seed=True
    observations=True
    limit_checks={p["identity"].removesuffix(".pid"):p for p in
                  read(OUT/"source_evidence/live_q_measured_limits.json")["processes"]}
    limit_ok=True
    for b in range(4):
        records=[quantum_key(p/f"branch_{b}") for p in (old,*homes)]
        equal &= records[1]==records[2]==records[0]
        seed &= all(x[0]["seed"]==records[0][0]["seed"] for x in records)
        marks=read(OUT/"Q-measured"/"observer"/f"{scale}_T000_b{b}.events.json")["trace"]
        traces=[m["record"] for m in marks if m["stage"]=="reception_evaluation"]
        observations &= traces==records[0][0]["completion"]["candidates"]
        live=limit_checks[f"{scale}_T000_b{b}"]
        worker=read(OUT/"Q-measured"/"observer"/f"{scale}_T000_b{b}.process.json")
        limit_ok &= live["pid"]==worker["pid"] and live["cpu"]==worker["cpu"] and (
            live["limit"].split()[3:]==["12884901888","12884901888","bytes"])
    return dict(method=method,scale=scale,trial_id=f"{scale}_T000",input_seed_settings_match=seed and equal,
                comparable_candidate_order_stop_same=equal,recorded_physical_order_same=observations,
                complete_physical_hash_same=len({r["physical_hash"] for r in receipts})==1,
                exact_D_W_same=len({(r["D_exact"],r["W_exact"]) for r in receipts})==1,
                detailed_reference_quality_match=detail_match,resource_guard_ok=limit_ok,
                status="PASS" if final and equal and seed and observations and limit_ok and detail_match else "FAIL")


def collect_stages(events, ids, clock, method, bucket):
    relevant=[e for e in events["stages"] if e.get("trial") in (None,ids["trial_id"])]
    roots=[e for e in relevant if e["operation"] in ("registered_branch","registered_publication","execute")]
    require(len(roots)==1, f"{method} instrumentation root: {ids}")
    for unit in ("wall_ns","cpu_ns"):
        require(sum(e[f"exclusive_{unit}"] for e in relevant)==roots[0][unit],
                f"{method} exclusive {unit} conservation: {ids}")
    for e in relevant:
        require(0 <= e["exclusive_cpu_ns"] <= e["cpu_ns"] and 0 <= e["exclusive_wall_ns"] <= e["wall_ns"],
                "negative exclusive CPU/wall")
        standard = {k:e[k] for k in ("phase","operation","iteration","start_ns","end_ns","wall_ns","cpu_ns",
                                     "exclusive_wall_ns","exclusive_cpu_ns")}
        if method=="Q":
            # These single writes include ordinary observations and MPS-only
            # diagnostics. The archived timing cannot apportion their I/O.
            if (e["phase"],e["operation"])==("classical_io","atomic"):
                standard["phase"]="unclassified_mixed_quantum_sample_io"
                standard["raw_phase"]=e["phase"]
        bucket.append(add_seconds(ids | standard | {"origin_cpu_ns":clock,"sampling_phase":e.get("sampling_phase"),
            "circuit_evaluations":e.get("circuit_evaluations"),"sample_shots":e.get("sample_shots")}))


def collect_trace(events, ids, process, table, arm_origin, final_hash=None):
    reception_count=0
    for item in events["trace"]:
        if item.get("trial") and item["trial"]!=ids.get("trial_id"):
            continue
        p=item.copy()
        p.pop("trial",None)
        record=p.pop("record",None)
        event=ids|p|dict(cumulative_process_cpu_ns=item["cpu_clock_ns"]-process["start_cpu_ns"],
                        cumulative_process_wall_ns=item["at_ns"]-process["start_ns"],
                        cumulative_outer_wall_ns=item["at_ns"]-arm_origin)
        if record is not None and item["stage"]=="distance_iteration":
            for i,c in enumerate(record["candidate_routes"]):
                row=event|dict(candidate_id=i,route_hash=c["route_hash"],origin=c["origin"],
                               D_routing_objective_exact=str(Fraction(c["distance_tenths_m"],10000)),
                               search_count=item["iteration"],
                               incumbent_updated=(i==record["selected_index"] and i!=0), candidate_class="routing_only",
                               timestamp_scope="iteration_decision")
                table.append(add_seconds(row))
            continue
        if record is not None and item["stage"]=="reception_evaluation":
            reception_count+=1
            event.update(candidate_id=reception_count,search_count=reception_count,
                         route_hash=record["route_hash"],origin=record["kind"],calls=record["calls"],
                         feasible=(record["status"]=="FEASIBLE"),incumbent_updated=record.get("adopted"))
        if "distance_tenths_m" in event:
            event["D_routing_objective_exact"]=str(Fraction(event.pop("distance_tenths_m"),10000))
            event["candidate_class"]="routing_only"
        if "routing_cost" in event:
            cost=event.pop("routing_cost")
            routes=event.pop("generated")
            event.update(D_routing_objective_exact=str(Fraction(cost,10000)) if cost is not None else None,
                         route_hash=sha256(json.dumps(routes).encode()).hexdigest(),
                         candidate_class="routing_only")
        if "stage_receipt" in event:
            stage_receipt=event.pop("stage_receipt")
            metrics=stage_receipt.get("candidate_metrics") or {}
            event.update(cp_D_exact=metrics.get("D_exact"),cp_W_seconds=str(Fraction(metrics["W_exact"])*60)
                         if "W_exact" in metrics else None,objective_stage=stage_receipt["stage"],
                         feasible=stage_receipt["status"] in ("FEASIBLE","OPTIMAL"),
                         search_count=stage_receipt["solutions"],incumbent_updated=stage_receipt.get("retained_by_common_Idual_rule"),
                         candidate_class="CP_internal_terminal")
        if item["stage"]=="cp_sat_callback":
            event.update(candidate_id=f"{item['objective_stage']}:{item['search_count']}",
                         cp_model_feasible=True, incumbent_updated=True)
        if item.get("physical_hash"):
            event["matches_final_physical_hash"]=item["physical_hash"]==final_hash
        if item["stage"]=="final_selection":
            event["final_adopted"]=True
        table.append(add_seconds(event))


def max_rss(samples):
    values=[sum(s) for s in samples if s and all(x is not None for x in s)]
    return max(values,default=None)


def q_memory(samples,arm,tables):
    active=defaultdict(list)
    wave=[]
    for index,sample in enumerate(samples):
        by_pid={r["pid"]:r for r in sample["processes"]}
        scope="wave_parent_and_pool_workers" if arm=="measured" else "wave_parent_and_active_workers"
        base_row=dict(method="Q",arm=arm,sample_no=index,monotonic_ns=sample["monotonic_ns"],scope=scope)
        groups=defaultdict(list)
        for item in sample["slots"]:
            groups[item["trial"]].append(by_pid.get(item["pid"],{}).get("rss_bytes"))
            if item["pid"] is None:
                tables["memory_samples"].append(base_row|dict(trial_id=item["trial"],branch=item["branch"],
                    pid=None,rss_bytes=None,affinity=None,missing=True,missing_reason="worker PID not yet registered"))
        for name,vals in groups.items():
            active[name].append(vals)
        wave.append([p["rss_bytes"] for p in sample["processes"]])
        for r in sample["processes"]:
            identities={p["pid"]:p for p in sample["slots"] if p["pid"] is not None}
            slot=identities.get(r["pid"],{})
            tables["memory_samples"].append(base_row|dict(trial_id=slot.get("trial"),branch=slot.get("branch"),
                pid=r["pid"],rss_bytes=r["rss_bytes"],affinity=r["affinity"],missing=r["rss_bytes"] is None,
                missing_reason="RSS or affinity unavailable" if r["rss_bytes"] is None else None))
    return {name:max_rss(vals) for name,vals in active.items()},max_rss(wave)


def q_trial(arm,scale,root,wave,peaks,depths,tables):
    trial=q_path(arm,scale)
    ident=base("Q",arm,scale)
    receipt=read(trial/"TRIAL.json")
    plan=read(trial/"plan.json")
    result=wave["complete"][ident["trial_id"]]
    start,end=result["receive_ns"],result["end_ns"]
    cfg=read(OUT/"experiment_manifest.json")["Q"]["worker_cpu_by_scale"][scale]
    observer=root/"observer"
    branch_cpu=0
    gauges=Counter()
    all_gate_counts=Counter()
    max_depth=0
    optstarts=[]
    for b in range(4):
        name=ident["trial_id"]
        leg=ident|{"branch":b}
        process=read(observer/f"{name}_b{b}.process.json")
        branch_cpu+=process["cpu_ns"]
        tables["process_resources"].append(add_seconds(leg|process|dict(
            scope="worker_scientific_call",wall_ns=process["end_ns"]-process["start_ns"])))
        folder=trial/f"branch_{b}"
        worker_plan=read(folder/"plan.json")
        branch_row=read(folder/"RESULT.json")
        require(branch_row["worker_cpu"]==cfg[b],"Q pinned CPU")
        branch_gauges=Counter()
        branch_gates=Counter()
        branch_depth=0
        for it in range(1,11):
            local_path=folder/f"iteration_{it-1:04d}/local_000"
            n=len(read(local_path/"CASE.json")["problem"]["ids"])
            payload=read(local_path/"solver/RESULT.json")
            a,z=payload["training_shots_actual"], payload["final_shots_actual"]
            trains=payload["training_evaluations"]
            gates=payload["sdk_gate_counts"]
            require(set(gates)<={"cx","cswap","rz","h","x"},"SDK gate arities require explicit classification")
            require((n,payload["p"],payload["sdk_qubits"],payload["cached_evaluations_reused"],a,z)==(
                12,2,49,0,trains*1000,10000),"local quantum resources")
            local=Counter(optimization_executions=trains,final_executions=1,training_shots=a,final_shots=z,
                          shots=a+z,local_calls=1)
            new_hash=payload["sdk_structure_hash"]
            require(new_hash in depths,"Logical SDK circuit structure has no upstream depth evidence")
            d=depths[new_hash]
            branch_gates.update(gates)
            branch_depth=max(branch_depth,d)
            tables["quantum_resources"].append(leg|dict(grain="local",iteration=it,local_n=n,p=payload["p"],qubits=payload["sdk_qubits"],
                depth_sdk_unmeasured=d,gate_count=sum(gates.values()),two_qubit_gate_count=gates.get("cx",0),
                gate_counts_by_name=gates,structure_hash=new_hash,logical_depth_source=str(DEPTH.relative_to(ROOT)))|local)
            branch_gauges.update(local)
        require(branch_gauges["shots"]==branch_row["route_generation"]["shots"] and
                branch_gauges["optimization_executions"]==branch_row["route_generation"]["training_evaluations"],
                "Q branch shot totals")
        tables["quantum_resources"].append(leg|dict(grain="branch",local_n=12,p=2,qubits=49,
            max_depth_sdk_unmeasured=branch_depth,template_gate_count_sum=sum(branch_gates.values()),
            template_two_qubit_gate_count_sum=branch_gates.get("cx",0))|branch_gauges)
        all_gate_counts.update(branch_gates)
        max_depth=max(max_depth,branch_depth)
        gauges.update(branch_gauges)
        if arm=="measured":
            e=read(observer/f"{name}_b{b}.events.json")
            collect_stages(e,leg,process["start_cpu_ns"],"Q",tables["stage_resources"])
            collect_trace(e,leg,process,tables["search_trace"],start,plan["physical_hash"])
            checks=Counter()
            for r in e["stages"]:
                if r.get("sample_shots"):
                    checks[r["sampling_phase"],"n"]+=1
                    checks[r["sampling_phase"],"shots"]+=r["sample_shots"]
            require((checks["optimization","n"],checks["final_extraction","n"],
                    checks["optimization","shots"],checks["final_extraction","shots"])==
                    tuple(branch_gauges[k] for k in GAUGES[:4]),"observed simulation counters")
            optstarts.extend(t["at_ns"] for t in e["trace"] if t["stage"]=="optimization_start")
            tables["process_resources"][-1].update(add_seconds(dict(observer_cpu_ns=e["overhead_cpu_ns"],
                                                                    observer_wall_ns=e["overhead_wall_ns"])))
            tables["search_trace"].append(add_seconds(leg|quality(worker_plan)|dict(stage="branch_end",
                final_adopted=b==receipt["branch"],at_ns=process["end_ns"],circuits=branch_gauges["optimization_executions"]+10,
                shots=branch_gauges["shots"],cumulative_process_cpu_ns=process["cpu_ns"],
                cumulative_outer_wall_ns=process["end_ns"]-start)))
    require(gauges["shots"]==receipt["shots"],"Q outer shot totals")
    tables["quantum_resources"].append(ident|dict(grain="outer",local_n=12,p=2,qubits=49,
        max_depth_sdk_unmeasured=max_depth,template_gate_count_sum=sum(all_gate_counts.values()),
        template_two_qubit_gate_count_sum=all_gate_counts.get("cx",0))|gauges)
    select=None
    if arm=="measured":
        parent=read(observer/"parent.events.json")
        collect_stages(parent,ident|{"branch":"parent"},0,"Q",tables["stage_resources"])
        marks=[r for r in parent["trace"] if r.get("trial")==ident["trial_id"] and r["stage"]=="final_selection"]
        [selection]=marks
        select=selection["at_ns"]
        require(min(optstarts) <= select <= end and selection["physical_hash"]==plan["physical_hash"],"Q boundary")
        [publish_span]=[r for r in parent["stages"] if r.get("trial")==ident["trial_id"] and
                        r["operation"]=="registered_publication"]
        parent_at_selection=selection["cpu_clock_ns"]-(publish_span["end_cpu_clock_ns"]-publish_span["cpu_ns"])
        require(0<=parent_at_selection<=result["dedicated_parent_cpu_ns"],"Q selection parent CPU boundary")
        tables["search_trace"].append(add_seconds(ident|quality(plan)|dict(stage="final_selection",final_adopted=True,
            at_ns=select,cumulative_outer_wall_ns=select-start,circuits=gauges["optimization_executions"]+10*4,
            shots=gauges["shots"],cumulative_process_cpu_ns=parent_at_selection,
            cumulative_worker_cpu_ns=branch_cpu,cumulative_known_outer_cpu_ns=branch_cpu+parent_at_selection)))
    parent_cpu=result["dedicated_parent_cpu_ns"]
    tables["process_resources"].append(add_seconds(ident|dict(scope="dedicated_trial_publication_parent",
        cpu_ns=parent_cpu,wall_ns=end-result["publish_start_ns"],pid=wave["parent_pid"],
        start_ns=result["publish_start_ns"],end_ns=end)))
    peak=peaks.get(ident["trial_id"])
    row=ident|quality(plan)|dict(receive_ns=start,end_ns=end,outer_wall_ns=end-start,
       optimization_wall_ns=select-min(optstarts) if select is not None else None, dedicated_parent_cpu_ns=parent_cpu,
       worker_cpu_ns=branch_cpu,outer_cpu_ns=branch_cpu+parent_cpu,cpu_scope="workers + dedicated final parent; shared wave CPU excluded",
       worker_assigned_cpus=cfg,worker_cores=4,worker_physical_cores=4,
       controller_assigned_cpus=[read(OUT/"experiment_manifest.json")["Q"]["policy"]["controller_cpu"]],
       native_threads_per_worker=1,
       rss_peak_bytes=peak,rss_scope="simultaneous active branch workers; shared parent separate",
       status="PASS")
    tables["trial_resources"].append(add_seconds(row))
    return row


def or_trial(arm,scale,tables):
    root=or_path(arm,scale)
    work=root/"work"
    ident=base("OR",arm,scale)
    parent=read(root/"OUTER.json")
    worker=read(work/"PROCESS.json")
    guard=read(work/"GUARD_PROCESS.json")
    plan=read(work/"plan.json")
    rec=read(root/"executions/001/RESOURCES.json")
    origin=parent["start_ns"]
    tables["process_resources"].append(add_seconds(ident|worker|dict(
        scope="worker_scientific_call",wall_ns=worker["end_ns"]-worker["start_ns"])))
    tables["process_resources"].append(add_seconds(ident|dict(pid=parent["parent_pid"],scope="trial_controller",
        cpu_ns=parent["parent_cpu_ns"],wall_ns=parent["end_ns"]-origin,cpu=4)))
    residual=parent["child_cpu_ns"]-worker["cpu_ns"]-guard["cpu_ns"]
    require(residual>=0,"OR worker CPU must be part of reaped child CPU")
    tables["process_resources"].append(add_seconds(ident|guard|dict(scope="guard_direct_process",
        wall_ns=guard["end_ns"]-guard["start_ns"])))
    tables["process_resources"].append(add_seconds(ident|dict(scope="child_outside_worker_and_guard_instrumented_boundaries",
        cpu_ns=residual,pid=None)))
    lines=(root/"executions/001/RESOURCES.jsonl").read_text().splitlines()
    memory_peak=0
    for i,line in enumerate(lines):
        item=json.loads(line)
        trees=[p for t in item["worker_trees"] for p in t]
        sample_peak=item["tree_RSS_bytes"]
        memory_peak=max(memory_peak,sample_peak)
        for p in trees:
            tables["memory_samples"].append(ident|dict(scope="OR_guarded_descendant",sample_no=i,
                supervisor_elapsed_s=item["elapsed_s"],pid=p["pid"],rss_bytes=p["RSS_bytes"],affinity=p["affinity"]))
        controller_rss=sample_peak-sum(p["RSS_bytes"] for p in trees)
        require(controller_rss>=0,"OR guard aggregate RSS smaller than descendants")
        tables["memory_samples"].append(ident|dict(scope="OR_supervisor",sample_no=i,
            supervisor_elapsed_s=item["elapsed_s"],pid=parent["parent_pid"],rss_bytes=controller_rss,affinity=[4]))
        tables["memory_samples"].append(ident|dict(scope="OR_parent_plus_guarded_descendants_aggregate",sample_no=i,
            supervisor_elapsed_s=item["elapsed_s"],rss_bytes=sample_peak,missing=not trees))
    require(memory_peak/2**20==rec["sampled_tree_RSS_MiB"],"OR RSS samples do not match guard peak")
    opt=None
    if arm=="measured":
        e=read(work/"EVENTS.json")
        collect_stages(e,ident|{"branch":0},worker["start_cpu_ns"],"OR",tables["stage_resources"])
        collect_trace(e,ident|{"branch":0},worker,tables["search_trace"],origin,plan["physical_hash"])
        marks={r["stage"]:r for r in e["trace"] if r["stage"] in ("optimization_start","final_selection")}
        opt=marks["final_selection"]["at_ns"]-marks["optimization_start"]["at_ns"]
        require(opt>0 and marks["final_selection"]["physical_hash"]==plan["physical_hash"],"OR boundary")
        tables["process_resources"][-4].update(add_seconds(dict(observer_wall_ns=e["overhead_wall_ns"],
                                                               observer_cpu_ns=e["overhead_cpu_ns"])))
        for label,left,right,lc,rc in (
            ("or_parent_supervision","start_ns","supervise_end_ns","start_cpu_ns","supervise_end_cpu_ns"),
            ("or_parent_publication","supervise_end_ns","end_ns","supervise_end_cpu_ns","end_cpu_ns")):
            tables["stage_resources"].append(add_seconds(ident|dict(branch="parent",phase=label,operation=label,
                start_ns=parent[left],end_ns=parent[right],wall_ns=parent[right]-parent[left],cpu_ns=parent[rc]-parent[lc],
                exclusive_wall_ns=parent[right]-parent[left],exclusive_cpu_ns=parent[rc]-parent[lc])))
    row=ident|quality(plan)|dict(receive_ns=origin,end_ns=parent["end_ns"],outer_wall_ns=parent["end_ns"]-origin,
        optimization_wall_ns=opt,dedicated_parent_cpu_ns=parent["parent_cpu_ns"],worker_cpu_ns=worker["cpu_ns"],
        guard_cpu_ns=guard["cpu_ns"],child_residual_ns=residual,
        outer_cpu_ns=parent["parent_cpu_ns"]+parent["child_cpu_ns"],
        cpu_scope="controller plus all reaped guard and child CPU",worker_cores=1,worker_physical_cores=1,
        worker_assigned_cpus=[worker["cpu"]],controller_assigned_cpus=[4],
        native_threads_per_worker=1,rss_peak_bytes=memory_peak,
        rss_scope="simultaneous sampled parent + guard/worker tree",status="PASS" if not parent["alarm"] else "FAIL")
    tables["trial_resources"].append(add_seconds(row))
    return row


def hybrid(tables, qrows):
    for scale,n in qrows.items():
        stages=[s for s in tables["stage_resources"] if s["method"]=="Q" and s["scale"]==scale]
        parts=Counter()
        wall=Counter()
        for s in stages:
            if s["phase"].startswith("classical"):
                label="A"
            elif s["phase"].startswith("mps"):
                label="B"
            else:
                label="unclassified_observed"
            parts[label]+=s["exclusive_cpu_ns"]
            wall[label]+=s["exclusive_wall_ns"]
        residual=n["outer_cpu_ns"]-parts["A"]-parts["B"]
        require(residual>=0,"Q exclusive classified CPU exceeds observed CPU")
        tables["hybrid_cpu_partition"].append(add_seconds(base("Q","measured",scale)|dict(
            classical_retained_cpu_ns=parts["A"], simulator_cpu_ns=parts["B"], hardware_dependent_cpu_ns=None,
            classical_retained_process_wall_sum_ns=wall["A"], simulator_process_wall_sum_ns=wall["B"],
            unclassified_cpu_ns=residual, observed_total_cpu_ns=n["outer_cpu_ns"],
            cpu_scope=n["cpu_scope"], hardware_dependent_status="no actual hardware/compile/communication exercised")))


def check_exclusive(tables):
    cpu=Counter()
    for stage in tables["stage_resources"]:
        cpu[stage["method"],stage["scale"]]+=stage["exclusive_cpu_ns"]
    for row in tables["trial_resources"]:
        if row["arm"]!="measured":
            continue
        residual=row["outer_cpu_ns"]-cpu[row["method"],row["scale"]]
        require(residual>=0,"exclusive instrumented CPU exceeds comparable outer scope")
        row.update(add_seconds(dict(inside_instrumented_stage_cpu_ns=cpu[row["method"],row["scale"]],
                                    outside_instrumented_stage_cpu_ns=residual)))


GAPS = [
    ("Routing途中の受理解", "OR", "正式Routingに候補コールバックなし。探索を変えず終端と既存チェック数を取得。",
     "内部受理解は対象外。必要なら別登録の同一履歴性検証。"),
    ("CPの途中の総活動・物理完成", "OR", "CPの既存コールバックD/W・目的段階のCP内部値のみ。既存の共通評価範囲だけ実活動を抽出。",
     "途中計画の追加物理完成は本工程の探索中には行わない。"),
    ("距離探索段階の待機と活動", "Q", "配車時刻・受付の物理評価前。Dは整数ODの距離探索目的。",
     "資源ごとの完成品質が必要なら事後完成を別工程に登録する。"),
    ("並列時点の他枝累積CPU", "Q", "枝内候補時計。同時点までの他枝CPUを外側試行の候補に配賦していない。",
     "同期イベントまたは外部のプロセスCPU時系列で明示的に取得する。"),
    ("共有親CPU・メモリの配賦", "Q", "波レベルで共有。試行ごとの合計には専用採択親CPUと対象4枝のみ。",
     "用途に応じて単独外側での同一計算条件検証または共有費用区分を決める。"),
    ("測定ファイルの保存I/Oの分離", "Q", "角度・測定値とMPS数値診断は同じ原子書込み。計測できたI/Oを未分類に保持。",
     "実機方式が決まれば記録仕様と保存対象を確定し、独立のI/Oを計測する。"),
    ("Qの波開始前の共有入力読込", "Q", "入力検証・OD読込は親で先に完了。波の受入境界外、工程CPUの試行別帰属なし。",
     "エンドツーエンド費用に共有初期化を含める場合は親の波準備専用区間を追加する。"),
    ("RSSの厳密ピーク・共有ページの専有", "OR/Q", "同時観測グループのRSS合計。欠測、Q枝単位と波単位、OR監督木の差を保持。",
     "PSS・cgroupピーク等が必要なら別の定義で補測。"),
    ("QPU変換後回路・実行・通信・故障と利用費", "Q", "実機移行方法に依存する処理Cは実行していない。SDK論理の数値のみ。",
     "実機を仮定した代用値は挿入せず、対象機と契約と観測条件を登録する。"),
    ("同一資源予算・正式分布・運用費", "OR/Q", "T000を各規模・方式で1件。Qの波、正式Qの波、ORの単一試行は実行環境が異なる。",
     "独立シード、ホスト負荷、計画期限、課金レートと必要精度を登録して反復。"),
]


def finish(tables, failures, out):
    order=Counter()
    tables["search_trace"].sort(key=lambda r:(r["method"],r["arm"],r["scale"],r["at_ns"]))
    for row in tables["search_trace"]:
        key=(row["method"],row["arm"],row["trial_id"])
        order[key]+=1
        row["observed_event_order"]=order[key]
    for target in NAMES:
        write_csv(target,tables[target],out)
    reg=tables["regression_check"]
    successes=sum(r["status"]=="PASS" for r in reg)
    q_complete=sum(t["status"]=="PASS" for t in tables["trial_resources"] if t["method"]=="Q")
    or_complete=sum(t["status"]=="PASS" for t in tables["trial_resources"] if t["method"]=="OR")
    overall="PASS" if len(reg)==successes==6 and q_complete==or_complete==6 and not failures else "FAIL"
    brief=[f"# 検証結果", "", f"**{overall}**。完了した予備外側試行はOR {or_complete}/6、Q {q_complete}/6。"
        f"対応する計測前後の検証は{successes}/6組がPASS。",""]
    brief += ["- Q の比較は保存済み正式T000も含み、全枝の候補銀行、反復・受付候補列、停止、局所ケース・角度・測定ファイル、採択計画を照合。",
              "- OR の方式比較は終端経路列、CP段階とコールバック数、共通評価と採択計画を比較。Routingの内部全列・CPの個別内部候補の対照は未取得。",
              "- OR予備の集約器は実験腕名のディレクトリを正式のrun ID形式として認識できず、集約された呼出回数を空欄にした。予備の公開ポインタにあるrun IDとJOB・公開ID、開始原記録、コミット済み結果、複製及びピンを照合し、元記録の回数を比較に用いた。",
              "- 正式採択計画のファイルSHA-256、物理ハッシュ、D、W、活動時間は検証済み詳細データのT000行とも照合。",
              "- 累積CPUは親と子の別時計、Qは波共有親と試行専用部分を分ける。各計測ルート内で工程の排他CPUと親の包含CPUの一致を検証。外側CPUに残る差は未分類。",
              "- 論理SDK深さは新規局所実行のSDK構造ハッシュと既存確認済み深さを照合。実機の課金や通信は観測範囲外。",
              "- 対照を含む外側計時は最小限の境界・RSS採取を両腕で行う。拘束を変えずに計測し、計測版と対照の差を補正モデルにしない。"]
    brief += ["","## 再集計の来歴","",
              f"- 集計スクリプトSHA-256 `{sha(Path(__file__))}`",
              f"- 詳細データ試行表SHA-256 `{sha(DETAIL_TRIALS)}`",
              f"- SDK論理深さ台帳SHA-256 `{sha(DEPTH)}`",
              f"- 計測前の登録SHA-256 `{sha(OUT/'experiment_manifest.json')}`"]
    brief+=["","## 不一致・未完了","","該当なし。" if not failures and successes==6 else "\n".join(
        f"- {s}" for s in failures + [str(r) for r in reg if r["status"]!="PASS"])]
    (out/"validation_report.md").write_text("\n".join(brief)+"\n")
    write_report(tables,overall,successes,q_complete,or_complete,out)
    return overall


def write_report(t,overall,successes,q_n,or_n,out):
    detail=[f"# 工程2　計算資源追加計測の予備検証","",f"**{overall}**。外側12試行の事前登録に対しOR {or_n}件、Q {q_n}件の完了を確認。"
            f"計測前後の回帰検証は{successes}/6組。","",
            "S1〜S3のT000を選び、正式登録の入力・固定B・シードを使った。Qの両腕は同じCPU割当の3外側並行波で実行し、ORと時間帯を分けた。",
            "ORは凍結科学ワーカーのC_Idualと実ガードを再利用。Qは正式Q-v7の枝・採択入口を再利用。正式分布と既存補足計測は別系列として保持した。",
            "既存のS2補足3試行からはQの工程分類と入れ子計時器の実装を参照した。集計値の併合は行っていない。OR-v2はこの比較の対象外。",
            "[事前登録と正式資産のハッシュ](experiment_manifest.json) · [実装・実行環境の記録](source_evidence/implementation_and_environment.json) · [計測仕様](measurement_spec.md)",
            "[正式計画の詳細データ](../or_v1_q_v7_details_20261203/validation_report.md) · "
            "[S2を中心とする関係主体・経済性の資料](../or_v1_q_v7_stakeholder_analysis_20261203/REPORT.md) · "
            "[S2の既存補足計測](../economic_supplementary_experiments_20261202_v1/REPORT.md)",
            "", "## 表A　計算資源の取得状況","",
            "| 項目 | OR-v1.5 | QAOA-v7.5 | 境界 | 検証結果 | 残存課題 |","|---|---|---|---|---|---|",
            "| 外側wall・CPU | 親＋子 | 枝合計＋試行専用親 | 受付〜検証・公開 | wallと累積CPUを別時計で確認 | Q共有親は波単位 |",
            "| 最適化wall | 計測版で探索開始・採択 | 計測版で最初の枝探索開始・親採択 | 単調時計の採択時点まで | 採択マークを公開計画と照合 | 対照は探索中の境界なし |",
            "| CPU割当・RSS | 親＋guard/worker | 枝同時サンプル・共有親含む波 | 論理CPU IDと物理コア、RSSの同時合計 | ORは監督最大値と照合、Qは欠測を明示 | 共有ページを含む、厳密なピークは未観測 |",
            "| 入出力・独立検証 | 入力IO、検証、出版の工程 | 枝IO、親の検証と公開 | 各プロセスの排他wall・CPU | 入れ子控除後の合計を照合 | Q波の事前入力は試行へ配賦できない |",
            "| 工程CPU・途中品質 | 既存CP候補とRouting終端 | 枝の反復・受付評価、試行最終 | 排他CPU・枝の候補評価時点 | 正式値・順序と照合 | Routing内部受理解と他枝同時累積は未取得 |",
            "| 計測負荷 | 対照差とワーカーの観測時間 | 対照差と全枝の観測時間 | 同一登録シード・同一割当 | 加算負荷と腕間の差を別記 | ホスト負荷・実行順を分離できない |",
            "| 量子回路・実機費用 | 適用外 | 論理回路と模擬投入 | 全4枝の実評価とshots | 局所・枝・外側の台帳が一致 | 実機変換、通信、課金は未取得 |","",
            "## 表B　工程別の計算資源","",
            "壁秒は同じ工程の各プロセス内の排他的区間の和。並列試行の実経過は trial_resources.csv の外側wall。割合の分母は各外側試行の確認した親・子CPU（Qの共有親は配賦しない）。",
            "", "| 規模 | 方式 | 工程 | 壁秒の和 | 排他CPU秒 | CPU比% |", "|---|---|---|---:|---:|---:|"]
    stage=defaultdict(Counter)
    roots={(r["method"],r["scale"]):r["outer_cpu_ns"] for r in t["trial_resources"] if r["arm"]=="measured"}
    for r in t["stage_resources"]:
        stage[r["scale"],r["method"],r["phase"]].update(cpu=r["exclusive_cpu_ns"],wall=r["exclusive_wall_ns"])
    for (scale,method,phase), v in sorted(stage.items()):
        n=roots.get((method,scale))
        if n:
            detail.append(f"| {scale} | {MEASURED_LABEL[method]} | {PHASE_LABELS.get(phase,phase)} | "
                          f"{v['wall']/1e9:.6f} | {v['cpu']/1e9:.6f} | {100*v['cpu']/n:.4f} |")
    for row in t["trial_resources"]:
        if row["arm"]=="measured":
            n=row["outside_instrumented_stage_cpu_ns"]
            detail.append(f"| {row['scale']} | {MEASURED_LABEL[row['method']]} | 計測工程外の未分類CPU | — | "
                          f"{n/1e9:.6f} | {100*n/row['outer_cpu_ns']:.4f} |")
    detail += ["","## 表C　量子実機移行時のCPU処理分類","",
        "| 規模 | 模擬B［CPU秒］ | 古典A［CPU秒］ | 実機依存C［CPU秒］ | 未分類［CPU秒］ |",
        "|---|---:|---:|---|---:|"]
    for row in t["hybrid_cpu_partition"]:
        detail.append(f"| {row['scale']} | {row['simulator_cpu_s']} | {row['classical_retained_cpu_s']} | 未取得 | {row['unclassified_cpu_s']} |")
    detail += ["", "Qの模擬CPU秒は実機QPU秒へ換算しない。A/Bは全4枝と試行専用の親区間、未分類はこの境界内の残差。共有親と子の起動終了は別境界で記録。",
        "", "| 規模 | 局所回数 | 最適化回路評価数 | 最終サンプル回数 | 総shots | 最大論理深さ |",
        "|---|---:|---:|---:|---:|---:|"]
    for row in t["quantum_resources"]:
        if row["arm"]=="measured" and row["grain"]=="outer":
            detail.append(f"| {row['scale']} | {row['local_calls']} | {row['optimization_executions']} | "
                          f"{row['final_executions']} | {row['shots']} | {row['max_depth_sdk_unmeasured']} |")
    detail += ["", "各局所計算は12配送先、2層、49論理量子ビット、1回1,000 shotsの最適化評価、10,000 shotsの最終抽出。",
        "", "## 表D　計測機能追加前後の整合性", "",
        "| 規模 | 方式 | 候補列・停止 | D/W | 採択計画 | 外側wall差［秒］ | CPU差［秒］ | RSS差［MiB］ | 判定 |",
        "|---|---|---|---|---|---:|---:|---:|---|"]
    diff={(r["method"],r["scale"]):r for r in t["measurement_overhead"]}
    for row in t["regression_check"]:
        r=diff.get((row["method"],row["scale"]),{})
        label=lambda k:"一致" if row.get(k) else "不一致または未確認"
        detail.append(f"| {row['scale']} | {PAIR_LABEL[row['method']]} | {label('comparable_candidate_order_stop_same')} | "
            f"{label('exact_D_W_same')} | {label('complete_physical_hash_same')} | "
            f"{r.get('outer_wall_delta_s','未取得')} | {r.get('outer_cpu_delta_s','未取得')} | "
            f"{r.get('rss_peak_delta_mib','未取得')} | {row['status']} |")
    detail += ["","差は計測版から対照を引いた単一ペアの観測値。計測器の観測時間はmeasurement_overhead.csvに別記。"
        "Q波全体のRSSは腕間で観測対象が異なるため、表のQは対象試行の活動ワーカー範囲。",
        "","## 表E　後続分析への利用可能性","",
        "| 分析 | 必要なデータ | 取得状況 | 算出可否と残存課題 |","|---|---|---|---|",
        "| 古典資源と品質 | CPU・wallとD/W/活動 | OR終端・CP・完成と、Q枝の既存評価点 | 記述可。Routing全候補は未取得 |",
        "| 量子資源と品質 | 全枝の回路・shotsと品質 | 局所、枝、外側。候補は枝累積 | 記述可。同資源条件の優位性は検証範囲外 |",
        "| OR-Toolsの処理費用 | 境界付きCPU・wall・RSS・価格 | 予備資源の取得 | 既存の料金式に条件付き入力可。実請求・頻度は別 |",
        "| QAOAの古典計算費用 | 排他A・配賦・料金 | 観測した残存候補、共有親別、未分類あり | 条件付き。移行依存・実機連携と配賦未確定 |",
        "| QPU利用費用の許容水準 | 既存便益、CPU費、予算 | 既存関連資料＋予備資源 | 既存経済条件の範囲で条件付き。実機費用は未観測 |",
        "| 経済性の成立領域 | 上記に加え実課金・運用便益 | 現時点は資源参照 | 実際の成立領域は不明 |",
        "| 形態Iへの還元 | 締切内可行率、資源予算、代替運用 | 予備の計時・探索履歴 | 条件候補を抽出可。目標値は形態IIIで決定 |","",
        "## 最終判定","","| 対象 | 判定 |","|---|---|",
        f"| 正式実装及び探索条件の維持 | {overall}（各規模T000の比較可能な範囲） |",
        "| 計算資源の比較可能性 | CONDITIONAL PASS（計測境界は揃えたが並行負荷とQ共有親配賦は別） |",
        "| 工程別CPU時間 | CONDITIONAL PASS（未分類を別記。Routing途中列は未取得） |",
        "| 古典処理とCPU模擬の分離 | CONDITIONAL PASS（観測したA/B、有用なC実機ログは今回未取得） |",
        "| 探索品質・資源の対応 | CONDITIONAL PASS（観測イベント。並列他枝の同時点累積は別） |",
        "| 経済性評価の充足 | CONDITIONAL PASS（既存条件で試算に使える予備値。実機・実課金等は不足） |",
        "| 形態Iの要求導出 | CONDITIONAL PASS（締切、計測、代替運用等の候補） |","",
        "## 後続計測範囲","",
        "方式や規模の資源分布を報告するなら、各規模・方式の独立シードによる反復を追加登録する。費用と締切で必要な精度を先に設定し、例えば平均CPUに対する相対MCSE 5%を内部計測精度の候補とする。",
        "初期計画は各規模・方式あたり5〜10の独立した計測版外側試行、3規模・2方式で計30〜60件。"
        "CPUとwallの標本SD、MCSE、欠測・失敗率を確認して必要数を定める。今回はT000の回帰まで。",
        "追加計測ではQの外側1件あたり4ワーカーコア、ORは1ワーカーコアを固定し、別に親・監督のコアを確保する。"
        "波や単独実行を事前固定し、対照との計時条件を合わせる。必要メモリの初期計画には同時RSSの観測範囲と正式資源ガードを用いる。"
        "正式全180試行の再実行へは移行していない。","",
        "### 今回の測定範囲から得た単位計画当たりの実績","",
        "| 規模 | 方式 | 外側実経過［秒］ | 観測CPU［CPU時］ | サンプルRSS最大［MiB］ |", "|---|---|---:|---:|---:|"]
    for r in t["trial_resources"]:
        if r["arm"]=="measured":
            wall=r["outer_wall_ns"]/1e9
            hours=r["outer_cpu_ns"]/3.6e12
            memory=f"{r['rss_peak_bytes']/2**20:.2f}" if r["rss_peak_bytes"] is not None else "未取得"
            detail.append(f"| {r['scale']} | {MEASURED_LABEL[r['method']]} | {wall:.3f} | {hours:.5f} | {memory} |")
    detail += ["", "この値は予約所要時間の保証ではない。Qの波の共有親・プール外区間は process_resources.csv で確認できる。","",
        "再生成は `python -B scripts/stage2_resource_pilot_20261203/analyze.py`。仕様・定義と個別記録は同ディレクトリのCSV、Markdown、rawのJSONを参照。"]
    (out/"REPORT.md").write_text("\n".join(detail)+"\n")


def main():
    parser=ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir",type=Path,default=OUT)
    out=parser.parse_args().output_dir
    out.mkdir(parents=True,exist_ok=True)
    tables=defaultdict(list)
    problems=[]
    qrows={}
    depths={r["sdk_structure_hash"]:int(r["sdk_depth_unmeasured"]) for r in read_csv(DEPTH)}
    runs={}
    for arm in ARMS:
        root=OUT/f"Q-{arm}"
        try:
            wave=read(root/"wave.json")
            peaks,wave_peak=q_memory(read(root/"rss.json"),arm,tables)
            scoped=sum(r["dedicated_parent_cpu_ns"] for r in wave["complete"].values())
            shared=dict(method="Q",arm=arm,scope="wave_parent_shared",
                pid=wave["parent_pid"],cpu_ns=wave["parent_cpu_ns"]-scoped,wall_ns=wave["end_ns"]-wave["start_ns"],
                wave_cpu_all_children_ns=wave["children_cpu_ns"],rss_peak_bytes=wave_peak)
            if arm=="measured":
                observer=read(root/"observer/parent.events.json")
                shared.update(observer_cpu_ns=observer["overhead_cpu_ns"],observer_wall_ns=observer["overhead_wall_ns"],
                              observer_scope="entire parent including dedicated publications")
            tables["process_resources"].append(add_seconds(shared))
        except (OSError,ValueError,KeyError) as error:
            wave=None
            problems.append(f"Q {arm} wave: {error}")
        for scale in SCALES:
            if wave is not None:
                try:
                    r=q_trial(arm,scale,root,wave,peaks,depths,tables)
                    runs["Q",arm,scale]=r
                    if arm=="measured":
                        qrows[scale]=r
                except (OSError,ValueError,KeyError) as error:
                    problems.append(f"Q {arm} {scale}: {error}")
            try:
                runs["OR",arm,scale]=or_trial(arm,scale,tables)
            except (OSError,ValueError,KeyError) as error:
                problems.append(f"OR {arm} {scale}: {error}")
    hybrid(tables,qrows)
    check_exclusive(tables)
    for row in tables["trial_resources"] + tables["memory_samples"] + tables["process_resources"]:
        for f in ("rss_bytes", "rss_peak_bytes"):
            if f in row:
                row[f.removesuffix("_bytes")+"_mib"] = (str(Decimal(row[f])/Decimal(2**20))
                                                       if row[f] is not None else None)
    for arm in ARMS:
        matching=[r for r in tables["process_resources"] if r["method"]=="Q" and r["arm"]==arm]
        shared=next((r for r in matching if r["scope"]=="wave_parent_shared"),None)
        branch=[r for r in matching if r["scope"]=="worker_scientific_call"]
        if shared and len(branch)==12:
            remaining=shared["wave_cpu_all_children_ns"]-sum(r["cpu_ns"] for r in branch)
            require(remaining>=0,"Q branch CPU exceeds reaped pool CPU")
            tables["process_resources"].append(add_seconds(dict(method="Q",arm=arm,
                scope="wave_children_outside_timed_branch_intervals",cpu_ns=remaining)))
    for method in ("OR","Q"):
        for scale in SCALES:
            try:
                r=regression(scale,method)
            except (OSError,ValueError,KeyError) as error:
                r=dict(method=method,scale=scale,status="UNKNOWN",reason=str(error))
            tables["regression_check"].append(r)
            if (method,"baseline",scale) not in runs or (method,"measured",scale) not in runs:
                continue
            a,b=(runs[method,x,scale] for x in ARMS)
            extra={f.removesuffix("_ns")+"_delta_ns": exact_difference(b[f],a[f]) for f in
                   ("outer_wall_ns","outer_cpu_ns","worker_cpu_ns","dedicated_parent_cpu_ns")}
            tables["measurement_overhead"].append(add_seconds(dict(method=method,scale=scale,
                trial_id=f"{scale}_T000",same_assigned_workers=a["worker_assigned_cpus"]==b["worker_assigned_cpus"],
                rss_peak_delta_bytes=exact_difference(b["rss_peak_bytes"],a["rss_peak_bytes"]),
                rss_peak_delta_mib=str(Decimal(b["rss_peak_bytes"]-a["rss_peak_bytes"])/Decimal(2**20))
                    if b["rss_peak_bytes"] is not None and a["rss_peak_bytes"] is not None else None,**extra)))
            measured_workers=[w for w in tables["process_resources"] if w["method"]==method and
                              w["arm"]=="measured" and w.get("scale")==scale and w["scope"]=="worker_scientific_call"]
            tables["measurement_overhead"][-1].update(add_seconds(dict(
                measured_worker_observer_cpu_ns=sum(w["observer_cpu_ns"] for w in measured_workers),
                measured_worker_observer_wall_ns=sum(w["observer_wall_ns"] for w in measured_workers))))
    tables["resource_measurement_gaps"]=[dict(metric=m,method=w,current_limit=l,follow_up=f) for m,w,l,f in GAPS]
    return 0 if finish(tables,problems,out)=="PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
