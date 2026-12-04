from audit import BASE, DETAIL, ORIGINAL_Q, ROOT, SCALES, STAGES, display, rel
from presentation import A1, A2, A3, A4, A5, G1, G2, requirements_links

THESIS_SHA = "5619c145b0fed9d91f693e2b16047f9ebf29fce6"
THESIS_URL = "https://github.com/tkm-sano/kmd-thesis/blob/" + THESIS_SHA
OLD_FIGURES = ROOT / "output/thesis_results_and_economics/experiment_v1"
RQ_PATH = ROOT / "docs/research/research_question_20261127_v1/FREEZE_SPEC.md"
STATS_PATH = ROOT / "docs/research/statistical_scope_20261125_grouped_formal_v3/FREEZE_SPEC.md"

SCRIPTS = {
    1: "analyze_or_v1_q_v7_stakeholders.py",
    2: "stage2_resource_pilot_20261203",
    3: "stage3_resource_quality_20261204",
    4: "stage4_economics_20261204",
    5: "stage5_research_requirements_20261204",
}
MERGED = {
    1: {"table01_driver_workload.csv":A3,"table02_delivery_service.csv":A3,"table03_stakeholder_interests.csv":A5,"figure01_stakeholder_model.svg":G2,"type3_requirements.csv":A5},
    2: {"hybrid_cpu_partition.csv":A2},
    3: {"table01c_classical_stage_cpu.csv":A1,"table02b_quantum_marginal.csv":A1,"table03_hybrid_stage_quality.csv":A2,"table04b_q_cpu_composition.csv":A2,"table05_quality_business_metrics.csv":A3},
    4: {"table02_system_costs.csv":A4,"table03_operational_benefits.csv":A4,"table04_cost_benefit_comparison.csv":A4,"table05_economic_thresholds.csv":G1,"table06_stakeholder_economic_interests.csv":A5,"classical_reception_reference.csv":A2,"figure01_economic_feasibility.svg":G1},
    5: {"table01_type3_requirements.csv":A5,"table02_type1_technical_requirements.csv":G2,"figure01_research_forms_model.svg":G2},
}
APPENDIX = {
    1: ("analysis_metrics.csv",),
    2: ("measurement_spec.md","stage_resources.csv","process_resources.csv","regression_check.csv"),
    3: ("data_dictionary.md","table01_classical_resource_quality.csv","table01b_classical_intervals.csv","table02c_quantum_formal_outcomes.csv","table03b_hybrid_intervals.csv","table04_cpu_partition.csv","table05b_quality_business_joint.csv","descriptive_statistics.csv","table06_economic_inputs.csv","table03c_formal_same_route_pairs.csv"),
    4: ("economic_model.md","table01_economic_assumptions.csv","sensitivity_analysis.csv","public_qpu_references.csv"),
    5: ("table02_type1_technical_requirements.csv","requirements_traceability.csv","unresolved_requirements.csv"),
}
CORE = {
    1: "配送員・配送先・関係主体の評価",
    2: "予備計測の時間・プロセスCPU・RSS・回帰",
    3: "探索段階・投入資源・配送計画品質の関係",
    4: "費用便益・条件付き投資採算・受付調整",
    5: "形態IIIの検証条件・形態Iへ還元する要求",
}
INPUTS = {
    1:"正式180件の業務詳細と保存済み経済条件",
    2:"両方式・各規模T000の計測前後12実行",
    3:"正式180件と予備計測T000・全4枝",
    4:"正式180件、T000、公開情報、受付調整候補360枝",
    5:"工程1〜4の検証済み結果と論文第1・3章",
}
LABELS = {
    "REPORT.md":"工程統合報告","validation_report.md":"検証報告",
    "analysis_manifest.json":"分析来歴と出力SHA-256","experiment_manifest.json":"登録条件と原記録のハッシュ",
    "sources.md":"公開情報の出典・適用範囲","data_dictionary.md":"定義・単位・計測境界",
    "analysis_metrics.csv":"配送員・配送先の試行別指標と集計",
    "stage_resources.csv":"工程別の排他的CPU時間・実経過時間",
    "process_resources.csv":"親子・共有親を分けたプロセス別計測",
    "memory_samples.csv":"サンプリングされたプロセスRSS",
    "search_trace.csv":"候補順・量子投入量・探索品質",
    "measurement_overhead.csv":"計測前後の単一ペアの観測差",
    "regression_check.csv":"6組の計測前後の採択・品質一致",
    "requirements_traceability.csv":"V01〜V07・T01〜T06の根拠42件",
    "unresolved_requirements.csv":"実機・現場で初めて決まる要求値",
}


