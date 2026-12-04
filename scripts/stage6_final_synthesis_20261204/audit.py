import csv
import hashlib
import json
from collections import Counter, defaultdict
from decimal import Decimal, ROUND_HALF_UP, localcontext
from fractions import Fraction as F
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / "output/iterative_d3"
STAGES = {
    1: BASE / "or_v1_q_v7_stakeholder_analysis_20261203",
    2: BASE / "or_v15_q_v75_resource_pilot_20261203",
    3: BASE / "or_v1_q_v7_resource_quality_20261204",
    4: BASE / "or_v1_q_v7_economics_20261204",
    5: BASE / "or_v1_q_v7_research_requirements_20261204",
}
DETAIL = BASE / "or_v1_q_v7_details_20261203"
ORIGINAL_OR = BASE / "formal_J30_grouped_v7_20261126"
ORIGINAL_Q = BASE / "qaoa_comparison_v7_common_reception_20261201"
Q_METHOD = "D_quantum_common_reception_p2_v7"
SCALES = ("S1", "S2", "S3")
STUDIES = ("OR-v1", "Q-v7")
NS = 10**9
MEASURES = {
    "D_km": ("distance_km_exact", 1, "総走行距離", "km"),
    "W_min": ("waiting_s", 60, "総荷待ち時間", "分"),
    "activity_h": ("activity_s", 3600, "総活動時間", "人時"),
    "pre_h": ("pre_reception_s", 3600, "総受付前時間", "人時"),
    "confinement_0800_h": ("confinement_from_0800_s", 3600, "総モデル拘束時間（8:00起点）", "人時"),
    "confinement_first_h": ("confinement_from_reception_s", 3600, "総モデル拘束時間（第1便受付起点）", "人時"),
    "completion_mean_s": ("completion_s", 1, "平均配送完了時刻", "秒"),
}
EXPECTED = dict(zip(MEASURES, (
    ("+0.439", "−0.467", "−0.974"), ("−46.123", "−155.341", "−219.619"),
    ("−0.759", "−2.607", "−3.706"), ("+3.806", "+3.664", "+7.608"),
    ("+4.047", "+0.995", "+4.009"), ("+0.241", "−2.669", "−3.600"),
    ("+91.916", "+353.821", "+621.055"),
)))


def check(condition, context):
    if not condition:
        raise ValueError(context)


def rel(path):
    return path.relative_to(ROOT).as_posix()


