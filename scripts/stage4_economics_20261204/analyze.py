"""Reproduce Stage 4 economic scenarios using the saved physical plans."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from csv import DictReader, DictWriter
from decimal import Decimal, localcontext
from fractions import Fraction as F
from hashlib import file_digest
from pathlib import Path
from statistics import mean
from math import ceil
import json
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
from report import write_reports

ROOT = Path(__file__).resolve().parents[2]
GROUP = ROOT / "output/iterative_d3"
OR = GROUP / "formal_J30_grouped_v7_20261126"
Q = GROUP / "qaoa_comparison_v7_common_reception_20261201"
DETAIL = GROUP / "or_v1_q_v7_details_20261203"
STAKE = GROUP / "or_v1_q_v7_stakeholder_analysis_20261203"
PILOT = GROUP / "or_v15_q_v75_resource_pilot_20261203"
STAGE3 = GROUP / "or_v1_q_v7_resource_quality_20261204"
OLD = ROOT / "output/thesis_discussion_economics_20261202_or_v1_q_v7"
OUT = GROUP / "or_v1_q_v7_economics_20261204"
SCALES = {"S1":(1000,10,2), "S2":(2000,20,4), "S3":(4000,40,8)}
METHODS = ("OR-v1","Q-v7")
N, K, H, R = 365, 1, 3, F(5,100)
RATE_DEV, MO_OR, MO_Q, MAINT = 1271400, 4, 6, F(78,1000)
I_OR, I_Q = RATE_DEV*MO_OR, RATE_DEV*MO_Q
DI = I_Q-I_OR
DF = DI*MAINT
A_B = {"A":"8:00固定", "B":"第1便受付開始"}
PAY = {"1":"時間給を反映", "2":"所得維持・勤務時間を調整", "3":"勤務・所得維持・余裕に充当"}
OPS = ("D_km","W_min","activity_h","pre_h","break_h","confinement_0800_h","confinement_first_h","completion_mean_s")
CANON = {
    OR: "MANIFEST.json MIRROR_BINDING.json method_execution/C_Idual/COMPLETE.json",
    Q: "DESIGN.json REGISTRATION.json OBSERVATIONS.csv VERIFICATION.json",
    DETAIL: "experiment_manifest.json trial_metrics.csv validation_report.md",
    STAKE: "REPORT.md analysis_metrics.csv sources.md assumptions.csv",
    PILOT: "experiment_manifest.json trial_resources.csv hybrid_cpu_partition.csv quantum_resources.csv regression_check.csv measurement_spec.md validation_report.md",
    STAGE3: "analysis_manifest.json REPORT.md data_dictionary.md formal_plan_quality.csv formal_resource_boundaries.csv table04_cpu_partition.csv table04b_q_cpu_composition.csv table05_quality_business_metrics.csv table06_economic_inputs.csv table02c_quantum_formal_trials.csv table03c_formal_same_route_pairs.csv table03c_formal_hybrid_statistics.csv table03_hybrid_stage_quality.csv data_gaps.csv validation_report.md",
    OLD: "REPORT.md economic_parameters.json economic_parameter_sources.csv economic_results_s2.csv cost_trial_references_s2.csv input_manifest.json inputs/notion_public_sources.md",
}


def check(condition, label):
    if not condition:
        raise ValueError(str(label))


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def rows(path):
    with path.open(encoding="utf-8-sig", newline="") as file:
        yield from DictReader(file)


def sha(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def rel(path):
    return str(path.relative_to(ROOT))


def exact(row, key):
    return F(row.get(key+"_exact") or row[key])


def groups(rows, *keys):
    result=defaultdict(list)
    for row in rows:
        result[tuple(row[k] for k in keys)].append(row)
    return result


def write_csv(path, entries):
    columns=list(dict.fromkeys(k for r in entries for k in r))
    exacts={k for r in entries for k,v in r.items() if isinstance(v,F)}
    fields=[x for k in columns for x in ([k,k+"_exact"] if k in exacts else [k])]
    with path.open("w",encoding="utf-8",newline="") as f:
        w=DictWriter(f,fieldnames=fields,lineterminator="\n")
        w.writeheader()
        with localcontext() as ctx:
            ctx.prec=40
            for row in entries:
                out={}
                for k,v in row.items():
                    if isinstance(v,F):
                        out[k]=str(Decimal(v.numerator)/Decimal(v.denominator))
                        out[k+"_exact"]=str(v)
                    else:
                        out[k]=v
                w.writerow(out)


def adopted(source, checks):
    dm=read(DETAIL/"experiment_manifest.json")
    sm=read(STAGE3/"analysis_manifest.json")
    for p,digest in source.items():
        path=ROOT/p
        if path.parent in (DETAIL,STAGE3):
            manifest=dm if path.parent==DETAIL else sm
            expected=manifest["output_sha256"].get(path.name)
            if expected:
                check(digest==expected,p)
    plans={(r["method"],r["scale"],r["trial_id"]):r for r in dm["trials"]}
    metrics={(r["method"],r["scale"],r["trial_id"]):r for r in rows(DETAIL/"trial_metrics.csv")}
    or_public=read(OR/"method_execution/C_Idual/COMPLETE.json")
    q_public=read(Q/"VERIFICATION.json")
    qr=read(Q/"REGISTRATION.json")
    orreg=read(OR/"MANIFEST.json")
    check(or_public["manifest_sha256"]==source[rel(OR/"MANIFEST.json")] and or_public["method"]=="C_Idual"
          and q_public["status"]=="PASS" and q_public["trials"]==90 and q_public["branches"]==360
          and qr["design_sha256"]==source[rel(Q/"DESIGN.json")],"formal anchors")
    quality=[]
    for r in rows(STAGE3/"formal_plan_quality.csv"):
        k=tuple(r[j] for j in ("method","scale","trial_id"))
        ordm=plans[k]
        detail=metrics[k]
        path, receipt = ROOT/ordm["plan_path"],ROOT/ordm["receipt_path"]
        dig=sha(path)
        receipt_sha=sha(receipt)
        check(r["plan_sha256"]==detail["plan_sha256"]==ordm["plan_sha256"]==dig and
              r["physical_hash"]==ordm["physical_hash"] and receipt_sha==ordm["receipt_sha256"],k)
        if k[0]=="OR-v1":
            check(path.is_relative_to(OR) and or_public["trials"][k[2]]==receipt_sha and
                  ordm["registered_method"]=="C_Idual", k)
        else:
            pub=read(receipt)
            check(path.is_relative_to(Q) and ordm["registered_method"]=="D_quantum_common_reception_p2_v7" and
                  pub["branch_count"]==4 and pub["plan_sha256"]==dig and pub["physical_hash"]==r["physical_hash"],k)
        source[rel(path)],source[rel(receipt)]=dig,receipt_sha
        m=dict(method=k[0],scale=k[1],trial_id=k[2],physical_hash=r["physical_hash"],plan_sha256=dig,
               break_h=F(detail["break_s"])/3600)
        m.update({j:exact(r,j) for j in OPS if j!="break_h"})
        check(m["D_km"]==F(detail["distance_km_exact"]) and m["W_min"]==F(detail["waiting_s"])/60
              and m["activity_h"]==F(detail["activity_s"])/3600,k)
        quality.append(m)
    by=groups(quality,"scale","method")
    check(len(quality)==len(metrics)==len(plans)==180 and all(len(v)==30 for v in by.values()),"formal roster")
    check(all(len({r["physical_hash"] for r in by[s,"OR-v1"]})==1 for s in SCALES),"OR physical references")
    means={k:{m:mean(x[m] for x in v) for m in OPS} for k,v in by.items()}
    comp=list(rows(STAGE3/"table05_quality_business_metrics.csv"))
    for x in comp:
        s,metric=x["scale"],x["metric"]
        if metric in OPS:
            a,b=means[s,"OR-v1"][metric],means[s,"Q-v7"][metric]
            check((a,b,b-a)==tuple(exact(x,c) for c in ("OR_v1","Q_v7","Q_minus_OR")),(s,metric))
    qt=list(rows(STAGE3/"table02c_quantum_formal_trials.csv"))
    qobs={r["trial_id"]:r for r in rows(Q/"OBSERVATIONS.csv") if r["method"]=="D_quantum_common_reception_p2_v7"}
    for r in qt:
        raw=qobs[r["trial_id"]]
        check(int(r["shots"])==int(raw["shots"]) and int(r["local_calls"])==int(raw["local_calls"])==40 and
              int(r["quantum_branches"])==4 and
              (int(r["optimization_eval"])+int(r["final_eval"]), int(r["training_shots"])+int(r["final_shots"]))==
              (int(r["circuits"]),int(r["shots"])), r["trial_id"])
    check(len(qt)==len(qobs)==90 and sum(int(r["circuits"]) for r in qt)==87330
          and sum(int(r["shots"]) for r in qt)==119730000,"formal Q resources")
    checks.update(formal_plans=len(quality),formal_quantum_trials=len(qt),formal_quantum_shots=119730000)
    return means, by, groups(qt,"scale"), dm, sm, orreg


def pilot_checks(checks):
    trial={(r["method"],r["scale"],r["arm"]):r for r in rows(PILOT/"trial_resources.csv")}
    partition={r["scale"]:r for r in rows(PILOT/"hybrid_cpu_partition.csv")}
    reg=list(rows(PILOT/"regression_check.csv"))
    check(len(trial)==12 and len(reg)==6 and all(r["status"]=="PASS" for r in reg),"pilot replay")
    s3=groups(rows(STAGE3/"table04_cpu_partition.csv"),"scale","metric")
    for scale in SCALES:
        a,b,u=(F(partition[scale][x]) for x in ("classical_retained_cpu_s","simulator_cpu_s","unclassified_cpu_s"))
        check(a+b+u==F(trial["Q",scale,"measured"]["outer_cpu_s"]),scale)
        for metric,p in (("total_cpu","outer_cpu_s"),("outer_wall","outer_wall_s"),("rss_peak","rss_peak_mib")):
            [row]=s3[scale,metric]
            check(tuple(exact(row,k) for k in ("OR_v15","QAOA_v75"))==
                  tuple(F(trial[code,scale,"measured"][p]) for code in ("OR","Q")), (scale,metric))
        for key,value in (("classified_classical_cpu",a),("simulator_cpu",b),("unclassified_cpu",u)):
            [row]=s3[scale,key]
            check(exact(row,"QAOA_v75")==value,(scale,key))
    checks["pilot_trials"]=len(trial)
    return trial,partition


def measure_plan(plan):
    trips, breaks=plan["trips"],plan["breaks"]
    first={t["vehicle_id"]:t["actual_reception_s"] for t in trips if t["trip_no"]==1}
    ends=dict(first)
    for t in trips:
        ends[t["vehicle_id"]]=max(ends[t["vehicle_id"]],t["return_s"])
    for b in breaks:
        ends[b["vehicle_id"]]=max(ends[b["vehicle_id"]],b["end_s"])
    activity=sum(t["return_s"]-t["departure_s"]+t["loading_s"]+t["waiting_s"] for t in trips)
    activity-=sum(b["end_s"]-b["start_s"] for b in breaks if b["trip_no"] is not None)
    return dict(D_km=F(plan["D_exact"]),W_min=F(plan["W_exact"]),activity_h=F(activity,3600),
        pre_h=F(sum(v-28800 for v in first.values()),3600),break_h=F(sum(b["end_s"]-b["start_s"] for b in breaks),3600),
        confinement_0800_h=F(sum(v-28800 for v in ends.values()),3600),
        confinement_first_h=F(sum(ends[v]-start for v,start in first.items()),3600),
        completion_mean_s=mean(F(v["service_end_s"]) for t in trips for v in t["visits"]))


def replay_reception(dm,sm,orreg,q_trials,source,checks):
    # Registered analysis rule: retain each branch's official last adopted initial-reception
    # incumbent (or B). Compare one incumbent per outer trial by W, then lower branch ID.
    mirror=Path(read(OR/"MIRROR_BINDING.json")["execution_view"])
    src=mirror/"src/kmd_toc/grouped_loading_v2/model.py"
    sys.path.insert(0,str(ROOT/"scripts"))
    from extract_or_v1_q_v7_details import load_evaluator
    model,independent,recheck,decode_routes,load_problem,load_policy=load_evaluator(mirror)
    check(Path(model.__file__)==src,"frozen evaluator")
    source[rel(src) if src.is_relative_to(ROOT) else str(src)]=sha(src)
    duty=load_policy() | {"loading_s":orreg["grouped_conditions"]["loading_s"]}
    trials, branches = [], []
    evaluations=0
    by_phase=groups(rows(STAGE3/"table03_hybrid_stage_quality.csv"),"scale","stage")
    prior=groups(rows(STAGE3/"table03c_formal_hybrid_statistics.csv"),"scale","phase","metric")
    for scale,input_row in dm["input_by_scale"].items():
        base_path=ROOT/input_row["fixed_initial_path"]
        check(sha(base_path)==input_row["fixed_initial_sha256"],scale)
        source[rel(base_path)]=sha(base_path)
        base=read(base_path)
        problem=load_problem(str(ROOT/input_row["input_path"]),orreg["configuration"]["rest_options"])
        check((problem.fingerprint,problem.od.fingerprint)==(input_row["problem_hash"],input_row["od_hash"]),scale)
        route=decode_routes(base["routes"])
        cache={tuple(base["calls_s"]):base}
        ref=measure_plan(base)
        for r in q_trials[scale,]:
            trial=r["trial_id"]
            attempts=[]
            for branch in range(4):
                path=Q/"p2/trials"/trial/f"branch_{branch}/RESULT.json"
                dig=sha(path)
                check(sm["sources"][rel(path)]==dig,(trial,branch))
                source[rel(path)]=dig
                rec=read(path)
                end=rec["completion"]
                check(end["initial_physical_hash"]==base["physical_hash"],(trial,branch))
                indexed=[(i,c) for i,c in enumerate(end["candidates"],1) if c["kind"]=="initial_reception"]
                check(all(c["route_hash"]==rec["route_generation"]["initial_route_hash"] for _,c in indexed),(trial,branch))
                idx,c=next(((i,c) for i,c in reversed(indexed) if c.get("adopted")), (0,{
                    "D_exact":base["D_exact"],"W_exact":base["W_exact"],"physical_hash":base["physical_hash"],"calls":base["calls_s"]}))
                row=dict(scale=scale,trial_id=trial,branch=branch,candidate_index=idx,source_path=rel(path),
                         source_sha256=dig,calls=tuple(c["calls"]),physical_hash=c["physical_hash"],D_km=F(c["D_exact"]),W_min=F(c["W_exact"]),
                         W_saved_from_B_min=ref["W_min"]-F(c["W_exact"]),added_shots=0,added_circuits=0)
                check(row["D_km"]==ref["D_km"], (trial,branch,"fixed distance"))
                attempts.append(row)
                branches.append(row)
            selected=min(attempts,key=lambda x:(x["W_min"],x["branch"]))
            c=selected["calls"]
            if c not in cache:
                plan=model.evaluate(problem,route,c,duty)
                jobs=independent(problem,plan)
                recheck(plan,jobs,{b.berth_id:(b.opening_s,b.closing_s) for b in problem.berths},duty,
                        problem.rest_options,problem.depot.depot_id)
                cache[c]=plan
                evaluations+=1
            plan=cache[c]
            check(plan["physical_hash"]==selected["physical_hash"] and
                  measure_plan(plan)["W_min"]==selected["W_min"] and plan["feasible"],trial)
            row=selected | measure_plan(plan)
            if trial.endswith("T000"):
                phase=by_phase[scale,"initial_reception"]
                row.update(selected_branch_observed_cpu_s=exact(next(x for x in phase if x["branch"]==str(row["branch"])),"process_cpu_interval_s"),
                           all4_observed_window_cpu_s=sum(exact(x,"process_cpu_interval_s") for x in phase),
                           cpu_scope="工程2の距離探索終端〜初期受付終端の枝CPU。独立システムの総費用は未取得")
            trials.append(row)
        [old]=prior[scale,"initial_reception","W_min_reduced"]
        from_branches=[r["W_saved_from_B_min"] for r in branches if r["scale"]==scale]
        check(len(from_branches)==120 and mean(from_branches)==exact(old,"mean"),scale)
    checks.update(reception_traces=len(branches),reception_outer_plans=len(trials),deterministic_distinct_replays=evaluations)
    return trials,branches


def cost_parameters():
    raw=read(OLD/"economic_parameters.json")["parameters"]
    values={key:F(r["exact"]) for key,r in raw.items() if r.get("exact") is not None}
    check(values["labor_cost_jpy_per_hour"]==values["wage_jpy_per_hour"]*values["monthly_labor_cost_jpy"]/
          values["monthly_cash_wage_jpy"], "labor reference")
    check(values["distance_cost_jpy_per_km"]==values["energy_kwh_per_km"]*
          (values["electricity_base_jpy_per_kwh_tax_included"]+values["fuel_adjustment_jpy_per_kwh"]+
           values["renewable_levy_jpy_per_kwh"])/values["electricity_tax_factor"],"energy reference")
    check(tuple(values[k] for k in ("planning_days_per_year","adopted_plans_per_day","classical_trials_per_plan","hybrid_trials_per_plan"))
          ==(N,1,K,K),"annual base")
    return values


def cost_tables(prices, pilot, partition, q_trials, tables, checks):
    def p(key):
        return prices[key]

    fx=p("fx_jpy_per_usd")
    cpu=p("fargate_vcpu_usd_per_hour")
    mem=p("fargate_memory_usd_per_gb_hour")
    task_hour=(p("fargate_vcpu")*cpu+p("fargate_memory_gb")*mem)*fx
    shots_use, history, costs, annual = [],[],[],{}
    old=groups(rows(OLD/"cost_trial_references_s2.csv"),"series","model")
    for scale in SCALES:
        a,b=[pilot[k,scale,"measured"] for k in ("OR","Q")]
        o,q_sim=[F(x["outer_wall_s"]) for x in (a,b)]
        min_bill=p("fargate_min_billing_seconds")
        os,qs=(max(min_bill,ceil(t)) for t in (o,q_sim))
        co,cq=task_hour*os/3600,task_hour*qs/3600
        annual[scale]=co
        v=partition[scale]
        measured=[F(a["outer_cpu_s"]),F(b["outer_cpu_s"]),F(v["classical_retained_cpu_s"]),
                  F(v["simulator_cpu_s"]),F(v["unclassified_cpu_s"])]
        usage=q_trials[scale,]
        volume=dict(scale=scale,n_outer=len(usage))
        for k in ("optimization_eval","final_eval","circuits","training_shots","final_shots","shots","local_calls"):
            volume[k+"_mean"]=mean(F(u[k]) for u in usage)
        shots_use.append(volume)
        def pair(label,scope,unit,or_value,q_value,basis,q_expr=None,or_expr=None):
            delta=None if or_value is None or q_value is None else q_value-or_value
            costs.append(dict(scale=scale,scope=scope,cost_or_metric=label,unit=unit,OR_Tools=or_value,QAOA=q_value,
                              Q_minus_OR=delta,OR_formula=or_expr,Q_formula=q_expr,basis=basis))
        pair("初期開発","base_partial","円",I_OR,I_Q,"JUASの回帰係数×4/6人月を仮定")
        pair("年間保守","base_partial","円／年",I_OR*MAINT,I_Q*MAINT,"開発費×年7.8%を仮定")
        pair("年等価初期投資","base_partial","円／年",I_OR/annuity(H,R),I_Q/annuity(H,R),"NPVへは初期投資を一度だけ算入")
        pair("共通クラウド基盤","target_unknown","円／年",None,None,"同額の共通部分は増分から相殺","F_common","F_common")
        pair("実機連携追加","target_unknown","円",None,None,"別途必要な連携投資の見積未取得","I_extra")
        pair("その他追加固定費","target_unknown","円／年",None,None,"契約、監視、障害対応等","F_extra")
        pair("現行の労働とは別の計算資源合計","pilot_T000","CPU秒",*measured[:2],"OR親子。Q計測は量子回路シミュレーションを含む")
        pair("分類A 古典計算処理","pilot_T000","CPU秒",None,measured[2],"残ることが想定される分類済み工程。Qの課金秒は未取得")
        pair("分類B シミュレーション固有","pilot_T000","CPU秒",None,measured[3],"将来の古典計算費用の算入範囲外")
        pair("未分類","pilot_T000","CPU秒",None,measured[4],"共有親とは別。配賦せず")
        pair("現行実経過","pilot_T000","秒",o,q_sim,"受付〜公開のホストの単調時計。Qは現在のシミュレーション")
        pair("同時観測RSS最大","pilot_T000","MiB",F(a["rss_peak_mib"]),F(b["rss_peak_mib"]),"OR監督木／Q活動ワーカー")
        pair("探索ワーカー割当","pilot_T000","物理コア",int(a["worker_cores"]),int(b["worker_cores"]),"親コアは別。課金用vCPU割当との交換率は未計測")
        pair("課金秒の形式的代入","public_proxy_current_sim","秒／タスク",os,qs,"T000壁秒を代入し60秒下限・1秒丸め。実際はイメージ取得〜停止")
        pair("CPU・メモリ従量の形式的換算","public_proxy_current_sim","円／試行",co,cq,
             "東京Linux 4 vCPU・8 GiB共通の公開単価とT000の壁秒を使用。配備性能・実請求は未検証")
        pair("直接CPU秒単価による参考","direct_resource_scenario","円／試行",measured[0]*cpu*fx/3600,measured[2]*cpu*fx/3600,
             "公開vCPU秒単価をCPU秒に形式適用。メモリ・共有親・予約・運用なし。従量請求と別")
        pair("常時割当の額面参考","always_on_list_rate","円／年",task_hour*8760,task_hour*8760,
             "共通4 vCPU・8 GiBを24時間×365日フル単価。予約・SaaSは別、実利用率は仮定しない")
        pair("予約又は利用コミットメント","target_unknown","円／年",None,None,"契約期間・利用枠・超過料金が未確定",
             "C_reserved_Q","C_reserved_OR")
        pair("実機構成CPU・メモリ","target_unknown","円／試行",None,None,"実測課金境界・割当が未確定","c_Q","c_OR")
        pair("仮の同額古典計算費（基準）","base_partial","円／試行",co,co,"ORの公開料金参考額を両方式に置く感度の起点")
        pair("QPU費","target_unknown","円／試行",None,None,"OR適用外。Qは未知変数","q")
        pair("年間計算費（記号式）","target_unknown","円／年",None,None,"実機システムとOR。kは両方式に適用","N*k*(c_Q+q)","N*k*c_OR")
        pair("年間計算費 q=0・Δc=0","base_partial","円／年",N*K*co,N*K*co,"条件付き参照点。将来費用未取得")
        pair("年間情報処理費 q=0・Δc=0","base_partial","円／年",N*K*co+I_OR*MAINT,N*K*co+I_Q*MAINT,
             "保守＋同額計算の部分小計。共通基盤・その他費用は別")
        for name,shot,reserve in (("Cepheus","cepheus_shot_usd","cepheus_reservation_usd_per_hour"),
                                  ("Emerald","emerald_shot_usd","emerald_reservation_usd_per_hour")):
            per_shot=volume["shots_mean"]*p(shot)*fx
            per_task=volume["circuits_mean"]*p("braket_task_usd")*fx
            value=per_shot+per_task
            pair(name+" オンデマンド","public_QPU_reference","円／試行",None,value,
                 "正式30試行・全4枝平均。1回路評価=1課金タスクを仮置き。実機での実行可能性未検証")
            pair(name+" shots分のみ","public_QPU_reference","円／試行",None,per_shot,
                 "同じshotsを維持した場合の可変項。タスク分は別。予約料金には合算しない")
            pair(name+" 予約","public_QPU_reference","円／予約時",None,p(reserve)*fx,
                 "実機占有予約の時間料金。試行当たり予約利用時間は未取得")
            history.append(dict(scale=scale,device=name,shots_charge_jpy=per_shot,task_charge_jpy=per_task,
                                reference_jpy_per_trial=value,one_task_per_circuit=True))
            if scale=="S2":
                vals=[F(r["cost_jpy"]) for rr in old.values() for r in rr if name.lower() in r["model"].lower()]
                check(len(vals)==30 and abs(mean(vals)-value)<F(1,10**6),(name,"stored historic bill"))
        pair("IBM Pay-As-You-Go 開始単価","public_QPU_reference","円／課金秒",None,p("ibm_payg_usd_per_minute")*fx/60,
             "標準QPU、公開開始単価。実課金秒は未取得")
    tables.update(table02_system_costs=costs,quantum_charge_inputs=shots_use,public_qpu_references=history)
    checks["formal_billing_reference_matches"]=2
    return annual,task_hour


def paid(m,start):
    return m["confinement_0800_h" if start=="A" else "confinement_first_h"]-m["break_h"]


def benefit(a,b,start,pay,wage,loaded,energy,alpha=F(1)):
    h=paid(a,start)-paid(b,start)
    realized=h*alpha if pay=="1" else F(0)
    energy_gain=(a["D_km"]-b["D_km"])*energy
    labor=loaded*realized
    return dict(paid_hours_saved=h,paid_hours_OR=paid(a,start),paid_hours_Q=paid(b,start),
                monetized_hours_saved=realized,labor_saving_jpy_day=labor,vehicle_saving_jpy_day=energy_gain,
                B_jpy_day=labor+energy_gain,B_jpy_year=N*(labor+energy_gain),
                driver_income_Q_minus_OR_jpy_day=-wage*realized,
                model_confinement_Q_minus_OR_h=b["confinement_0800_h" if start=="A" else "confinement_first_h"]-
                                                  a["confinement_0800_h" if start=="A" else "confinement_first_h"])


def annuity(h,r):
    return sum(F(1)/(1+r)**t for t in range(1,h+1))


def integration(b,n=N,k=K,i=DI,f=DF,h=H,r=R,dc=F(0),q=F(0),energy=F(0),labor=F(1)):
    a=annuity(h,r)
    g=n*b-f-n*k*(dc+q)
    min_b=(i/a+f)/n+k*(dc+q)
    qmax=(n*b-f-i/a)/(n*k)-dc
    imax=a*g
    min_hours=(min_b-energy)/labor
    check(a*(n*b-f-n*k*(dc+qmax))-i==0 and a*(n*min_b-f-n*k*(dc+q))-i==0
          and a*g-imax==0,"NPV threshold algebra")
    return dict(annual_pure_benefit_jpy=g,npv_jpy=imax-i,annuity=a,q_max_jpy_per_trial=qmax,
                initial_max_jpy=imax,minimum_B_day_jpy=min_b,minimum_B_year_jpy=n*min_b,
                minimum_labor_equivalent_hours=min_hours,q_zero_sign="成立" if a*(n*b-f-n*k*dc)-i>=0 else "不成立")


def evaluation(prices, means, cpu_proxy, tables, checks):
    w,l,e=(prices[k] for k in ("wage_jpy_per_hour","labor_cost_jpy_per_hour","distance_cost_jpy_per_km"))
    ops, threshold, absolute, sens = [],[],[],[]
    for scale in SCALES:
        a,b=[means[scale,x] for x in METHODS]
        cpu=cpu_proxy[scale]
        for start in A_B:
            for pay in PAY:
                x=benefit(a,b,start,pay,w,l,e)
                ident=dict(scale=scale,start_condition=start,work_start=A_B[start],salary_scenario=pay,salary=PAY[pay])
                ops.append(ident | x)
                y=integration(x["B_jpy_day"],energy=x["vehicle_saving_jpy_day"],labor=l)
                threshold.append(ident | x | y | dict(q_assumed=0,delta_classical_assumed=0,delta_initial_jpy=DI,
                    delta_annual_fixed_jpy=DF,annual_days=N,trials_per_day=K,horizon_years=H,real_discount_rate=R,
                    additional_labor_equivalent_hours=y["minimum_labor_equivalent_hours"]-x["monetized_hours_saved"]))
                equal_info=[i*MAINT+N*K*cpu for i in (I_OR,I_Q)]
                power=[N*m["D_km"]*e for m in (a,b)]
                payroll=[N*paid(m,start)*l if pay=="1" else None for m in (a,b)]
                subtotal=[info+v+(p or 0) for info,v,p in zip(equal_info,power,payroll)]
                scope="保守・同額計算・走行電力"+("・休憩控除後のモデル労働費" if pay=="1" else "。同額維持の絶対労働費は未取得")
                check(subtotal[0]-subtotal[1]==y["annual_pure_benefit_jpy"],(scale,start,pay))
                amounts=[
                    ("初期投資","円",I_OR,I_Q,"開発部分"),
                    ("年間情報処理費","円／年",*equal_info,"保守＋同額計算参考、q=0。基盤・実機連携費等は別"),
                    ("年間労働費","円／年",*payroll,"時間給=休憩控除後×平均労働費用。所得維持の絶対額は未取得"),
                    ("年間車両走行電力費","円／年",*power,"車両運行費のうち距離比例電力のみ"),
                    ("その他の費用","円／年",None,None,"支払・車両固定費・実機連携費等の個別見積未取得"),
                    ("年間費用小計","円／年",*subtotal,scope),
                    ("年間追加経済的便益","円／年",F(0),x["B_jpy_year"],"OR相対指標"),
                    ("年間純便益","円／年",F(0),y["annual_pure_benefit_jpy"],"OR相対指標、初期開発は期首"),
                    ("増分NPV","円",F(0),y["npv_jpy"],"OR相対指標、q=0・Δc=0"),
                ]
                for item,unit,ov,qv,basis in amounts:
                    delta=qv-ov if ov is not None and qv is not None else (
                        F(0) if item=="年間労働費" and pay!="1" else None)
                    absolute.append(ident | dict(item=item,unit=unit,OR_Tools=ov,QAOA=qv,Q_minus_OR=delta,basis=basis))
    # Sensitivity is one factor at a time around S2, B, pay-as-hours.
    a,b=[means["S2",m] for m in METHODS]
    base=benefit(a,b,"B","1",w,l,e)
    anchor=integration(base["B_jpy_day"],energy=base["vehicle_saving_jpy_day"],labor=l)
    variations={
        "勤務開始": [("A",{"start":"A"}),("B",{"start":"B"})],
        "給与": [(x,{"pay":x}) for x in PAY],
        "費用反映率": [(str(x),{"alpha":x}) for x in (F(0),F(1,4),F(1,2),F(3,4),F(1))],
        "初期追加投資": [(str(x),{"i":DI*x}) for x in (F(1,2),F(1),F(2))],
        "年間追加固定費": [(str(x),{"f":DF*x}) for x in (F(1,2),F(1),F(2))],
        "評価期間": [(str(x),{"h":x}) for x in (1,3,5)],
        "年間稼働日数": [(str(x),{"n":x}) for x in (250,365)],
        "日次試行回数": [(str(x),{"k":x}) for x in (1,2,4)],
        "QPU費": [(str(x),{"q":x}) for x in (F(0), max(F(0),anchor["q_max_jpy_per_trial"]/2),
                                    max(F(0),anchor["q_max_jpy_per_trial"]), max(F(0),anchor["q_max_jpy_per_trial"])+1000)],
    }
    for factor,series in variations.items():
        for value,changes in series:
            args=dict(n=N,k=K,i=DI,f=DF,h=H,r=R,dc=F(0),q=F(0))
            args.update({k:v for k,v in changes.items() if k in args})
            start,pay,alpha=changes.get("start","B"),changes.get("pay","1"),changes.get("alpha",F(1))
            x=benefit(a,b,start,pay,w,l,e,alpha)
            x["B_jpy_year"]=args["n"]*x["B_jpy_day"]
            y=integration(x["B_jpy_day"],**args,energy=x["vehicle_saving_jpy_day"],labor=l)
            sens.append(dict(scale="S2",factor=factor,level=value,start=start,pay=pay,alpha=alpha,**args) | x | y)
    legacy=[]
    for row in rows(OLD/"economic_results_s2.csv"):
        start="B" if row["condition"]=="勤務開始調整可能" else "A"
        times=a["activity_h"]-b["activity_h"]+(a["pre_h"]-b["pre_h"] if start=="A" else 0)
        old=l*times+base["vehicle_saving_jpy_day"]
        new=benefit(a,b,start,"1",w,l,e)
        check(old==exact(row,"B_jpy") and l*times==exact(row,"B_time_jpy")
              and base["vehicle_saving_jpy_day"]==exact(row,"B_distance_jpy"), start)
        check(new["paid_hours_saved"]-times==F(1,16),(start,"remaining paid time difference"))
        legacy.append(dict(start_condition=start,old_hours=times,new_hours=new["paid_hours_saved"],
                           old_B_jpy_day=old,new_B_jpy_day=new["B_jpy_day"],difference_jpy_day=new["B_jpy_day"]-old,
                           boundary="旧は活動（Aのみ＋受付前）と電力のみ。CPU控除額0。新旧差はその他時間差"))
    checks.update(threshold_identities=len(threshold)+len(sens),legacy_benefit_matches=len(legacy))
    tables.update(table03_operational_benefits=ops,table04_cost_benefit_comparison=absolute,
                  table05_economic_thresholds=threshold,sensitivity_analysis=sens,legacy_benefit_crosscheck=legacy)


def reception_tables(refs, branch_rows, means, p, tables):
    data=[]
    for scale in SCALES:
        rr=[r for r in refs if r["scale"]==scale]
        bb=[r for r in branch_rows if r["scale"]==scale]
        s={k:mean(r[k] for r in rr) for k in OPS}
        a,b=[means[scale,m] for m in METHODS]
        pilot=next(r for r in rr if r["trial_id"].endswith("T000"))
        data.append(dict(scale=scale,n_outer_reference=len(rr),n_trace_branches=len(bb),
                         branch_mean_W_gain_vs_B=mean(r["W_saved_from_B_min"] for r in bb),
                         outer_selected_mean_W_gain_vs_B=mean(r["W_saved_from_B_min"] for r in rr),
                         T000_selected_branch=pilot["branch"],T000_selected_branch_cpu_s=pilot["selected_branch_observed_cpu_s"],
                         T000_all4_window_cpu_s=pilot["all4_observed_window_cpu_s"],added_circuits=0,added_shots=0,
                         standalone_cpu_total=None,cpu_scope=pilot["cpu_scope"],
                         **{f"{method}_{k}":val for method,m in [("OR",a),("reception",s),("Q",b)] for k,val in m.items()},
                         **{f"Q_incremental_vs_reception_{k}":b[k]-s[k] for k in OPS}))
        for start in A_B:
            for pay in PAY:
                (w,l,e)=(p[k] for k in ("wage_jpy_per_hour","labor_cost_jpy_per_hour","distance_cost_jpy_per_km"))
                data[-1][f"reference_vs_OR_{start}_pay{pay}_jpy_day"]=benefit(a,s,start,pay,w,l,e)["B_jpy_day"]
                data[-1][f"Q_vs_reference_{start}_pay{pay}_jpy_day"]=benefit(s,b,start,pay,w,l,e)["B_jpy_day"]
    tables.update(classical_reception_reference=data,classical_reception_trial_replays=refs,
                  classical_reception_branch_archive=branch_rows)


def assumption_table(p,tables):
    out=[]
    def add(v,desc,value,unit,cat,source,scope,year="",tax="適用なし"):
        out.append(dict(item=v,definition=desc,value=value,unit=unit,evidence=cat,source_url_or_path=source,
                        applicability=scope,publication_or_effective=year,reference_date="2026-12-04",tax=tax))
    f="正式実験の設定値"
    aa="分析上の仮定"
    pub="公開情報に基づく参照値"
    unk="未確定変数"
    for s,(st,v,b) in SCALES.items():
        add(s,"配送先／配置車両・モデル人数／バース",f"{st}／{v}／{b}","地点／台・人／基",f,
            rel(DETAIL/"experiment_manifest.json"),"仮想拠点の固定需要。稼働は計画別")
    for item,value,unit,note in (
        ("N",N,"日／年","各日を同等需要とする。個人の勤務日数ではない"),
        ("採用計画数",1,"計画／日","計算を増やしても1日1計画"),
        ("k",K,"試行／日","基準は各方式1試行。感度は両方式同数"),
        ("H",H,"年","導入年をt=0とする。導入の暦年とは別"),
        ("r",R,"実質率","恒常の実質キャッシュフロー。価格予測なし"),
        ("OR開発工数",MO_OR,"人月","研究シナリオ。事業者見積なし"),
        ("Q開発工数",MO_Q,"人月","研究シナリオ。追加実機連携の契約支出は未取得"),
        ("alpha",F(1),"比率","時間給シナリオはモデル差の100%。所得維持条件は給与支出差0"),
        ("Δcの基準値",F(0),"円／試行","同額の古典計算費仮定。目標環境の実費は別変数"),
        ("qの参照点",F(0),"円／試行","費用閾値とNPVを示す境界例"),
        ("共通費用の差",F(0),"円／年","同額の共通費用は増分で相殺。絶対額は未取得"),
        ("勤務条件A","8:00","時刻","受付前を拘束に含める"),
        ("勤務条件B","第1便受付","起点","遅らせられる条件を仮定"),
    ):
        add(item,note,value,unit,aa,"工程4仕様・economic_model.md","基準シナリオ")
    add("開発単価","JUAS回帰係数",RATE_DEV,"円／人月",pub,"https://juas.or.jp/cms/media/2025/03/25swm.pdf#page=21",
        "195案件での回帰係数。4/6人月へ適用する部分はシナリオ","2025","税区分の統一化は未確認")
    add("保守率","JUAS自社開発の年平均保守比率を適用",MAINT,"開発費に対する年比率",aa,
        "https://juas.or.jp/cms/media/2020/05/20swm.pdf","狭義保守のみ。年率化と両方式への適用を仮定","2020","税区分の統一化は未確認")
    public_catalog=groups(rows(OLD/"economic_parameter_sources.csv"),"parameter")
    registered=read(OLD/"economic_parameters.json")["parameters"]
    keep={"wage_jpy_per_hour","monthly_labor_cost_jpy","monthly_cash_wage_jpy","labor_cost_jpy_per_hour","distance_cost_jpy_per_km",
          "energy_kwh_per_km","electricity_base_jpy_per_kwh_tax_included","fuel_adjustment_jpy_per_kwh","renewable_levy_jpy_per_kwh",
          "fargate_vcpu_usd_per_hour","fargate_memory_usd_per_gb_hour","fargate_min_billing_seconds",
          "fargate_billing_increment_seconds","braket_task_usd","cepheus_shot_usd","emerald_shot_usd",
          "cepheus_reservation_usd_per_hour","emerald_reservation_usd_per_hour","ibm_payg_usd_per_minute","fx_jpy_per_usd"}
    for name in sorted(keep):
        matched=public_catalog[name,]
        unit=registered[name]["unit"]
        srcs=" | ".join(dict.fromkeys(r["url"] for r in matched))
        periods=" | ".join(dict.fromkeys(r["effective_period"] for r in matched))
        taxes=("税込参照" if "kwh_tax_included" in name or name=="fuel_adjustment_jpy_per_kwh" else
               "税抜換算" if name=="distance_cost_jpy_per_km" else "公開額面、適用税を未加算" if "USD／" in unit else "適用なし")
        add(name,"既存参照台帳の厳密値",p[name],unit,pub,srcs,"元台帳の母集団・契約・参照月を継承",
            periods,taxes)
        out[-1]["reference_date"]="2026-12-02保存、2026-12-04料金等確認"
    for name,desc,val,unit in (("正式Q論理量子ビット","各局所の論理量子ビット",49,"qubits"),
                              ("p","QAOAの層数",2,"層"),("正式Q論理深さ","保存回路構造の最大論理深さ",10911,"depth")):
        add(name,desc,val,unit,"正式実験の結果",rel(STAGE3/"quantum_local_resources.csv"),"観測資源量")
    add("資源計時","OR親子・Q全4枝と専用親。Q共有親は別","各規模T000の実測","CPU秒・秒・MiB","追加計測の観測値",
        rel(PILOT/"trial_resources.csv"),"正式外側30試行の平均とは別")
    add("Fargate参照割当","東京Linuxを1タスクとして形式的換算","4 vCPU／8 GiB","割当",aa,
        "https://aws.amazon.com/jp/fargate/pricing/","配備・実績未検証")
    add("タスク換算","回路評価1回を課金上1タスクとして例示",1,"タスク／回路評価",aa,
        "https://aws.amazon.com/braket/pricing/","バッチ・適応依存・再試行・実機実行条件は別")
    for item in ("実際の給与支払・残業・保険","受取人の希望時間と便益","保守契約・基盤費","追加実機連携費I_extra/F_extra",
                 "将来のΔc・q・課金対象秒","車両固定費・実際の距離比例維持費","稼働日前後の需要・成功率","技術提供者の提供費"):
        add(item,"要現場観測又は契約見積",None,"—",unk,"data_gaps.csv","部分評価の外")
    tables["assumptions"]=out
    tables["table01_economic_assumptions"]=out


def stakeholders(tables):
    data=[]
    for work,pay,label,point in (
        ("A","1","勤務開始8:00固定","受付前に在場する場合の準備・待機の扱い"),
        ("B","2","勤務開始調整・所得維持","勤務終了と配分の調整。給与削減を計上しない"),
        ("B","1","勤務開始調整・時間給適用","時間短縮と所得低下、手当・最低保証の協議"),
        ("B","3","削減時間を追加業務等に充当","追加需要・限界利益・緩衝価値・疲労の実測"),
    ):
        x=next(r for r in tables["table05_economic_thresholds"] if r["scale"]=="S2" and r["start_condition"]==work
               and r["salary_scenario"]==pay)
        data.append(dict(evaluation=label,operator_NPV_q0_jpy=x["npv_jpy"],operator_q_max_jpy=x["q_max_jpy_per_trial"],
                         driver_model_confinement_Q_minus_OR_h=x["model_confinement_Q_minus_OR_h"],
                         driver_actual_work_time_change="勤務を維持する条件" if pay=="3" else "開始条件を実際に運用できるか要検証",
                         driver_income_Q_minus_OR_jpy_day=x["driver_income_Q_minus_OR_jpy_day"],
                         recipient="平均配完353.821秒後期化。希望時間帯・再配達・満足・貨幣損失は未取得",
                         depot="待機ピーク5台→3台。占有率は同水準。受付前への負担移転を確認",
                         technology_provider="契約料金と提供原価・品質保証・障害負担を確認",coordination=point))
    tables["table06_stakeholder_economic_interests"]=data
    tables["type1_type3_requirements_inputs"]=[
        dict(destination=d,condition=c,metric=m,evidence=e) for d,c,m,e in (
            ("形態I","S2 受付調整・時間給を反映する条件のq上限と計算費の同時予算","円／試行","表5 q_max、未算入費用を差し引く"),
            ("形態I","経済性に必要な労働費用削減と計画品質を同じ計画で追跡","D、W、拘束時間、可行性","表5必要人時。荷待ちだけの閾値は未導出"),
            ("形態I","現行論理回路を変換し同等の候補品質を確認","49論理qubits、p=2、最大10,911、約133万shots","現行観測。技術的下限・物理量子ビット数は未取得"),
            ("形態I","決めた締切までに可行計画を返す","採択までの実秒、依存関係、並列、通信、待機、再試行","締切の数値とQPU実行時間の配分は未確定"),
            ("形態III","出勤、点呼、点検、付帯業務と受付調整を両立","勤怠開始・終了、休憩、受付、稼働・技能","2勤務条件の差"),
            ("形態III","労務費削減、所得維持、余裕時間配分を検証","給与・手当・実稼働・労働負荷、事業者負担","表3・表6。公開平均から実労務費への転換率未取得"),
            ("形態III","配送サービスと設備利用を検証","希望時間帯、初回受取・実配完、再配達、バース待機","受取人便益の貨幣化は未評価"),
            ("形態III","費用便益の帰属と代替運用の責任を明確化","事業者・技術提供者・配送員・受取人への帰属","実請求、負担主体、障害時の代替策"),
        )]
    tables["data_gaps"]=[
        dict(item=i,status="未取得",action=a) for i,a in (
            ("実機QPUの実行可能性、費用、通信と障害費","対象機・変換深さ・依存順・締切・課金秒を同じ品質と試行で検証"),
            ("両方式の課金対象時間、余剰資源、共通親・再試行","S2各方式1外側で同じ課金区間と割当を照合。分布の目的は別登録"),
            ("固定B受付調整システム全体の費用と基準品質","T000の枝途中のCPUのみ。独立のシステム費用と条件付きの増分投資を見積"),
            ("実際の給与、残業、勤務・作業負荷","勤怠・雇用条件を確定し、給与支出、事業者負担と所得を別集計"),
            ("初期投資・追加固定費・共通費の実見積","開発・保守・実機連携・OSRM等を見積書と請求単位で台帳化"),
            ("個別の車両・電力契約・距離比例整備費","契約と走行時電費を実測。固定車両費を削減便益に含めない"),
            ("受取・再配達・希望時間、余裕利用の売上","形態IIIにて観測。未取得便益は貨幣換算しない"),
            ("economic_evaluation_additional_research_20261202.md","同名資料はローカルとNotion検索で未確認。確認済み公開台帳と一次資料を使用"),
        )]


def main():
    parser=ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir",type=Path,default=OUT)
    args=parser.parse_args()
    dest=args.output_dir.resolve()
    check(dest!=GROUP and not any(dest.is_relative_to(p) for p in CANON),"separate output directory")
    sources={rel(p):sha(p) for d,items in CANON.items() for name in items.split() for p in [d/name]}
    checks,tables={},{}
    means,_,qtrials,dm,sm,orc=adopted(sources,checks)
    pilot,part=pilot_checks(checks)
    p=cost_parameters()
    assumption_table(p,tables)
    proxy,task_hour=cost_tables(p,pilot,part,qtrials,tables,checks)
    evaluation(p,means,proxy,tables,checks)
    rec,rec_branches=replay_reception(dm,sm,orc,qtrials,sources,checks)
    reception_tables(rec,rec_branches,means,p,tables)
    stakeholders(tables)
    dest.mkdir(parents=True,exist_ok=True)
    for name,data in tables.items():
        check(data,name)
        write_csv(dest/(name+".csv"),data)
    write_reports(dest,tables,checks,p,task_hour)
    artifacts={p.name:sha(p) for p in sorted(dest.iterdir()) if p.is_file() and p.name!="analysis_manifest.json"}
    provenance=dict(analysis="Stage 4 economic feasibility of OR-v1 vs Q-v7",date="2026-12-04",sources=sources,
                    upstream_inputs=dm["input_by_scale"],reference_price_ledger=rel(OLD/"economic_parameters.json"),
                    scripts={rel(p):sha(p) for p in sorted(Path(__file__).parent.glob("*.py"))},
                    fixed_route_choice="branch last accepted initial_reception else B; min W, tie smallest branch ID per outer",
                    output_sha256=artifacts,checks=checks)
    (dest/"analysis_manifest.json").write_text(json.dumps(provenance,ensure_ascii=False,sort_keys=True,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(checks,ensure_ascii=False,sort_keys=True))


if __name__=="__main__":
    main()