def inventory():
    rows, appendix = [], []
    for stage,p in STAGES.items():
        files = sorted(file for file in p.iterdir() if file.is_file())
        for file in files:
            name = file.name
            target = MERGED[stage].get(name)
            if target:
                how = "他の図表に統合"
            elif name in APPENDIX[stage]:
                how = "付録に掲載"
            elif name=="table01_economic_assumptions.csv":
                how = "他の図表に統合"
            elif name.startswith(("table","figure")):
                how = "重複等のため本文には掲載しない"
            else:
                how = "検証用資料として保存"
            detail = LABELS.get(name, (f"{CORE[stage]}。統合先 {target}" if target else f"{CORE[stage]}の個別記録（{file.stem}）"))
            rows.append((stage,name,rel(file),detail,INPUTS[stage],
                         "原記録・設定／既存検証報告で確認" if stage==2 and name=="experiment_manifest.json" else "再生成一致",how))
            if name in APPENDIX[stage]:
                appendix.append((f"工程{stage}",name,rel(file),detail,"付録候補。保存済み実体を参照"))
        for folder in sorted(file for file in p.iterdir() if file.is_dir()):
            count = sum(1 for a in folder.rglob("*") if a.is_file())
            rows.append((stage,folder.name+"/",rel(folder)+"/",f"来歴・実行証拠の束（{count}ファイル）",INPUTS[stage],
                         "保存SHA・再生成の入力として確認","検証用資料として保存"))
        path = ROOT / "scripts" / SCRIPTS[stage]
        code_paths = sorted(path.glob("*.py")) if path.is_dir() else [path]
        for code in code_paths:
            rows.append((stage,code.name,rel(code),"分析・実行・計測の実装",INPUTS[stage],
                         "分析入口を再生成。実験起動用は来歴確認","検証用資料として保存"))
    for file in ("experiment_manifest.json","data_dictionary.md","validation_report.md","computational_resources.csv"):
        appendix.append(("正式詳細",file,rel(DETAIL/file),"計画・評価・資源の原記録","検証用資料"))
    appendix.append(("既存本文","6.1正式系列の差し替え入力",rel(STAGES[3]/"formal_plan_quality.csv"),"正式180件からD/W・規模別両立割合を確定","既存図表だけを更新するための入力"))
    return rows,appendix


def traceability():
    links = [
        (A1,"古典・S1〜S3","3","table01c_classical_stage_cpu.csv","scale、T000／routing_cpu_s、cp_sat_cpu_s、D/W reduced","排他CPUの工程和。固定初期計画からの削減"),
        (A1,"量子・反復0→1→5→10","3","table02b_quantum_marginal.csv","scale、interval／mean_added_shots_all4、mean_distance_reduced_per_branch_km","全枝のshotsと枝平均距離を同期間で照合"),
        (A2,"CP-SATシェア","3","table01c_classical_stage_cpu.csv","scale／cp_share_pct、outer_cpu_s","試行総CPU時間を分母"),
        (A2,"QAOA CPU区分","2","hybrid_cpu_partition.csv","scale／classical_retained_cpu_ns、simulator_cpu_ns、unclassified_cpu_ns","同一CPU境界。実機Cは未観測"),
        (A2,"受付調整","4","classical_reception_reference.csv","S2／OR_W_min、reception_W_min、Q_W_min、added_circuits、added_shots","正式比較と補足候補の性質を明示"),
        (A3,"活動・受付前・モデル拘束・配完時刻","3","table05_quality_business_metrics.csv","S1〜S3／Q_minus_OR_exact","正式試行毎の算出を再集計"),
        (A3,"車両数・配完・車両間ばらつき","1","analysis_metrics.csv","configured、active、activity_sd、slots_fixed_confinement_higher、slots_comparable、completion_rate","試行内分母・外側試行30の平均"),
        (A3,"配送先別時刻","1","analysis_metrics.csv","category=service／early、late、equal","共通OR計画を参照し配送先IDを照合"),
        (A4,"絶対費用","4","table02_system_costs.csv","S2、base_partial／初期開発、年間保守、年間情報処理費","実機費未取得とq＝Δc＝0の評価を区別"),
        (A4,"労働費・走行電力費","4","table04_cost_benefit_comparison.csv","S2、B、1／年間労働費、年間車両走行電力費","該当条件の年額。実支出は実環境で測定"),
        (A4,"日次便益・所得・NPV・境界","4","table05_economic_thresholds.csv","S2 A/1、B/1、B/2／正確値","仮定を維持して金額と丸めを再計算"),
        (G1,"境界と2始業点","4","figure01_economic_feasibility.svg","S2シナリオ","数値を引き継ぎ、上限と下限の固定条件を明示"),
        (G1,"閾値3,029.83と1.350","4","table05_economic_thresholds.csv","S2 B/1／q_max、minimum_labor_equivalent_hours","NPVゼロの条件式と座標を照合"),
        (A5,"関係主体の一致・不一致","1","table03_stakeholder_interests.csv","業務・家計・サービス","観測された業務指標を条件付き利害として要約"),
        (A5,"企業と人への別評価","4","table06_stakeholder_economic_interests.csv","8:00固定、受付始業、所得維持、余裕時間","費用の負担・所得・サービスの帰属を比較"),
        (G2,"関係主体への影響の経路","1","figure01_stakeholder_model.svg","業務／勤務と給与／企業・配送員・受取人","個別評価軸と条件の経路に集約"),
        (G2,"形態I／II／IIIと今後の更新","5","figure01_research_forms_model.svg","形態間の方向","形態I・IIIへの還元と将来の更新を単一図へ統合"),
        (G2,"技術的要求の出典","5","table02_type1_technical_requirements.csv","T01〜T06／共通要求ID","詳細は付録台帳から参照"),
    ]
    return [(fig,item,rel(STAGES[int(stage)]/name),key,notes) for fig,item,stage,name,key,notes in links]+requirements_links()