def digest(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def records(path):
    with path.open(encoding="utf-8-sig", newline="") as handle:
        yield from csv.DictReader(handle)


def read(stage, name):
    return list(records(STAGES[stage] / name))


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def index(rows, *columns):
    result = {}
    for row in rows:
        key = tuple(row[c] for c in columns)
        check(key not in result, f"duplicate key {columns}: {key}")
        result[key] = row
    return result


def mean(values):
    values = list(values)
    return F(sum(values), len(values))


def display(value, digits=3, signed=False, grouping=False):
    f = F(value)
    with localcontext() as ctx:
        ctx.prec = 80
        num = (Decimal(f.numerator) / f.denominator).quantize(Decimal(1).scaleb(-digits), rounding=ROUND_HALF_UP)
    if num == 0:
        num = abs(num)
    opts = ("+" if signed and num else "") + ("," if grouping else "")
    return format(num, f"{opts}.{digits}f").replace("-", "−")


def formal_audit():
    manifest = load(DETAIL / "experiment_manifest.json")
    check(manifest["status"] == "PASS" and manifest["trials_verified"] == 180, "detail manifest")
    for filename, sha in manifest["output_sha256"].items():
        check(digest(DETAIL / filename) == sha, filename)
    observations = index((r for r in records(ORIGINAL_Q / "OBSERVATIONS.csv") if r["method"] == Q_METHOD), "trial_id")
    key = ("method", "scale", "trial_id")
    trials = index(records(DETAIL / "trial_metrics.csv"), *key)
    provenance = {tuple(row[k] for k in key): row for row in manifest["trials"]}
    check(len(trials) == len(observations)*2 == len(provenance) == 180 and trials.keys() == provenance.keys(), "unique formal plans")
    for tkey, row in trials.items():
        p = provenance[tkey]
        for field in ("scale", "trial_id", "plan_sha256", "receipt_sha256", "physical_hash", "problem_hash", "od_hash", "plan_path", "receipt_path"):
            check(row[field] == p[field], (tkey, field))
        for kind in ("plan", "receipt"):
            check(digest(ROOT / p[kind+"_path"]) == p[kind+"_sha256"], (tkey, kind))
        receipt = load(ROOT / p["receipt_path"])
        if tkey[0] == "OR-v1":
            check(p["registered_method"] == "C_Idual" and (ROOT / p["plan_path"]).is_relative_to(ORIGINAL_OR), tkey)
            pointer = load(ROOT / p["publication_pointer"])
            check(pointer["publication_sha256"] == p["receipt_sha256"] and pointer["run_id"] in Path(p["plan_path"]).parts, tkey)
            check(receipt["files"]["plan.json"] == p["plan_sha256"] and receipt["identity"]["method"] == "C_Idual", tkey)
            result_path = (ROOT / p["receipt_path"]).with_name("RESULT.json")
            check(digest(result_path) == receipt["files"]["RESULT.json"], tkey)
            evaluated = load(result_path)["cp"]["evaluated"]
            check(F(evaluated["D_exact"]) == F(row["distance_km_exact"]) and F(evaluated["W_exact"]) == F(row["waiting_s"])/60, tkey)
        else:
            obs = observations[tkey[2],]
            check(p["registered_method"] == Q_METHOD and (ROOT / p["plan_path"]).is_relative_to(ORIGINAL_Q), tkey)
            check(receipt["status"] == "PASS" and receipt["branch_count"] == 4 and obs["physical_hash"] == p["physical_hash"], tkey)
            check(receipt["plan_sha256"] == p["plan_sha256"] and receipt["physical_hash"] == p["physical_hash"], tkey)
            check(F(receipt["D_exact"]) == F(obs["D_km_exact"]) == F(row["distance_km_exact"]), tkey)
            check(F(receipt["W_exact"]) == F(obs["W_min_exact"]) == F(row["waiting_s"])/60, tkey)
        check(int(row["activity_s"]) == sum(int(row[f]) for f in ("driving_s", "loading_s", "service_s", "waiting_s")), tkey)
        check(int(row["confinement_from_0800_s"]) == sum(int(row[f]) for f in ("activity_s", "break_s", "other_s", "pre_reception_s")), tkey)
        check(int(row["confinement_from_0800_s"]) - int(row["pre_reception_s"]) == int(row["confinement_from_reception_s"]), tkey)

    completions = defaultdict(list)
    for row in records(DETAIL / "delivery_metrics.csv"):
        tkey = tuple(row[k] for k in key)
        check(row["plan_sha256"] == trials[tkey]["plan_sha256"] and row["delivery_complete_s"] == row["service_end_s"] and row["model_completed"] == "1", tkey)
        completions[tkey].append(int(row["delivery_complete_s"]))
    by_group = defaultdict(list)
    for tkey, row in trials.items():
        count = int(row["delivery_stop_count"])
        check(len(completions[tkey]) == count, (tkey, count))
        row["completion_s"] = mean(completions[tkey])
        by_group[tkey[:2]].append(row)
    business = index(read(3, "table05_quality_business_metrics.csv"), "scale", "metric")
    shares = index((r for r in read(1, "analysis_metrics.csv") if r["statistic"] == "outer_mean"), "category", "scale", "method_or_scenario", "metric_id")
    joint = {}
    for scale in SCALES:
        first, second = (by_group[method, scale] for method in STUDIES)
        check(len(first) == len(second) == 30, scale)
        check({r["physical_hash"] for r in first} == {manifest["or_reference_physical_hash_by_scale"][scale]}, scale)
        for field in ("problem_hash", "od_hash"):
            check(len({r[field] for r in first + second}) == 1, (scale, field))
        counts = Counter()
        for q in second:
            counts["distance_reduced"] += F(q["distance_km_exact"]) < F(first[0]["distance_km_exact"])
            counts["wait_reduced"] += int(q["waiting_s"]) < int(first[0]["waiting_s"])
            counts["both_reduced"] += (F(q["distance_km_exact"]) < F(first[0]["distance_km_exact"]) and int(q["waiting_s"]) < int(first[0]["waiting_s"]))
        joint[scale] = dict(counts)
        for metric, (field, divisor, _, _) in MEASURES.items():
            ref = business[scale, metric]
            x, y = (mean(F(r[field])/divisor for r in rows) for rows in (first, second))
            check((x,y,y-x) == tuple(F(ref[f]) for f in ("OR_v1_exact","Q_v7_exact","Q_minus_OR_exact")), (scale, metric))
            check(display(y-x, signed=True) == EXPECTED[metric][SCALES.index(scale)], (scale, metric))
        for sign in ("early", "late", "equal"):
            pct = mean(F(100*int(r[f"{sign}_count"]), int(r["matched_delivery_count"])) for r in second)
            check(pct == F(shares["service",scale,"Q-v7",sign]["value_exact_or_40digit_sd"]), (scale, sign))
    return manifest, by_group, business, shares, joint, observations


def resource_audit(observations):
    pilot = index(read(2, "trial_resources.csv"), "method", "scale", "arm")
    reg = read(2, "regression_check.csv")
    check(len(pilot) == 12 and len(reg) == 6 and all(r["status"] == "PASS" and r["complete_physical_hash_same"] == "True" and r["exact_D_W_same"] == "True" for r in reg), "T000 regression")
    stages = defaultdict(Counter)
    for r in read(2, "stage_resources.csv"):
        stages[r["method"],r["scale"]][r["phase"]] += int(r["exclusive_cpu_ns"])
    classical = index(read(3, "table01c_classical_stage_cpu.csv"), "scale")
    partition = index(read(2, "hybrid_cpu_partition.csv"), "scale")
    hybrid = index(read(3, "table04b_q_cpu_composition.csv"), "scale")
    expect = (("4.090","21.066","1662.827","56.23"), ("29.089","35.035","1522.165","90.41"), ("441.549","89.929","1516.385","98.31"))
    for scale, targets in zip(SCALES, expect):
        o = classical[scale,]
        q = partition[scale,]
        q3 = hybrid[scale,]
        total = int(pilot["OR",scale,"measured"]["outer_cpu_ns"])
        for method in ("OR","Q"):
            raw = pilot[method,scale,"measured"]
            check(int(raw["inside_instrumented_stage_cpu_ns"]) + int(raw["outside_instrumented_stage_cpu_ns"]) == int(raw["outer_cpu_ns"]), (method,scale,"exclusive timing closure"))
            check(sum(stages[method,scale].values()) == int(raw["inside_instrumented_stage_cpu_ns"]), (method,scale,"stages"))
        a,b,u = (int(q[f]) for f in ("classical_retained_cpu_ns","simulator_cpu_ns","unclassified_cpu_ns"))
        check(a+b+u == int(q["observed_total_cpu_ns"]) == int(pilot["Q",scale,"measured"]["outer_cpu_ns"]), scale)
        check(not q["hardware_dependent_cpu_ns"] and not q3["C_observed_cpu_s"], scale)
        for prefix, field in (("routing_", "routing_cpu_s_exact"), ("cp_sat_","cp_sat_cpu_s_exact")):
            phase_ns = sum(v for k,v in stages["OR",scale].items() if k.startswith(prefix))
            check(F(phase_ns,NS) == F(o[field]), (scale, prefix))
        check([display(F(total,NS)), display(F(a,NS)), display(F(b,NS)), display(F(o["cp_share_pct_exact"]),2)] == list(targets), scale)
        check(tuple(F(q3[f]) for f in ("A_classical_cpu_s_exact","B_simulator_cpu_s_exact","U_unclassified_cpu_s_exact")) == tuple(F(x,NS) for x in (a,b,u)), scale)
        check(F(o["outer_cpu_s_exact"]) == F(total,NS) and F(o["cp_sat_cpu_s_exact"])*100/F(total,NS) == F(o["cp_share_pct_exact"]), scale)

    local = read(3, "quantum_local_resources.csv")
    formal_quantum = read(3, "table02c_quantum_formal_trials.csv")
    branches = index((r for r in records(DETAIL / "computational_resources.csv") if r["method"] == "Q-v7" and r["record_type"] == "branch"), "trial_id","branch")
    local_rollups = defaultdict(Counter)
    for r in local:
        check((r["local_n"],r["p"],r["logical_qubits"],r["logical_depth"]) == ("12","2","49","10911"), r["source_path"])
        check(digest(ROOT / r["source_path"]) == r["source_sha256"], r["source_path"])
        check(int(r["training_shots"]) == 1000*int(r["optimization_eval"]) and int(r["final_shots"]) == 10000 and int(r["final_eval"]) == 1, r["source_path"])
        check(int(r["circuits"]) == int(r["optimization_eval"])+int(r["final_eval"]), r["source_path"])
        check(int(r["shots"]) == int(r["training_shots"])+int(r["final_shots"]), r["source_path"])
        counts = local_rollups[r["trial_id"],r["branch"]]
        for field in ("circuits","shots","optimization_eval","final_eval"):
            counts[field] += int(r[field])
    for tkey, rollup in local_rollups.items():
        check(rollup["circuits"] == int(branches[tkey]["circuit_executions"]) and rollup["shots"] == int(branches[tkey]["total_shots"]), tkey)
        check(rollup["final_eval"] == 10, tkey)
    check(len(local)==3600 and len(branches)==len(local_rollups)==360 and len(formal_quantum)==90, "formal quantum cardinalities")
    for r in formal_quantum:
        tid = r["trial_id"]
        check(r["quantum_branches"]=="4" and r["local_calls"]=="40", tid)
        for k in ("shots","circuits","optimization_eval","final_eval"):
            check(int(r[k]) == sum(local_rollups[tid,str(b)][k] for b in range(4)), (tid,k))
        check(int(r["shots"]) == int(observations[tid,]["shots"]), tid)
    check(sum(int(r["circuits"]) for r in formal_quantum)==87330 and sum(int(r["shots"]) for r in formal_quantum)==119730000, "formal quantity references")
    intervals = {"0→1":(0,1), "1→5":(1,5), "5→10":(5,10)}
    shot_intervals = defaultdict(int)
    for r in local:
        iteration = int(r["iteration"])
        for interval,(start,end) in intervals.items():
            if start < iteration <= end:
                shot_intervals[r["scale"],interval] += int(r["shots"])
    marginals = read(3, "table02b_quantum_marginal.csv")
    saved_by_outer = defaultdict(list)
    for r in read(3,"table02b_quantum_marginal_outer.csv"):
        check(r["branches"]=="4", (r["trial_id"],r["interval"]))
        saved_by_outer[r["scale"],r["interval"]].append(r)
    for r in marginals:
        key = (r["scale"],r["interval"])
        raw = saved_by_outer[key]
        check(len(raw)==30 and mean(int(x["added_shots"]) for x in raw)==F(shot_intervals[key],30)==F(r["mean_added_shots_all4_exact"]), key)
        check(mean(F(x["mean_distance_reduced_km_exact"]) for x in raw)==F(r["mean_distance_reduced_per_branch_km_exact"]), key)
    initial = index(read(3,"fixed_initial_plans.csv"),"scale")
    baseline = index((r for r in records(DETAIL/"trial_metrics.csv") if r["method"]=="OR-v1" and r["outer_index"]=="0"),"scale")
    for scale in SCALES:
        base,case,c = initial[scale,],baseline[scale,],classical[scale,]
        check(digest(ROOT/base["source_path"])==base["plan_sha256"],scale)
        check(F(base["D_km_exact"])-F(case["distance_km_exact"])==F(c["D_km_reduced_exact"]),scale)
        check(F(base["W_min_exact"])-F(case["waiting_s"])/60==F(c["W_min_reduced_exact"]),scale)

    return classical,hybrid,formal_quantum


def economic_audit(by_group):
    assumptions = read(4, "assumptions.csv")
    assumed = index(assumptions, "item")
    wages, labor, electric = (F(assumed[k,]["value_exact"]) for k in ("wage_jpy_per_hour","labor_cost_jpy_per_hour","distance_cost_jpy_per_km"))
    monthly_labor = F(assumed["monthly_labor_cost_jpy",]["value_exact"])
    monthly_cash = F(assumed["monthly_cash_wage_jpy",]["value_exact"])
    check(labor == wages*monthly_labor/monthly_cash, "labor source derivation")
    check(electric == F(127,1000)*(F("40.54")-F("4.65")+F("4.18"))/F("1.10"), "electric source derivation")
    development = F(1271400)
    delta_initial, fixed = 2*development, 2*development*F("0.078")
    annuity = sum(1/F("1.05")**year for year in range(1,4))
    thresholds = index(read(4, "table05_economic_thresholds.csv"),"scale","start_condition","salary_scenario")
    check(len(thresholds)==18, "scenarios")
    for (scale,start,pay),r in thresholds.items():
        groups = tuple(by_group[m,scale] for m in STUDIES)
        field = "confinement_from_0800_s" if start=="A" else "confinement_from_reception_s"
        raw_h = [mean(F(int(x[field])-int(x["break_s"]),3600) for x in group) for group in groups]
        labor_h = raw_h[0]-raw_h[1] if pay=="1" else 0
        saved_km = mean(F(x["distance_km_exact"]) for x in groups[0])-mean(F(x["distance_km_exact"]) for x in groups[1])
        vehicle = saved_km*electric
        benefit = labor_h*labor+vehicle
        annual = 365*benefit-fixed
        initial_max = annuity*annual
        npv = initial_max-delta_initial
        q_max = npv/(annuity*365)
        minimum_B = (fixed+delta_initial/annuity)/365
        minimum_hours = (minimum_B-vehicle)/labor
        check((r["annual_days"],r["trials_per_day"],r["horizon_years"],r["real_discount_rate_exact"],r["q_assumed"],r["delta_classical_assumed"])==("365","1","3","1/20","0","0"), (scale,start,pay))
        fields = {"annuity":annuity,"delta_annual_fixed_jpy":fixed,"B_jpy_day":benefit,"npv_jpy":npv,
                  "q_max_jpy_per_trial":q_max,"initial_max_jpy":initial_max,"annual_pure_benefit_jpy":annual,
                  "minimum_labor_equivalent_hours":minimum_hours,"minimum_B_day_jpy":minimum_B,
                  "vehicle_saving_jpy_day":vehicle,"driver_income_Q_minus_OR_jpy_day":-labor_h*wages}
        check(int(r["delta_initial_jpy"])==delta_initial and all(F(r[f+"_exact"]) == v for f,v in fields.items()), (scale,start,pay,fields))
        check(-delta_initial+annuity*(annual-365*q_max)==0 and -delta_initial+annuity*(365*(minimum_hours*labor+vehicle)-fixed)==0, (scale,start,pay))
    a,b = (thresholds["S2",start,"1"] for start in "AB")
    pairs = {"B_jpy_day":("−2,281.40","6,131.41"),"q_max_jpy_per_trial":("−5,382.97","3,029.83")}
    for field,(va,vb) in pairs.items():
        check(tuple(display(r[field+"_exact"],2,grouping=True) for r in (a,b))==(va,vb),field)
    check([display(F(r["npv_jpy_exact"])/10000,2) for r in (a,b)]==["−535.06","301.16"],"NPV")
    check([display(F(r["initial_max_jpy_exact"])/10000,2) for r in (a,b)]==["−280.78","555.44"],"initial max")
    check(display(b["minimum_labor_equivalent_hours_exact"])=="1.350" and display(b["driver_income_Q_minus_OR_jpy_day_exact"],2,grouping=True)=="−5,053.12","S2 wage")
    check(display(thresholds["S2","B","2"]["B_jpy_day_exact"],2)=="2.16","S2 income held")
    for r in read(4,"legacy_benefit_crosscheck.csv"):
        new = F(thresholds["S2",r["start_condition"],"1"]["B_jpy_day_exact"])
        check(new==F(r["new_B_jpy_day_exact"]) and new-F(r["old_B_jpy_day_exact"])==labor/16, r["start_condition"])

    ref = index(read(4, "classical_reception_reference.csv"), "scale")
    selected = read(4, "classical_reception_trial_replays.csv")
    all_candidates = read(4, "classical_reception_branch_archive.csv")
    check(len(selected)==90 and len(all_candidates)==360 and all(r["added_circuits"]==r["added_shots"]=="0" for r in selected+all_candidates), "archived reception")
    s2 = ref["S2",]
    check(tuple(display(s2[f+"_exact"]) for f in ("OR_W_min","reception_W_min","Q_W_min","Q_incremental_vs_reception_W_min"))==("280.450","125.733","125.109","−0.624"),"S2 waiting reference")
    check(mean(F(r["W_min_exact"]) for r in selected if r["scale"]=="S2")==F(s2["reception_W_min_exact"]), "reception mean")
    compare_h = (F(s2["reception_confinement_first_h_exact"])-F(s2["reception_break_h_exact"])
                 -F(s2["Q_confinement_first_h_exact"])+F(s2["Q_break_h_exact"]))
    compare_day = compare_h*labor+(F(s2["reception_D_km_exact"])-F(s2["Q_D_km_exact"]))*electric
    check(compare_day==F(s2["Q_vs_reference_B_pay1_jpy_day_exact"]), "reception incremental benefit")
    check(not s2["standalone_cpu_total"] and display(compare_day,2)=="67.05","standalone reception limitations")
    return thresholds,ref,labor,assumptions
