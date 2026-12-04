"""Build and verify the two requirements tables against the archived inputs."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from csv import DictReader, DictWriter
from fractions import Fraction as F
from hashlib import file_digest, sha256
from pathlib import Path
import json
import subprocess

from presentation import n as num, render

ROOT = Path(__file__).resolve().parents[2]
GROUP = ROOT / "output/iterative_d3"
OUT = GROUP / "or_v1_q_v7_research_requirements_20261204"
S1 = GROUP / "or_v1_q_v7_stakeholder_analysis_20261203"
S2 = GROUP / "or_v15_q_v75_resource_pilot_20261203"
S3 = GROUP / "or_v1_q_v7_resource_quality_20261204"
S4 = GROUP / "or_v1_q_v7_economics_20261204"
THESIS_COMMIT = "5619c145b0fed9d91f693e2b16047f9ebf29fce6"
THESIS_URL = f"https://github.com/tkm-sano/kmd-thesis/blob/{THESIS_COMMIT}/"
THESIS = {
    "0-thesis-jp.tex": ("3025e7834902c4f663fd908267b0cebf01322cb3", "b341e81aa9c4fd44ba2b56edca917e121267e1046403e409172496d195fba176", "L279-L281"),
    "1-intro-jp.tex": ("b95103a76e00f5d3edf449abac574f556828b33a", "4b63395dc8ccadbfe00dac4f3e086e3afff5495fcd3b70441529924c5bee5687", "L14-L34"),
    "3-relatedworks-jp.tex": ("ce51288c7254e3d9bbf777b0235a9d3b00b55577", "b4a012df83bbd3cdce627c12b80a2324c185398fdb389c5a928d6f81f29ec481", "L142-L188"),
}
FORMAL="正式実験による結果"
PILOT="追加計測による観測値"
ECON="条件付き経済性評価"
PUBLIC="公開情報に基づく参照値"
ASSUME="分析上の仮定"
FUTURE="今後の検証事項"
SCALES=("S1","S2","S3")
INPUTS={
    S1:"REPORT.md table01_driver_workload.csv table02_delivery_service.csv table03_stakeholder_interests.csv figure01_stakeholder_model.svg type3_requirements.csv validation_report.md analysis_metrics.csv",
    S2:"REPORT.md measurement_spec.md experiment_manifest.json trial_resources.csv stage_resources.csv hybrid_cpu_partition.csv quantum_resources.csv regression_check.csv resource_measurement_gaps.csv validation_report.md",
    S3:"REPORT.md analysis_manifest.json table01_classical_resource_quality.csv table01c_classical_stage_cpu.csv table02_quantum_resource_quality.csv table02b_quantum_marginal.csv table02c_quantum_formal_outcomes.csv quantum_local_resources.csv table03_hybrid_stage_quality.csv table03c_formal_hybrid_statistics.csv table04_cpu_partition.csv table04b_q_cpu_composition.csv table05_quality_business_metrics.csv table06_economic_inputs.csv formal_plan_quality.csv data_gaps.csv validation_report.md",
    S4:"REPORT.md assumptions.csv sources.md analysis_manifest.json economic_model.md table01_economic_assumptions.csv table02_system_costs.csv table03_operational_benefits.csv table04_cost_benefit_comparison.csv table05_economic_thresholds.csv table06_stakeholder_economic_interests.csv classical_reception_reference.csv figure01_economic_feasibility.svg type1_type3_requirements_inputs.csv validation_report.md",
}


def require(condition, detail):
    if not condition:
        raise ValueError(str(detail))


def csv_rows(path):
    with path.open(encoding="utf-8-sig",newline="") as stream:
        return list(DictReader(stream))


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def sha(path):
    with path.open("rb") as stream:
        return file_digest(stream,"sha256").hexdigest()


def pick(rows, **criteria):
    [entry]=[r for r in rows if all(r[k]==v for k,v in criteria.items())]
    return entry


def val(row, field):
    return F(row.get(field+"_exact") or row[field])


def rel(path):
    return str(path.relative_to(ROOT))


def verify_inputs(thesis_git):
    if thesis_git:
        for name,(blob,digest,_) in THESIS.items():
            command=["git","-C",str(thesis_git),"show",f"{THESIS_COMMIT}:{name}"]
            content=subprocess.check_output(command)
            git_blob=sha256(content).hexdigest()
            require(git_blob==digest,name)
            identified=subprocess.check_output(["git","-C",str(thesis_git),"rev-parse",f"{THESIS_COMMIT}:{name}"],
                                               text=True).strip()
            require(identified==blob,name)
    sources={rel(d/name):sha(d/name) for d,names in INPUTS.items() for name in names.split()}
    for d in INPUTS:
        require("**PASS**" in (d/"validation_report.md").read_text(),d)
    for d in (S3,S4):
        manifest=read_json(d/"analysis_manifest.json")
        for name,digest in manifest["output_sha256"].items():
            if rel(d/name) in sources:
                require(sources[rel(d/name)]==digest,(d,name))
        for ref,digest in manifest["sources"].items():
            if ref in sources:
                require(sources[ref]==digest,(d,ref))
    return sources


def facts():
    quality=csv_rows(S3/"table05_quality_business_metrics.csv")
    q={s:{r["metric"]:r for r in quality if r["scale"]==s} for s in SCALES}
    roster=csv_rows(S3/"formal_plan_quality.csv")
    require(len(roster)==180 and len(Counter((r["method"],r["scale"]) for r in roster))==6,"formal roster")
    for scale in SCALES:
        for method in ("OR-v1","Q-v7"):
            group=[r for r in roster if (r["method"],r["scale"])==(method,scale)]
            require(len({r["trial_id"] for r in group})==30,(scale,method))
            if method=="OR-v1":
                require(len({r["physical_hash"] for r in group})==1,scale)
            for metric,key in (("D_km","D_km"),("W_min","W_min"),("activity_h","activity_h"),
                               ("pre_h","pre_h"),("confinement_0800_h","confinement_0800_h"),
                               ("confinement_first_h","confinement_first_h"),("completion_mean_s","completion_mean_s")):
                require(sum(val(r,key) for r in group)/30==val(q[scale][metric],"OR_v1" if method=="OR-v1" else "Q_v7"),(scale,method,metric))
    stake=csv_rows(S1/"analysis_metrics.csv")
    mapping=dict(D_km="distance_km",W_min="total_wait_min",activity_h="total_activity_h",pre_h="total_preact_h",
                 confinement_0800_h="total_confinement_0800_h",confinement_first_h="total_confinement_reception_h",
                 completion_mean_s="completion_mean",completion_rate_pct="completion_rate",late_pct="late",max_queued="max_waiting",
                 berth_utilization_pct="berth_usage_pct")
    for scale in SCALES:
        for metric,alias in mapping.items():
            row=pick(stake,scale=scale,metric_id=alias,statistic="difference_of_outer_means")
            require(val(q[scale][metric],"Q_minus_OR")==F(row["value_exact_or_40digit_sd"]),(scale,metric))
    s=q["S2"]
    service=csv_rows(S1/"table02_delivery_service.csv")
    shares={k:F(pick(stake,category="service",scale="S2",method_or_scenario="Q-v7",metric_id=k,
                     statistic="outer_mean")["value_exact_or_40digit_sd"]) for k in ("early","late","equal")}
    require(sum(shares.values())==100 and all(val(s["completion_rate_pct"],k)==100 for k in ("OR_v1","Q_v7")),"service")
    require(all(abs(val(pick(service,scale="S2",metric_id=k),"Q-v7")-v)<=F(1,2000) for k,v in shares.items()),"service CSV")
    require(tuple(val(s["max_queued"],k) for k in ("OR_v1","Q_v7"))==(5,3),"peak loading queue")
    slot=F(pick(stake,category="vehicle_slots",scale="S2",metric_id="slots_fixed_confinement_higher",
                statistic="outer_mean")["value_exact_or_40digit_sd"])
    cases=csv_rows(S2/"trial_resources.csv")
    partition=csv_rows(S2/"hybrid_cpu_partition.csv")
    reg=csv_rows(S2/"regression_check.csv")
    require(len(cases)==12 and len(reg)==6 and {r["status"] for r in reg}=={"PASS"},"pilot roster")
    c=csv_rows(S3/"table04_cpu_partition.csv")
    cp=csv_rows(S3/"table01c_classical_stage_cpu.csv")
    costs={}
    for scale in SCALES:
        o,h=(pick(cases,method=code,arm="measured",scale=scale) for code in ("OR","Q"))
        p=pick(partition,scale=scale)
        require(o["trial_id"]==h["trial_id"]==p["trial_id"]==scale+"_T000",scale)
        y=dict(OR=F(o["outer_cpu_s"]), A=F(p["classical_retained_cpu_s"]), B=F(p["simulator_cpu_s"]),
               U=F(p["unclassified_cpu_s"]), ORwall=F(o["outer_wall_s"]), Qwall=F(h["outer_wall_s"]),
               CP=val(pick(cp,scale=scale),"cp_share_pct"))
        require(y["A"]+y["B"]+y["U"]==F(h["outer_cpu_s"]) and not p["hardware_dependent_cpu_s"],scale)
        require(val(pick(c,scale=scale,metric="total_cpu"),"OR_v15")==y["OR"] and
                val(pick(c,scale=scale,metric="classified_classical_cpu"),"QAOA_v75")==y["A"],scale)
        costs[scale]=y
    or_stage=defaultdict(int)
    for row in csv_rows(S2/"stage_resources.csv"):
        if row["method"]=="OR" and row["phase"].startswith("cp_sat_"):
            or_stage[row["scale"]]+=int(row["exclusive_cpu_ns"])
    for scale,y in costs.items():
        require(F(or_stage[scale],10**9)*100/y["OR"]==y["CP"],scale)
    qs=csv_rows(S3/"quantum_local_resources.csv")
    require(len(qs)==3600 and {(r["local_n"],r["logical_qubits"],r["p"],r["logical_depth"]) for r in qs}==
            {("12","49","2","10911")},"Q circuit inventory")
    qout=csv_rows(S3/"table02c_quantum_formal_outcomes.csv")
    qresources={}
    for scale in SCALES:
        a=pick(qout,scale=scale)
        loc=[r for r in qs if r["scale"]==scale]
        metrics={k:val(a,k+"_mean") for k in ("circuits","shots","optimization_eval","final_eval")}
        require(a["n_outer"]=="30" and len(loc)==1200 and all(30*v==sum(int(r[k]) for r in loc) for k,v in metrics.items()),scale)
        qresources[scale]=metrics
    marg=csv_rows(S3/"table02b_quantum_marginal.csv")
    eff={scale:[val(pick(marg,scale=scale,interval=i),"ratio_pooled_km_per_million")
               for i in ("0→1","1→5","5→10")] for scale in SCALES}
    eco=csv_rows(S4/"table05_economic_thresholds.csv")
    require(len(eco)==18,"economics scenarios")
    conditions=("q_assumed","delta_classical_assumed","delta_initial_jpy","annual_days","trials_per_day","horizon_years")
    for r in eco:
        require(tuple(val(r,k) for k in conditions)==(0,0,2542800,365,1,3) and
                val(r,"real_discount_rate")==F(1,20) and val(r,"delta_annual_fixed_jpy")==F("198338.4"),r["scale"])
        case=val(r,"B_jpy_day")
        annual=365*case-val(r,"delta_annual_fixed_jpy")
        factor=val(r,"annuity")
        require(factor*annual==val(r,"initial_max_jpy") and factor*annual-2542800==val(r,"npv_jpy") and
                factor*(annual-365*val(r,"q_max_jpy_per_trial"))==2542800,r["start_condition"])
    a,b,hold=[pick(eco,scale="S2",start_condition=x,salary_scenario=y) for x,y in (("A","1"),("B","1"),("B","2"))]
    rcp=csv_rows(S4/"classical_reception_reference.csv")
    reception=pick(rcp,scale="S2")
    require(val(reception,"OR_W_min")==val(s["W_min"],"OR_v1") and val(reception,"Q_W_min")==val(s["W_min"],"Q_v7") and
            val(reception,"added_circuits")==val(reception,"added_shots")==0 and not reception["standalone_cpu_total"],"reference")
    for vals,metric,expected in [
        (s,"D_km","−0.467"),(s,"W_min","−155.341"),(s,"activity_h","−2.607"),(s,"pre_h","＋3.664"),
        (s,"confinement_0800_h","＋0.995"),(s,"confinement_first_h","−2.669"),(s,"completion_mean_s","＋353.821"),
    ]:
        require(num(val(vals[metric],"Q_minus_OR"),sign=True)==expected,metric)
    require(num(val(b,"q_max_jpy_per_trial"),2)=="3,029.83" and
            num(val(b,"minimum_labor_equivalent_hours"))=="1.350" and
            num(val(reception,"Q_vs_reference_B_pay1_jpy_day"),2)=="67.05","key anchors")
    return dict(q=q,s=s,shares=shares,slot=slot,costs=costs,qresources=qresources,eff=eff,
                a=a,b=b,hold=hold,reception=reception)


def requirements(f):
    a,b,h=f["a"],f["b"],f["hold"]
    s=f["s"]
    r=f["reception"]
    def delta(metric):
        return num(val(s[metric],"Q_minus_OR"),sign=True)
    def money(row,key):
        return num(val(row,key),2)
    cp="／".join(f"{num(f['costs'][x]['CP'],2)}%" for x in SCALES)
    shares="／".join(f"{num(f['shares'][k],2)}%" for k in ("early","late","equal"))
    wait="/".join(num(val(r,k)) for k in ("OR_W_min","reception_W_min","Q_W_min"))
    econ=f"8:00固定 {money(a,'B_jpy_day')}円／日、受付始業 {money(b,'B_jpy_day')}円／日。"
    cap=money(b,"q_max_jpy_per_trial")
    min_h=num(val(b,"minimum_labor_equivalent_hours"))
    ids=[
        ("V01","可行性と拠点運用","拠点管理者・配送員・配送事業者",
         f"S2は両方式でモデル配完100%。距離{delta('D_km')}km、荷待ち{delta('W_min')}分。最大同時待機5→3台、バース利用率は同水準。",
         "需要・当日の車両／積込枠・複数便・受付・休憩・準備の制約を現場台帳で確認し、変更・遅延を取り込んだ計画が運用できるか検証する。",
         "当日需要の被覆、未配・容量／休憩等の違反、走行距離、積込荷待ち・受付前経過、最大同時待機、占有率",
         "100%等は実験上の達成水準。必須制約・容量・許容待機は実環境で設定。",
         "需要と積込設備の結合を実運用で維持できて初めて、比較可能な業務計画になる。","E01 E02"),
        ("V02","策定期限と業務継続","拠点管理者・技術提供者・配送事業者",
         "S1〜S3のT000で計測前後6組が一致。Qの計時は量子回路シミュレーションを含む。",
         "入力確定から検証済み計画の公開までの締切を出庫・受付・通知から定め、失敗時にも古典方式又は既存計画で継続できることを検証する。",
         "終端間の実経過、期限内の可行計画率、失敗・再試行、代替発動・引継ぎ時間",
         "期限内の提供と代替確保は定性的要求。締切・許容失敗率・再試行上限は実環境で設定。",
         "配送の価値は必要時点までに使える計画の提供に依存し、予備計測だけでは遅延・障害への耐性を評価できない。","E03 E10"),
        ("V03","勤務条件別の投資採算","経営者・配送事業者・技術提供者",
         econ+f"受付始業・時間給全額反映ではQPU費上限{cap}円／試行。",
         "勤務実績・支払対象・走行電力・料金と導入・連携・保守・障害費を同じ計画や事業単位で照合し、事業者の増分NPVを評価する。",
         "日次業務便益、実労働費・所得、課金時間・試行数・実請求、増分NPV、条件別の許容費用",
         f"増分NPV≧0は工程4の経済性判定、{cap}円／試行とq=0の{min_h}人時／日はS2の条件付き成立閾値。拠点ごとに検証。",
         "始業と費用反映の条件で便益の符号が変わるため、料金だけで事業者の採算を判定できない。","E04 E05 E10"),
        ("V04","始業・所得・負荷の配分","経営者・拠点管理者・配送員・配送員間",
         f"S2は活動{delta('activity_h')}人時、受付前{delta('pre_h')}人時。モデル拘束は8:00起点で{delta('confinement_0800_h')}、受付起点で{delta('confinement_first_h')}人時。固定起点で拘束が延びた共通稼働枠は平均{num(f['slot'],1)}台。",
         "点呼・準備・受付前の在場義務、休憩・終業を踏まえ、所得・短縮時間の帰属・追加業務を協議し、負荷の集中を把握する。",
         "勤怠・作業／休憩・在場の実測、支払時間・所得、配送員別の拘束分布、余裕の使途、疲労や負荷の申告",
         "時刻・差は実験上の達成水準。勤務・給与・配分は定性的要求、許容幅・補償・現場の基準は実環境で設定。",
         "総活動が減っても受付前へ移る時間があり、平均の改善だけでは個別の負担や所得の変化を判定できない。","E02 E05 E06 E12"),
        ("V05","希望時間への適合と影響の分布","配送事業者・配送員・受取人・受取人間",
         f"S2の平均配送完了は{delta('completion_mean_s')}秒。早期化／後期化／同時は{shares}。モデル上は両方式100%配完。",
         "希望・約束時間、通知や変更の選択、受取方法を確認し、実配完・不在・再配達の変化を配送先や時間帯ごとに検証する。",
         "希望時間帯適合率、初回受取率・再配達、実配完時刻差の分布、最大級の遅れ、受取人の評価",
         "モデル時刻・配完率は実験上の達成水準。許容幅・サービス基準は実環境で設定。",
         "時刻の後期化は希望帯次第で影響が異なるため、希望帯と実際の引渡しを結び付ける必要がある。","E01 E06"),
        ("V06","古典計算による改善からの追加価値","配送事業者・拠点管理者・技術提供者",
         f"S2の荷待ち（OR-v1／固定経路受付調整／Q-v7）は{wait}分。Q-v7の対受付調整追加業務便益は受付始業・時間給条件で{money(r,'Q_vs_reference_B_pay1_jpy_day')}円／日。",
         "OR-v1に加え受付調整まで含む独立の改善古典システムを比較対象とし、同じ需要・業務条件、評価器、締切・費用境界で比較する。",
         "可行計画でのD/W・拘束・サービス、期限内の品質、採択までの全費用、失敗・代替運用の発生",
         "荷待ちはモデル観測、金額は条件付き比較。追加価値に必要な差、比較予算・ばらつきは実環境で設定。",
         "固定経路の補足候補だけでも荷待ちの大部分を削減でき、改善古典方式に対する増分を別途検証する必要がある。","E07 E08"),
        ("V07","費用・便益・リスクの帰属","配送事業者・拠点管理者・配送員・受取人・技術提供者",
         f"S2の受付始業・所得維持ではモデル拘束短縮の余地と算入業務便益{money(h,'B_jpy_day')}円／日が併存。時間給では所得差{money(b,'driver_income_Q_minus_OR_jpy_day')}円／日。",
         "便益の使途と帰属、契約・追加費用・障害負担、異議申立て、計画変更・停止・代替の決裁者を合意して検証する。",
         "事業者の支出・請求、技術提供者の提供原価、所得・勤務時間、サービス影響、障害費と責任の帰属",
         "合意手続と責任明確化は定性的要求。許容負担・配分は実環境で検証。",
         "事業者の労働費用削減と配送員の所得差は独立に評価し、負担の移転や二重計上を避ける。","E04 E05 E06 E10 E12"),
    ]
    third=[dict(zip(("要求ID","評価対象・争点","関係主体","形態IIで得られた知見","形態IIIが満たすべき条件",
                     "評価指標","要求水準・その区分","導出過程","根拠ID"),row)) for row in ids]
    hrd=[
        ("T01","V01 V04 V05","現場制約を表現し、可行性と分布の情報を引き継ぐ","古典アルゴリズム／ハイブリッド計算システム",
         "受付・積込・複数便・休憩、検証済みの勤務・サービス制約を入力として扱い、再評価・説明・比較に同じ定義を使用する。",
         "全需要の割当、制約違反、D/W、時刻差、拘束・偏り、制約変更後の再検証",
         "可行性と共通評価は定性的要求。制約と許容幅は実環境で設定。給与・契約の合意は形態III。",
         "勤務条件や時刻分布を計測可能にすることで、局所経路の改善を全体計画と実地評価に接続できる。","E01 E02 E06"),
        ("T02","V02","締切までの終端間時間と安全な代替","量子・古典ハイブリッド計算システム",
         "古典処理、変換・コンパイル、通信・同期、QPU実行、キュー・再試行、計画完成・採択・独立検証を同じ時計系で観測し、依存と並列を踏まえて締切内の可行計画と古典代替を評価する。",
         "受付から公開までの実経過、処理依存・重なり、期限内可行率、失敗率、代替復帰・品質",
         "締切・失敗許容は実環境で設定。QPUの許容秒とshots処理速度は未確定。",
         "拠点締切がシステム全体の上限となる。QPUへの時間配分は依存関係と実測を用いて別途決める。","E03 E10"),
        ("T03","V03 V06 V07","実機・古典・接続を含む費用と価値の測定","QPU／量子・古典ハイブリッド計算システム",
         "比較対象の計算費と品質・便益を同一境界で記録し、追加古典計算・実機連携・固定費を含めた同時予算で判定する。",
         "円／外側試行、課金タスク・shots・課金時間、再試行費、可行性、採択計画の業務便益",
         f"受付始業・時間給全額反映のS2でQPU費≤{cap}円／試行（追加古典計算費0）。q=0で純労務費削減換算≥{min_h}人時／日。ともに工程4の条件付き成立閾値。",
         "事業者の便益を超えない追加計算・連携費の組合せを要求とし、料金上限をQPUの実行時間に換算しない。","E04 E05 E07 E10 E11"),
        ("T04","V02 V06","局所問題の実行と候補品質の保証","QPU／量子アルゴリズム",
         "現行問題又は代替表現の実機回路を変換し、実行可能な復号候補の頻度・品質と、完成配送計画への効果を同条件の古典計算及び量子回路シミュレーション記録と照合する。",
         "局所規模、論理／物理量子ビット、変換後深さ、shots、回路評価、誤差・可行候補率、完成D/W",
         "12地点、49論理量子ビット、p=2、最大論理深さ10,911、S2約133万shots／外側試行は観測された計算資源量と現行設定。物理量子ビット・実機深さ・必要精度は未確定。",
         "論理表現を実機に載せた場合にも必要な候補品質を得られるかを検証する。観測資源は検証用の参照で、技術的下限は未確定。","E03 E08 E09 E10"),
        ("T05","V01 V06","役割分担と改善した古典方式との比較","古典アルゴリズム／量子アルゴリズム／量子・古典ハイブリッド計算システム",
         "受付調整・配車・最終検証などの古典計算処理と局所経路候補生成を切り分け、古典のみの改善を基準に処理選択を評価する。単独寄与を問う場合は局所候補生成だけを置換して比較する。",
         "区間ごとのD/W・活動、追加回路・shots、採択までの全費用・実経過、探索条件をそろえた品質",
         f"固定経路受付調整は追加shots 0の観測。ORのCP-SATのT000 CPU比はS1〜S3で{cp}。割当・予算・差の許容は実環境で設定。",
         "荷待ち改善の主要な部分を古典の受付処理が担えるため、量子を用いる処理には改良した古典方式に対する価値の検証が必要。","E03 E07 E08 E09"),
        ("T06","V02 V03 V04 V05 V07","計画・資源・影響・代替の追跡","量子・古典ハイブリッド計算システム",
         "同じ試行・計画IDで入力、版、候補、採否、期限、請求、エラーと代替、車両と配送先の影響を追跡できるようにする。共有・未分類CPUや未取得値を区別する。",
         "公開点の記録率、再現性、Process/RSSと請求、エラー分類、説明できる決裁記録、影響分布",
         "追跡は定性的要求。ログ粒度、開示範囲、保管、許容欠測は実環境で設定。責任・給与・補償の決裁は形態III。",
         "課金や遅延を影響・決裁と紐付けることで、費用・リスクの帰属を比較して検証できる。","E02 E03 E06 E10"),
    ]
    linked={r["要求ID"]:r for r in third}
    tech=[]
    for tid,parents,problem,target,req,metric,level,logic,evidence in hrd:
        tech.append({"技術要求ID":tid,"共通要求ID":parents,
                     "形態IIIにおける要求条件":"・".join(linked[k]["評価対象・争点"] for k in parents.split()),
                     "技術的な課題":problem,"要求の対象":target,"形態Iに還元する技術的要求":req,
                     "評価指標":metric,"数値・要求水準の区分":level,"導出過程":logic,"根拠ID":evidence})
    return third,tech


def evidence(f):
    a,b,h,r=f["a"],f["b"],f["hold"],f["reception"]
    s=f["s"]
    e=[]
    def entry(key,kind,claim,anchors,unknown):
        e.append((key,kind,claim,anchors,unknown))
    def loc(d,name,selection):
        return f"{rel(d/name)} [{selection}]"
    def d(key):
        return num(val(s[key],"Q_minus_OR"),sign=True)
    def m(row,field):
        return num(val(row,field),2)
    entry("E01",FORMAL,
          f"S2の正式各30計画。D {d('D_km')}km、W {d('W_min')}分、配完率両方式100%、平均配送完了差{d('completion_mean_s')}秒。",
          [loc(S3,"table05_quality_business_metrics.csv","scale=S2; D_km,W_min,completion_rate_pct,completion_mean_s"),
           loc(S1,"table02_delivery_service.csv","S2; completion_rate,completion_mean,early,late,equal")],
          "実需要の制約、希望・約束時間帯、完了・再配達・実地指標。")
    entry("E02",FORMAL,f"活動{d('activity_h')}、受付前{d('pre_h')}、固定／受付起点拘束{d('confinement_0800_h')}／{d('confinement_first_h')}人時。"
          f"8:00起点拘束が延びた共通稼働車両枠は平均{num(f['slot'],1)}台。",
          [loc(S3,"table05_quality_business_metrics.csv","S2; activity_h,pre_h,confinement_*,max_queued,berth_utilization_pct"),
           loc(S1,"analysis_metrics.csv","S2; vehicle_slots; slots_fixed_confinement_higher; outer_mean"),
           loc(S1,"table01_driver_workload.csv","S2; 固定起点・受付起点・活動・受付前")],
          "個人追跡、勤怠・作業・在場・疲労・配分。")
    entry("E03",PILOT,"各規模T000各版、12外側試行、6回帰比較PASS。Qの候補履歴は枝時計、共有親は波境界。"
          "OR-v1.5 CP-SAT排他CPUとQAOA-v7.5の古典計算処理A／量子回路シミュレーションを区分。",
          [loc(S2,"regression_check.csv","全6組"),loc(S2,"trial_resources.csv","arm=measured; outer_wall_s,outer_cpu_s"),
           loc(S2,"stage_resources.csv","OR; cp_sat_*"),loc(S2,"hybrid_cpu_partition.csv","S1〜S3; A,B,U"),
           loc(S3,"table04_cpu_partition.csv","全規模; total_cpu,classified_classical_cpu,simulator_cpu")],
          "実機の終端間時計・同時実行の依存関係、資源分布。")
    entry("E04",ECON,
          f"S2・時間給全額反映。A/B の日次便益{m(a,'B_jpy_day')}／{m(b,'B_jpy_day')}円、"
          f"許容QPU費{m(a,'q_max_jpy_per_trial')}／{m(b,'q_max_jpy_per_trial')}円／試行。NPV・許容初期投資の参照点はq=Δc=0。",
          [loc(S4,"table05_economic_thresholds.csv","scale=S2; salary_scenario=1; start_condition=A/B"),
           loc(S4,"table02_system_costs.csv","base_partial; 初期開発・年間保守")],
          "実機連携、信用できる課金境界、運用費、契約条件、実地労働費。")
    entry("E05",ASSUME,"S2基準は365日、1試行／日、3年、実質5%、開発4／6人月、保守7.8%。"
          "時間給全額反映の支払対象は休憩控除後のモデル拘束。所得維持条件での給与削減は0と扱う。",
          [loc(S4,"assumptions.csv","N,k,H,r,開発工数,alpha"),loc(S4,"economic_model.md","配送業務・情報処理と投資")],
          "始業調整の可否、支払対象、所得維持、反映率、休憩・残業・準備。")
    entry("E06",FUTURE,"業務改善による価値の創出、便益の帰属、費用負担、リスク分配、意思決定の争点。"
          "希望時間、給与、疲労、既存稼働での余裕時間利用は実地検証事項。",
          [loc(S1,"table03_stakeholder_interests.csv","全争点"),loc(S1,"type3_requirements.csv","勤務・受取・費用負担"),
           loc(S4,"table06_stakeholder_economic_interests.csv","S2の4条件"),
           loc(S4,"type1_type3_requirements_inputs.csv","形態III")],
          "当事者の選好・実際の利害、費用・便益の帰属、合意を要する許容値。")
    entry("E07",ECON,
          f"保存候補の固定経路受付調整。S2のWは{num(val(r,'reception_W_min'))}分、Qとの差{num(-val(r,'Q_incremental_vs_reception_W_min'))}分。"
          f"受付始業・時間給の追加業務便益{m(r,'Q_vs_reference_B_pay1_jpy_day')}円／日。",
          [loc(S4,"classical_reception_reference.csv","S2; reception_W_min, Q_incremental_vs_reception_W_min, Q_vs_reference_B_pay1_jpy_day"),
           loc(S3,"table03_hybrid_stage_quality.csv","S2; stage=initial_reception; added_shots=0"),
           loc(S3,"table03c_formal_hybrid_statistics.csv","S2; initial_reception; W_min_reduced")],
          "独立に動く改良古典方式の計画品質・全費用、同一予算比較、量子計算単独の寄与。")
    entry("E08",FORMAL,"0→1、1→5、5→10回の反復区間のkm／百万shotsが規模によって異なる。"
          "S1・S2は区間進行で低下、S3は終盤の効率が中盤より高い。",
          [loc(S3,"table02_quantum_resource_quality.csv","正式0/1/5/10反復"),
           loc(S3,"table02b_quantum_marginal.csv","全規模; ratio_pooled_km_per_million")],
          "異なる投入量や候補方策による因果効果、古典計算のみの対照に対する増分。")
    entry("E09",FORMAL,"12地点・49論理量子ビット・p=2・最大論理深さ10,911。S2の正式外側1試行・全4枝の平均shots約133万。",
          [loc(S3,"quantum_local_resources.csv","3600件; local_n,logical_qubits,p,logical_depth"),
           loc(S3,"table02c_quantum_formal_outcomes.csv","S2; circuits_mean,shots_mean,optimization_eval_mean,final_eval_mean"),
           loc(S2,"quantum_resources.csv","arm=measured; grain=local/outer; T000参照")],
          "実機変換、物理量子ビット、必要精度、確保可能な候補品質、最低計算資源。")
    entry("E10",FUTURE,"共有親・未分類・実機依存の処理と費用。外側締切とQPUへの時間配分を確定する実運用証拠は未取得。",
          [loc(S2,"resource_measurement_gaps.csv","Q共有親、実機変換、正確なRSS境界"),
           loc(S3,"data_gaps.csv","共有親・実機・課金"),
           loc(S4,"type1_type3_requirements_inputs.csv","形態I/IIIの要件入力"),
           loc(S4,"validation_report.md","表と閾値の検証")],
          "業務締切と許容失敗、実機の費用・待機・通信・再試行、代替責任。")
    entry("E11",PUBLIC,"公開の古典計算料金・QPUタスク／shots・時間課金は参照。"
          "経済性判定には実契約の課金境界を用いる。",
          [loc(S4,"sources.md","古典計算・量子実機を用いた計算の料金参照"),
           loc(S4,"table02_system_costs.csv","public_proxy_current_sim,public_QPU_reference,target_unknown"),
           loc(S3,"table06_economic_inputs.csv","正式量子資源・T000・未取得実機費")],
          "実機性能・同等品質、課金単位、将来・実契約の単価や請求。")
    entry("E12",ECON,f"受付始業で所得維持の場合の算入業務便益{m(h,'B_jpy_day')}円／日、"
          f"時間給全額反映時の配送員所得差{m(b,'driver_income_Q_minus_OR_jpy_day')}円／日。",
          [loc(S4,"table03_operational_benefits.csv","S2; start_condition=B; salary_scenario=1/2"),
           loc(S4,"table06_stakeholder_economic_interests.csv","受付始業・所得維持／時間給")],
          "勤務実績、支払対象時刻、手当・実賃金、収入配分。")
    return {key:(kind,claim,anchors,unknown) for key,kind,claim,anchors,unknown in e}


def read_through_evidence(third,tech,items,sources):
    trace=[]
    positions={r["要求ID"]:r for r in third}
    ids=set(positions)
    require(len(third)==len(ids) and len({r["技術要求ID"] for r in tech})==len(tech),"unique requirement IDs")
    for r in tech:
        parents=set(r["共通要求ID"].split())
        require(parents and parents<=ids,r["技術要求ID"])
        require(set(r["根拠ID"].split()) & set(k for id in parents for k in positions[id]["根拠ID"].split()),r["技術要求ID"])
    for r in third+tech:
        if "技術要求ID" in r:
            item_id=r["技術要求ID"]
            parent=r["共通要求ID"]
            target="形態I"
            condition=r["形態Iに還元する技術的要求"]
        else:
            item_id=parent=r["要求ID"]
            target="形態III"
            condition=r["形態IIIが満たすべき条件"]
        for ref in r["根拠ID"].split():
            kind,claim,anchors,unknown=items[ref]
            require(all(x.split(" [")[0] in sources for x in anchors),(item_id,ref))
            trace.append(dict(要求ID=item_id,共通要求ID=parent,要求条件=condition,還元先=target,根拠ID=ref,
                              導出元の知見=claim,**{"根拠ファイル・該当箇所":" | ".join(anchors)},
                              導出過程=r["導出過程"],根拠の区分=kind,未検証事項=unknown))
    require({r["根拠ID"] for r in trace}==items.keys(),"evidence use")
    require({k for r in tech for k in r["共通要求ID"].split()}==ids,"all physical requirements covered")
    return trace


def unsettled():
    return [dict(zip(("共通要求ID","技術要求ID","未確定の要求水準","確定主体・根拠","検証方法","現在の区分"),row))
            for row in (
        ("V01","T01 T05","当日需要、時間窓、容量、バース・休憩などの制約と許容待機","拠点管理者、受注と当日配車台帳",
         "需要・受付・出庫・帰着・休憩を計画と照合。実地の例外と調整時の制約も検証。","実環境で設定"),
        ("V02","T02 T04 T06","策定期限、許容失敗率、再試行・代替を発動する条件","拠点管理者・配送事業者・技術提供者",
         "入力確定・告知・運用締切、障害と復帰を同じ時計で観測し、必要期限と継続水準を合意。","実環境で設定"),
        ("V02 V06","T02 T04","実機での許容実行時間、スループット、物理量子ビット数、変換後深さ、必要精度","技術提供者と現場が設定した品質・期限",
         "対象実機の変換、キュー、通信、並列依存、成功・採択品質を記録。終端間の締切と別に実機能力を確かめる。","未確定"),
        ("V03 V06 V07","T03 T06","実契約の費用差、課金対象時間、追加投資・保守・障害費と事業所別q上限","事業者・技術提供者、契約と請求",
         "独自開発又は契約見積り、古典・実機・共有の請求境界、稼働日・便益を照合し既存式を再計算。","実環境で検証"),
        ("V04 V07","T01 T06","勤務開始の可否、給与・所得維持、余裕時間の使途、負荷偏りの許容","経営者・拠点管理者・配送員",
         "点呼・在場・実作業・勤怠・支払の突合、スロットと個人の区別、負荷の分布を検討。","実環境で設定・検証"),
        ("V05 V07","T01 T06","受取人の希望・約束時間帯と再配達の許容水準","配送事業者・受取人",
         "希望情報、連絡・変更、実配完・初回受取・不在・再配達を時間帯・配送先別に追跡。","実環境で設定"),
        ("V06","T03 T04 T05","改善古典方式の計画・全費用、追加価値の判定と比較予算","拠点管理者・配送事業者・技術提供者",
         "OR-v1に加え独立の受付調整型を同じ需要・制約・締切で評価。単独寄与は局所候補生成のみを差し替えた比較。","今後の検証事項"),
        ("V07","T06","費用・便益の配分、決裁権、開示範囲、障害負担と停止権","関係主体間の合意",
         "候補の承認・変更・停止・代替の実記録を費用・便益、受取と就業への影響に結び付けて評価。","実環境で設定・検証"),
    )]


def write_csv(path, rows):
    with path.open("w",encoding="utf-8",newline="") as out:
        w=DictWriter(out,fieldnames=list(rows[0]),lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def main():
    parser=ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir",type=Path,default=OUT)
    parser.add_argument("--thesis-git",type=Path,help="Optional local read-only Git mirror to verify the recorded chapter blobs")
    args=parser.parse_args()
    dest=args.output_dir.resolve()
    require(dest!=GROUP and not any(dest.is_relative_to(p) for p in INPUTS)
            and (args.thesis_git is None or not dest.is_relative_to(args.thesis_git.resolve())),"separate destination")
    sources=verify_inputs(args.thesis_git)
    f=facts()
    third,tech=requirements(f)
    trace=read_through_evidence(third,tech,evidence(f),sources)
    pending=unsettled()
    names={"table01_type3_requirements.csv":third,"table02_type1_technical_requirements.csv":tech,
           "requirements_traceability.csv":trace,"unresolved_requirements.csv":pending}
    dest.mkdir(parents=True,exist_ok=True)
    for name,data in names.items():
        write_csv(dest/name,data)
    render(dest,f,third,tech,trace,THESIS_URL)
    outputs=list(names)+["figure01_research_forms_model.svg","validation_report.md","REPORT.md"]
    manifest={"analysis":"Stage 5 research forms and requirements; OR-v1 vs Q-v7",
              "thesis":{"repository":"tkm-sano/kmd-thesis","commit":THESIS_COMMIT,"access":"read-only",
                        "files":{name:dict(git_blob=info[0],sha256=info[1],url=THESIS_URL+name+"#"+info[2])
                                 for name,info in THESIS.items()}},
              "sources":sources,
              "scripts":{rel(p):sha(p) for p in sorted(Path(__file__).parent.glob("*.py"))},
              "output_sha256":{name:sha(dest/name) for name in outputs}}
    (dest/"analysis_manifest.json").write_text(json.dumps(manifest,ensure_ascii=False,indent=2,sort_keys=True)+"\n",encoding="utf-8")
    print(f"PASS: {len(third)} Type III, {len(tech)} Type I, {len(trace)} evidence links, {len(outputs)+1} files")


if __name__=="__main__":
    main()