def thesis_audit(joint):
    s3 = joint["S3"]["both_reduced"]
    return [
        ("TH01","FAIL","第6章6.1.1〜6.1.3の表3点・考察の系列",f"{THESIS_URL}/6-results-jp.tex#L23-L203 ／ {rel(OLD_FIGURES/'verification_v1.json')}",
         "現行稿と既存図表の基礎データはOR-v1／Q-v1。S2の総荷待ち時間削減89.491分・距離0.464 kmは旧系列。",
         "正式Q-v7ではS2の削減155.341分・0.467 km。総走行距離の平均はS1で増加、S2・S3で削減。",
         "6.1の既存枠・番号を保ち、Qの平均・標本SD・削減率・解釈を正式系列から差し替える。工程6の7点は正式系列。"),
        ("TH02","FAIL","第6章6.1.3〜6.1.4の図2組・両立解釈",f"{THESIS_URL}/6-results-jp.tex#L207-L276 ／ {rel(STAGES[3]/'formal_plan_quality.csv')}",
         "Q-v1の差分・分布を用いた既存図組とS3の両立6/30（20.0%）。",
         f"OR共通参照で両指標が厳密に減った件数はS1／S2／S3＝1／30／{s3}件（S3は73.3%）。",
         "既存の削減率分布と3規模散布図を正式180件から再作図し、両立達成割合・仮説の記述を更新する。新規実験は不要。"),
        ("TH03","FAIL","第4章のQAOA候補生成・評価順",f"{THESIS_URL}/4-methodology-jp.tex#L791-L847 ／ {rel(ORIGINAL_Q/'DESIGN.json')}",
         "現行稿は反復ごとに受付変更候補1件などを同段階で評価する説明。正式Q-v7は距離探索と受付付き評価を段階化。",
         "正式設計は各枝10反復の距離探索、初期受付評価、共通受付付き25＋15＋10枠。実候補の件数と予算上限を区別する。",
         "掲載前にQ-v7の正式設計・採択仕様に説明を合わせる。旧手順は履歴として出典と区別する。"),
        ("TH04","FAIL","第5章のMPS診断件数と並列運用",f"{THESIS_URL}/5-experiments-jp.tex#L239-L253 ／ {rel(ORIGINAL_Q/'DESIGN.json')} ／ {rel(STAGES[3]/'table02c_quantum_formal_trials.csv')}",
         "現行稿に87,993件、異なる試行を逐次実行との説明。正式Q-v7では各4枝で回路評価87,330回。正式Qでは複数外側試行を同一波で実行。",
         "量子回路件数、数値診断の対象・件数、波の計時境界を独立に整理。予備計測T000の計時を正式の計時と混ぜない。",
         "正式の各枝ログを使い、診断の照合範囲を明示して第5章を修正。付録の将来掲載候補も同じ系列へ整合する。"),
    ]


def open_issues():
    return [
      ("TH01–TH04","要修正（既存稿）","現行第4・5章の手順と第6章6.1の図表・解釈にQ-v1等が残る","掲載前に既存の枠を正式記録へ整合。新規実験は不要","final_audit.csv"),
      ("L01","研究範囲の限界","固定3需要・正式各30外側試行。T000は各規模1件","計算資源の分布または同一資源条件での優劣を推論しない","工程2・3の検証報告"),
      ("L02","研究範囲の限界","実機のQPU性能・時間・キュー・信頼性・価格が未取得","実装可能な回路変換、通信、課金単位、計画公開の期限を実機・実環境で検証","T02・T03・T04・T06"),
      ("L03","研究範囲の限界","物流拠点の勤務・給与・希望時間・受取と再配達の実測が未取得","実環境で条件を確定。条件付きの便益と各主体への効果を分ける","V03・V04・V05・V07"),
      ("L04","研究範囲の限界","受付調整の独立古典システム費用・同一条件での量子単独の効果が未確定","改善済み古典方式との比較を形態IIIへ。67.05円は過程内候補に対する条件付き便益","V06・T05"),
      ("L05","研究範囲の限界","保存済みCPUの未分類・共有親と実機依存の部分","共有親は単試行に配賦しない。実機運用の絶対費用は未取得として表示","工程2計測仕様・工程4費用表"),
      ("L06","出典の残存事項","指定名の追加調査ファイルと正式実行ソースのGitコミットを未特定","確認済み一次資料・保存台帳と凍結ミラー及び登録ハッシュを使用","sources.md、正式詳細の分析マニフェスト"),
    ]


def summary_audit(joint):
    return [
        ("AU01","PASS","正式実験系列と180採択計画",rel(DETAIL/"experiment_manifest.json"),
         "両方式×3規模×30件。計画・採択受領書のSHAと正式D/Wが一致。ORは各規模の物理ハッシュが1種類。",
         "Q-v7のOBSERVATIONSはmethodで絞る。比較系列を同一試行番号で対応付けない。","正式入力と出力SHAはマニフェストに記録。"),
        ("AU02","PASS","数値・単位・計画品質",rel(STAGES[3]/"table05_quality_business_metrics.csv"),
         "S1〜S3のD/W、4種の業務時間、配送完了時刻の21差分を正式詳細から再算出した。",
         "秒、分、人時、距離を原記録から変換。S2／S3の平均D/Wはともに削減、S1の距離は増加。",
         "統計単位は外側試行。時計差や増減の正はQAOA側増加。"),
        ("AU03","PASS","計測前後の採択・T000の証拠",rel(STAGES[2]/"regression_check.csv"),
         "合計12実行・6組ですべて物理ハッシュとD/Wが一致。",
         "正式30試行の平均・分布とは別の計測。候補内部の完全な時計は記録対象外。",
         "T000指定を表示。全規模で代表分布の推論を行わない。"),
        ("AU04","PASS","計測の境界と排他的CPUの和",rel(STAGES[2]/"stage_resources.csv")+" ／ "+rel(STAGES[2]/"hybrid_cpu_partition.csv"),
         "ORの工程別排他CPU、CP-SAT比率、QのA+B+未分類を各規模で総CPUと照合。共有親は別区分。",
         "実経過時間、課金時間、CPU積算を別単位で表示。欠測は0補完しない。Cは未観測。",
         "比較は記録された境界内に限る。RSSは同時観測の最大値。"),
        ("AU05","PASS","全4枝の回路・shotsと論理規模",rel(STAGES[3]/"quantum_local_resources.csv"),
         "360枝・3,600局所問題から87,330回と119,730,000 shotsを復元。1,000／10,000 shotsの和を照合。",
         "49論理量子ビット、p=2、深さ10,911は現行回路。課金タスク・物理量子ビットは別。",
         "提供者の課金方式は一次資料・工程4台帳に追跡可能。"),
        ("AU06","PASS","固定経路受付調整",rel(STAGES[4]/"classical_reception_reference.csv"),
         "360枝の補足候補と外側採択90件を区別。S2の荷待ちは280.450／125.733／125.109分。追加0回・0 shots。",
         "0.624分と67.05円はQAOA過程内候補と比較した差。独立古典方式の計算費は未取得。",
         "追加価値を独立比較で検証する条件を表5に残す。"),
        ("AU07","PASS","経済計算と二重計上",rel(STAGES[4]/"table05_economic_thresholds.csv")+" ／ "+rel(STAGES[4]/"economic_model.md"),
         "正式の休憩を除くモデル拘束時間で労働費・賃金、距離で電力費を再算出。18条件のNPV、上限、B最小値を照合。",
         "運転・活動・荷待ちの時間差を労務費に加算しない。初期投資を年等価額と重ねない。共通費絶対額は未取得。",
         "q＝Δc＝0の条件と未知の実費を分離。非負料金では8:00固定のシナリオは不成立。"),
        ("AU11","PASS","既往の部分便益と工程4の便益差",rel(STAGES[4]/"legacy_benefit_crosscheck.csv"),
         "S2の旧評価は受付始業5,987.90円／日、8:00固定−2,424.90円／日。最新は両条件とも143.51円／日高い。",
         "旧式の活動時間と受付前から、最新の休憩を除くモデル拘束へ変更し、その他時間差0.0625人時が反映された。旧式のCPU控除は0円。",
         "本文の費用便益とNPVは工程4の同一算入範囲で統一。"),
        ("AU08","CONDITIONAL PASS","公開情報の適用範囲と出典",rel(STAGES[4]/"sources.md"),
         "労働費・賃金・電費・電力・開発費・保守率を一次資料と照合。指定名の追加調査資料は保存台帳等で代替。",
         "横断的な公表統計と公表料金。取引見積り・将来価格・実際の給与に一般化しない。",
         "本文では参照値、分析仮定、未取得の区別と出所を併記すれば利用できる。"),
        ("AU09","PASS","関係主体と形態I・IIIの解釈",rel(STAGES[5]/"requirements_traceability.csv"),
         "形態IIの観測値、条件付き経済性、現地の要検証事項を分離。V01〜V07とT01〜T06、根拠42件。",
         "効率化・所得・自由時間・疲労・希望時刻はそれぞれ別。実環境の利害・因果・量子優位性を断定しない。",
         "既存の研究目的・第3章の分類と一致。実機・現場の基準値は今後設定。"),
        ("AU10","PASS","本文候補の整理と再生成","artifact_inventory.csv ／ figure_table_traceability.csv ／ validation_report.md",
         "追加図表を表5点と図2点に統合。詳細の指標・履歴・根拠を参照で維持。",
         "図表番号は整理番号。掲載幅14.6 cmでSVGの線・文字を確認。",
         "現行本文との統合前にTH01〜TH04を解決。"),
    ] + thesis_audit(joint)


def sources_md():
    return f"""# 出典台帳

正式系列、保存日時、原記録と生成スクリプトのSHA-256は [マニフェスト](analysis_manifest.json)。工程4で使用した料金の公表年・参照日・通貨・税・掲載箇所は同工程の [出典台帳](../{STAGES[4].name}/sources.md) に揃う。以下は2026年12月4日に再照合した主要資料。

| 項目 | 照合結果と適用範囲 | 出典 |
|---|---|---|
| 賃金 | 2025年賃金構造基本統計調査の加工値。全国・一般労働者1,893円／人時。残業代・賞与を含む職業分類の参考値。 | [厚生労働省 job tag](https://shigoto.mhlw.go.jp/Occupation/Detail?occupationId=483) |
| 事業者の労働費用 | 就労条件総合調査・第16表、「運輸業，郵便業」月額378,498円／現金給与312,044円。賃金参照値に比率を乗じると2,296.14円／人時。母集団が異なる参考換算。 | [厚生労働省 令和3年就労条件総合調査](https://www.mhlw.go.jp/toukei/itiran/roudou/jikan/syurou/21/dl/gaiyou03.pdf#page=1) |
| 開発単価 | p.21図表2-8-1の回帰係数127.14万円／人月。税の統一は未確認。開発4・6人月は分析上の設定。 | [JUAS 2025年版](https://juas.or.jp/cms/media/2025/03/25swm.pdf#page=21) |
| 保守費 | 図表H 2-80、稼働後の狭義保守の5年平均7.8%。追加開発平均12.0%は別。一定の率を各年に用いる分析上の設定。 | [JUAS ソフトウェアメトリックス調査2020](https://juas.or.jp/cms/media/2020/05/20swm.pdf) |
| 距離比例電力費 | 電費127 Wh/km、法人関東スタンダードL第3段階40.54円／kWh、低圧12月−4.65円、2026年度賦課金4.18円。参照月・税抜の計算は0.127×(40.54−4.65＋4.18)÷1.10。 | [車両の主要諸元](https://www.mitsubishi-motors.co.jp/lineup/minicab_ev/spec/spe_02.html)・[法人電力料金](https://www.tepco.co.jp/jiyuuka/sp/service-corporate/kanto/standard/index-j.html)・[12月分燃料費調整](https://www.tepco.co.jp/ep/notice/pressrelease/2026/pdf/261029j0202.pdf#page=1)・[賦課金](https://www.meti.go.jp/press/2025/03/20260319004/20260319004.html) |
| クラウド・QPU課金 | 割当・請求境界、回路評価とタスク、shot、時間・予約は別。公開額面は形式換算用。実構成・実費と将来の価格は未確定。 | [Fargate](https://aws.amazon.com/jp/fargate/pricing/)・[Braket](https://aws.amazon.com/braket/pricing/)・[Program sets](https://docs.aws.amazon.com/braket/latest/developerguide/braket-batching-tasks.html)・[IBM Quantum](https://www.ibm.com/quantum/products) |
| 研究の定義 | 正式RQは規模ごとのDとWを評価対象とする。論文の第1章・第3章を読取専用で照合。 | [章1]({THESIS_URL}/1-intro-jp.tex#L24-L34)・[章3]({THESIS_URL}/3-relatedworks-jp.tex#L146-L188)・[第3章の本研究の位置付け]({THESIS_URL}/3-relatedworks-jp.tex#L316-L318) |
| 現行稿の旧系列 | 既存の図表生成記録はOR-v1とQ-v1を対応付ける。現行稿の記載値と一致する古い比較を確認。 | [既存図表の検証記録](../../thesis_results_and_economics/experiment_v1/verification_v1.json)・[現行章6]({THESIS_URL}/6-results-jp.tex#L23-L276) |

指定名 \x60economic_evaluation_additional_research_20261202.md\x60 は工程4で同定できなかった。保存版の公開情報台帳、工程4の確認済み出典および上の一次資料から来歴を確認した。 [保存台帳](../../thesis_discussion_economics_20261202_or_v1_q_v7/inputs/notion_public_sources.md)・[Notion台帳](https://app.notion.com/p/fda152f42ce18209bb6681d91232d1ac)
"""


def proposed_contents():
    return f"""# 修正後の目次案

2026年12月4日に、論文のコミット \x60{THESIS_SHA}\x60 を読み取り専用で確認。第1章の目的と第3章の形態I・II・IIIを維持する。第5章には現在5.1〜5.3があり、第6章には現行の6.1〜6.5がある。5.4を追加し、配送業務を6.3に配置して、費用・便益と検証条件を後ろへ移す。現行6.1の枠・主要図表を確保したまま、正式Q-v7へ整合すべき箇所を監査台帳に記録した。本文幅は14.6 cm。 [第5章]({THESIS_URL}/5-experiments-jp.tex)・[第6章]({THESIS_URL}/6-results-jp.tex)・[組版設定]({THESIS_URL}/kmd-thesis.sty#L218)

## 第5章　実験及び評価方法

- 5.1　実験環境
- 5.2　計算条件
- 5.3　実験手順
- 5.4　追加分析の方法
  - 5.4.1　計算資源の計測方法
  - 5.4.2　配送業務に関する評価方法
  - 5.4.3　費用及び便益の算出方法

5.4には方法、計測境界と前提条件を置く。正式実験の各規模30試行と、T000の計測条件・並列処理の違いを説明する。費用前提の詳細と公開資料は付録候補。

## 第6章　結果と考察

- 6.1　実験結果
  - 6.1.1　総走行距離
  - 6.1.2　総荷待ち時間
  - 6.1.3　総走行距離と総荷待ち時間の削減の両立
  - 6.1.4　配送規模による改善傾向の差異
- 6.2　計算資源と配送計画品質の関係
  - 6.2.1　古典計算資源の投入量と配送計画品質
  - 6.2.2　量子計算資源の投入量と配送計画品質
  - 6.2.3　古典計算と量子計算の役割分担
- 6.3　配送業務への影響
  - 6.3.1　配送員の業務時間及び作業負荷
  - 6.3.2　配送サービス水準
- 6.4　量子計算の導入に伴う費用と便益
  - 6.4.1　情報処理費用と経済的便益の比較
  - 6.4.2　追加費用の許容水準
- 6.5　実環境における検証への移行可能性
  - 6.5.1　関係主体間の利害関係
  - 6.5.2　実環境における検証条件
  - 6.5.3　計算技術への要求の還元
- 6.6　本研究の限界

追加図表5表2図の配置は [図表配置台帳](figure_table_placement.md)。正式系列との整合が必要な第4・5章と第6章6.1の該当箇所、原因、対応は [監査台帳](final_audit.csv)。
"""


def validation_md(totals):
    return f"""# 最終検証報告書

| 検証項目 | 判定 | 根拠と論文掲載の条件 |
|---|---|---|
| 正式実験系列の統一 | PASS（工程1〜6）、FAIL（現行論文の該当箇所） | 工程1〜6はOR-v1のC_IdualとQ-v7のD_quantum_common_reception_p2_v7。現行稿で旧系列が残る箇所はTH01〜TH04。 |
| 正式採択計画180件との整合性 | PASS | 規模×方式×30。計画と受領書のSHA-256、OR正式結果／Q正式観測との厳密D/Wを確認。 |
| 計算資源の計測境界の整合性 | PASS | 工程の排他CPU和、A+B+U、全4枝の回路・shots、6組の計測前後の物理計画を確認。共有親など対象外を明記。 |
| 各図表の数値及び単位の一致 | PASS | 420,000配送完了行から平均時刻を検証、原精度から21差分、表と図の主要な閾値を確認。 |
| 経済性評価の算出式と前提条件 | PASS | 18条件でNPV等を独立に厳密再計算。NPVゼロ境界、現時点の未取得費と仮定の0円、支払対象時間の定義を確認。 |
| 公開情報の追跡可能性 | CONDITIONAL PASS | 保存台帳と一次資料で採用値を確認。指定の追加調査ファイルは同定できなかったため、提示した代替の一次資料・保存台帳に基づき利用する。 |
| 関係主体への影響の解釈 | PASS | 配送員の実支出・所得・自由時間とモデル指標を分け、受取希望と照合前の後期化を不利益と断定していない。 |
| 形態I・IIIへの要求条件の導出 | PASS | 形態III 7件と形態I 6件、根拠42件を追跡可能。現行論文第3章の分類との一致を確認。 |
| 図表間の重複の解消 | PASS | 6.2以降を5表2図。共通データは原資料を参照し、表4は点の金額、図1は成立領域、表5は検証条件、図2は形態間の関係を示す。 |
| SVGの視認性・表記 | PASS | SVG XMLと座標、白黒の線種・斜線・ラベルを確認。日本語フォントでレンダリングし、本文幅14.6 cmで両図を点検。 |
| 目次と図表配置 | CONDITIONAL PASS | 現行の章構成と分量を確認。組み込み前にTH01〜TH04を反映する。 |
| 再生成可能性 | PASS | 工程1〜5の再生成で順に10、12、32、23、8ファイルが同一。工程6も別ディレクトリへの出力をSHA-256で照合。 |

原記録の単位で照合した量子回路評価回数・shotsは {totals}。詳細な監査と最小限の対応は [監査台帳](final_audit.csv)。未取得データは [未確定事項台帳](unresolved_issues.csv)。

## 照合方法

1. 正式採択計画・受領書ごとにSHA-256を突合し、配送先時刻・活動時間構成・埋め込み比較を確認した。
2. Q-v7の全4枝・3,600局所問題の記録を採択された枝と分離して合計。工程2のCPUナノ秒を排他的工程と試行の総計で閉じた。
3. 休憩を除くモデル拘束時間の差、距離比例電力費、固定追加費、初期追加投資額から有理数で再計算した。境界以外に使う価格・性能の推計は追加していない。
4. 現行論文の章のblob、旧図表用の検証記録、正式の採択計画を照合した。現行稿修正は掲載前の作業として台帳に残す。
5. 工程1〜5を原記録から一時ディレクトリへ再生成して保存済み成果物と比較した。一部の原実行ログと登録ファイルは再生成の入力。再実行したのは分析スクリプトで、工程4に含まれる保存計画の評価は決定的な再評価。
6. 工程6の2図はFirefoxで14.6 cm（約552 CSS px）に描画し、線の方向、ラベル、余白、点と境界を視認した。ドキュメントと図表を別の一時ディレクトリに再生成して全ファイルを比較した。

再生成コマンドは [統合報告書](REPORT.md) に記載。
"""


def report_md(joint, counts, totals):
    return f"""# 工程6　研究成果の最終監査及び論文掲載用図表の統合

工程1〜5の保存済み成果を、正式180計画と予備計測T000の原記録に照合した。第6章6.2以降の追加図表を表5点・図2点に集約した。**現行論文の第4・5章及び第6章6.1には、掲載前に正式なQ-v7へ整合させる必要がある箇所が残る。** [最終監査](final_audit.csv)・[検証報告](validation_report.md)

## 監査結果と研究上の知見

- 正式結果はOR-v1とQ-v7の両方式×3規模×30外側試行。OR-v1の物理計画は規模別に同一。OR-Toolsに対しD/Wともに減ったQAOAの計画はS1・S2・S3でそれぞれ **{joint['S1']['both_reduced']}・{joint['S2']['both_reduced']}・{joint['S3']['both_reduced']}件／30件**。平均総走行距離はS1で0.439 km増加し、S2で0.467 km、S3で0.974 km削減。総荷待ち時間は順に46.123、155.341、219.619分削減した。 [正式系列の品質と業務指標](../{STAGES[3].name}/table05_quality_business_metrics.csv)
- OR-ToolsのCP-SATは規模別のT000総CPUの56.23%、90.41%、98.31%。QAOAの古典計算処理Aは21.066、35.035、89.929 CPU秒。量子回路シミュレーション固有Bは1,662.827、1,522.165、1,516.385 CPU秒。S1〜S3の正式記録では {totals}。回路やshotsは論理回路の観測量。 [表1](table01_resource_quality.csv)・[表2](table02_hybrid_roles.csv)
- S2の総荷待ち時間はOR-Tools 280.450分、固定経路＋古典計算の受付調整125.733分、QAOA 125.109分。受付調整区間の回路評価とshotsの追加は0。補足候補からQAOAへの差0.624分と条件付き便益67.05円／日は、独立した古典のみの方式に対する追加価値を次段階で調べる根拠となる。 [受付調整の出典](../{STAGES[4].name}/classical_reception_reference.csv)
- S2の荷待ち時間と活動時間は減少し、総受付前時間は3.664人時増加。モデル拘束時間は8:00起点で0.995人時増え、第1便受付起点で2.669人時減った。配送完了は平均353.821秒遅く、52.98%の配送先で後期化した。配完率は両方式ともモデル上100%。受取希望と実配完、実際の勤務時間・疲労・自由時間は実環境で確認する。 [表3](table03_delivery_business_impacts.csv)
- S2の開発費はOR-Tools 508.56万円、QAOA 762.84万円。年間保守費の差は19.83万円。時間給全額反映の条件では、8:00固定／受付始業の日次業務便益は−2,281.40円／＋6,131.41円。QPU利用費と追加古典計算費を0円に置くと、増分NPVは−535.06万円／＋301.16万円。受付始業の表示上のQPU料金上限は3,029.83円／試行、許容初期追加投資額は555.44万円。料金を0円に固定した必要労務費削減換算時間は1.350人時／日。所得維持の算入便益は電力費の2.16円／日。時間給を全額反映する受付始業では配送員所得が合計5,053.12円／日減る条件付き試算となる。企業の費用と配送員の所得は別の帰属として扱う。 [表4](table04_cost_benefit.csv)・[図1](figure01_allowable_qpu_cost.svg)
- 形態IIIでは、業務制約と公開締切、実際の勤務・所得、希望時間適合、費用負担と責任分担、改善済み古典方式との同条件比較を検証する。形態Iには、同締切で実行可能な計画を安定生成する品質、費用、計算経路と回路に関する要求を還元する。49論理量子ビット、p=2、論理深さ10,911、約133万shots／外側試行は、現行実装を検証する際の参照水準。物理量子ビット数、実機深さ、必要精度、QPU実行時間は現地・実機の条件から設定する。 [表5](table05_stakeholder_requirements.csv)・[図2](figure02_integrated_research_model.svg)・[技術要求と根拠](../{STAGES[5].name}/requirements_traceability.csv)

## 掲載構成と既存稿の対応

追加図表は、計算資源と品質、計算処理の役割、配送業務、費用と便益、関係主体と検証条件の5表と、許容QPU利用費用・研究形態間の関係の2図。従来の勤務・サービス別表を表3に集約し、経済の詳細条件を第5章・付録に移す。工程1の関係主体モデルと工程5の研究形態モデルは、経済性と人間への便益を個別に評価する一つの図に統合した。原表と根拠資料は台帳で参照できる。 [目次案](proposed_contents.md)・[配置](figure_table_placement.md)・[成果物台帳](artifact_inventory.csv)・[追跡台帳](figure_table_traceability.csv)・[付録候補](appendix_inventory.csv)

既存稿では、S2の総荷待ち時間削減89.491分とS3の両立6/30が旧Q-v1の値。S2を155.341分、S3を22/30へ整合させ、6.1のQの表・分布図・散布図とその考察をまとまった単位で修正する必要がある。第4章の探索・受付手順、第5章のシミュレーション記録件数と並列条件も正式記録に合わせる。現行論文を読取専用で扱い、これらの対応は掲載前タスクとして記録した。 [TH01〜TH04](final_audit.csv)

## 最終判定

| 判定対象 | 判定 | 根拠・残存課題 |
|---|---|---|
| 工程1〜5の分析結果の整合性 | **PASS** | 正式系列、業務指標、追加計測、経済式、要求の導出を照合。公開参照値の適用範囲は出典台帳に記載。 |
| 論文掲載候補の図表の完成度 | **CONDITIONAL PASS** | 表5点・図2点は計算・再生成・本文幅での描画検証済み。既存の第4・5章と6.1の系列整合が組み込みの条件。 |
| 追加分析を終了できるか | **PASS** | 現研究範囲で必要な分析と図表を保存。残る原稿の系列整合は保存記録で対応できる。実環境・実機の未確定量は形態III・Iへ引き渡す。 |

## 保存・再生成

出力は \x60output/iterative_d3/or_v1_q_v7_final_synthesis_20261204/\x60。\x60{counts}\x60件の成果物・実装関連台帳行を保存。保存した図表と報告書を研究リポジトリのルートから別出力に再生成できる。

```sh
python -B scripts/stage6_final_synthesis_20261204/analyze.py --output-dir /tmp/stage6-verify
diff -qr output/iterative_d3/or_v1_q_v7_final_synthesis_20261204 /tmp/stage6-verify
```

\x60--thesis-git\x60 に読取専用Gitミラーを指定すると、参照した固定コミットの章ファイルも検証できる。出典・確定条件・現在の限界は別台帳を参照。 [来歴](analysis_manifest.json)・[前提条件](final_assumptions.csv)・[出典](sources.md)・[残存事項](unresolved_issues.csv)
"""
