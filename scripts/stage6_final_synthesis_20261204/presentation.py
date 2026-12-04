from audit import F, MEASURES, SCALES, STAGES, STUDIES, display, index, mean, read, rel


A1 = "table01_resource_quality.csv"
A2 = "table02_hybrid_roles.csv"
A3 = "table03_delivery_business_impacts.csv"
A4 = "table04_cost_benefit.csv"
A5 = "table05_stakeholder_requirements.csv"
G1 = "figure01_allowable_qpu_cost.svg"
G2 = "figure02_integrated_research_model.svg"
PLACEMENT = (
    ("6.2.1–6.2.2","表1　計算資源の投入量と配送計画品質",A1,"OR-Toolsの処理段階とQAOAの反復区間を示す","共通初期計画からの改善と探索中の量子計算資源の投入"),
    ("6.2.3","表2　古典計算と量子計算の役割分担",A2,"排他的CPU時間の構成と受付調整を対照する","S2の荷待ち時間の改善は受付調整でも大部分が得られた"),
    ("6.3.1–6.3.2","表3　配送員の業務時間・作業負荷及び配送完了時刻",A3,"拠点全体と車両・配送先別の影響を同じ表で示す","荷待ち、拘束、配送完了時刻は異なる方向に変化する"),
    ("6.4.1","表4　OR-Tools及びQAOAの費用と便益",A4,"絶対費用、勤務・給与条件別の増分、条件付き閾値を示す","勤務条件と便益の帰属で投資採算が変わる"),
    ("6.4.2","図1　業務改善量と許容QPU利用費用の関係",G1,"労務費削減換算時間と許容費用の境界を示す","必要な改善量と許容費用は同じ境界上で相互に依存"),
    ("6.5.1–6.5.2","表5　関係主体間の利害関係及び実環境における検証条件",A5,"形態IIの知見を現地の検証項目へ対応付ける","企業、配送員、受取人を個別に評価する必要がある"),
    ("6.5.3","図2　情報処理システムと社会経済システムの関係",G2,"関係主体への影響と研究形態間の知見の還元を一体化","形態IIから形態IIIの検証条件と形態Iの技術的要求を導く"),
)
REQUIREMENTS = (
    ("V01・V02","拠点運用・締切","拠点管理者・配送員・配送事業者・技術提供者",
     "S2のモデル配完率は両方式100%。最大積込待機は5台から3台。計測前後の採択計画は各規模T000で一致。",
     "当日制約を守り、確定計画が締切前に届けば一致。受付枠や通知時刻が現場と合わなければ運用を圧迫。",
     "便・荷量・バース・休憩制約の充足、入力から公開までの締切遵守率、障害時の代替計画。"),
    ("V03","投資採算","配送事業者・技術提供者",
     "S2の日次業務便益は8:00固定で−2,281.40円、受付始業で＋6,131.41円（時間給を全額反映）。",
     "許容費用の範囲に継続提供に必要な料金が収まれば一致。費用負担と便益の帰属がずれると不一致。",
     "勤務実績と支払対象、開発・運用・実機連携の見積りを用いた増分NPVと料金上限。"),
    ("V04","勤務・所得・負荷の配分","配送事業者・拠点管理者・配送員",
     "S2の活動時間は−2.607人時。8:00起点の拘束が延びた共通稼働枠は48%。",
     "始業調整と所得維持を合意できれば時間短縮の便益を配分可能。時間給反映では企業の費用減が配送員の所得減を伴い得る。",
     "点呼・点検・準備を含む始終業、所得、拘束・作業負荷の分布、削減時間の使途。"),
    ("V05","配送サービス","配送事業者・配送員・受取人",
     "S2は配送完了が平均約5分54秒後期化。配送先の52.98%で後期化。",
     "時刻の変化が希望時間に適合すれば効率化と両立。希望外や再配達が一部の受取人に集中すれば不一致。",
     "希望・約束時間帯への適合、実配完、再配達、影響の分布。"),
    ("V06","改善された古典計算との比較","配送事業者・拠点管理者・技術提供者",
     "S2の固定経路受付調整とQAOAの総荷待ち時間は125.733分と125.109分。",
     "受付調整を含む古典方式に対して追加価値が費用を上回る範囲で一致。改善が同程度なら費用の負担を再検討。",
     "独立した古典方式と、同一業務制約・計画締切で品質、業務、費用、計算失敗時の復旧を比較。"),
    ("V07","費用・便益・リスクの分配","配送事業者・拠点管理者・配送員・受取人・技術提供者",
     "所得維持ではS2の算入便益は電力費2.16円／日。企業の採算と配送員の時間への影響は別の評価軸。",
     "負担、便益の使途、障害への責任を合意できれば導入を判断できる。費用や不利益が一主体に集中すると調整が必要。",
     "費用負担者、所得・削減時間の扱い、障害対応責任、現場と利用者の意思決定への参加。"),
)


def table1(classical):
    rows = []
    for s in SCALES:
        r = classical[s,]
        resources = "Routing {}、CP-SAT {} CPU秒".format(*(display(r[f+"_exact"]) for f in ("routing_cpu_s","cp_sat_cpu_s")))
        quality = "{} km、{} 分を削減".format(display(r["D_km_reduced_exact"],4),display(r["W_min_reduced_exact"]))
        rows.append(("OR-Tools（追加計測）",s+"・T000",resources,quality))
    for r in read(3,"table02b_quantum_marginal.csv"):
        shots = display(r["mean_added_shots_all4_exact"],0,grouping=True)
        distance = display(r["mean_distance_reduced_per_branch_km_exact"])
        rows.append(("QAOA（正式実験）",f'{r["scale"]}・反復 {r["interval"]}',f"{shots} shots",f"{distance} kmを削減"))
    return ("方式","規模・評価区間","計算資源の投入量","配送計画品質の改善量"), rows


def table2(classical, hybrid, reference):
    rows = []
    for s in SCALES:
        c,q = classical[s,],hybrid[s,]
        rows.append((s,"OR-Tools（追加計測）","CP-SAT／総CPU時間",
                     f'{display(c["cp_sat_cpu_s_exact"],3)}／{display(c["outer_cpu_s_exact"],3)} CPU秒（{display(c["cp_share_pct_exact"],2)}%）'))
        cpu = "／".join(display(q[f+"_exact"],3,grouping=True) for f in ("A_classical_cpu_s","B_simulator_cpu_s","U_unclassified_cpu_s"))
        rows.append((s,"QAOA（追加計測）","古典計算処理A／量子回路シミュレーションB／未分類",cpu+" CPU秒"))
    r = reference["S2",]
    waiting = "／".join(display(r[f+"_exact"]) for f in ("OR_W_min","reception_W_min","Q_W_min"))
    rows.append(("S2","正式・補足比較","OR-Tools／固定経路と受付調整／QAOAの総荷待ち時間",waiting+" 分"))
    rows.append(("S2","QAOA（過程内）","固定経路の受付調整の追加資源","0回・0 shots。独立実行のCPU資源は未取得"))
    return ("規模","系列","処理・比較","観測値"),rows


def table3(by_group,business,shares):
    rows = []
    for col, label, digits in (("configured_vehicle_count","配置車両数",0),("active_vehicle_count","平均稼働車両数",2)):
        values = [ " → ".join(display(mean(int(r[col]) for r in by_group[m,s]),digits) for m in STUDIES) for s in SCALES ]
        rows.append((label,"台",*values))
    for metric in ("W_min","activity_h","pre_h","confinement_0800_h","confinement_first_h","completion_mean_s"):
        _,_,label,unit = MEASURES[metric]
        rows.append((label+"の差",unit,*(display(business[s,metric]["Q_minus_OR_exact"], signed=True) for s in SCALES)))
    slot_rows = index((r for r in read(1,"analysis_metrics.csv") if r["category"]=="vehicle_slots" and r["statistic"]=="trial"),"scale","trial_id","metric_id")
    ratios = {}
    for s in SCALES:
        ids = [r["trial_id"] for r in by_group["Q-v7",s]]
        ratios[s] = mean(F(slot_rows[s,t,"slots_fixed_confinement_higher"]["value_exact_or_40digit_sd"])*100/F(slot_rows[s,t,"slots_comparable"]["value_exact_or_40digit_sd"]) for t in ids)
    rows.append(("8:00起点で拘束が延びた共通稼働車両","%",*(display(ratios[s],2) for s in SCALES)))
    rows.append(("活動時間の車両間標本SDの外側試行平均","分／台",*(" → ".join(display(shares["driver",s,m,"activity_sd"]["value_exact_or_40digit_sd"],2) for m in STUDIES) for s in SCALES)))
    rows.append(("モデル上の配送完了率","%",*(" → ".join(display(shares["service",s,m,"completion_rate"]["value_exact_or_40digit_sd"],0) for m in STUDIES) for s in SCALES)))
    for code, word in (("early","早期化"),("late","後期化"),("equal","変化なし")):
        rows.append((f"配送完了時刻の{word}","%",*(display(shares["service",s,"Q-v7",code]["value_exact_or_40digit_sd"],2) for s in SCALES)))
    return ("指標","単位",*SCALES),rows


def table4(thresholds):
    costs = index(read(4,"table02_system_costs.csv"),"scale","scope","cost_or_metric")
    comparison = index(read(4,"table04_cost_benefit_comparison.csv"),"scale","start_condition","salary_scenario","item")
    rows = []
    for item,label,unit in (("初期開発","初期開発費","万円"),("年間保守","年間保守費","万円／年"),("年間情報処理費 q=0・Δc=0","年間情報処理費（算入費用）","万円／年")):
        r = costs["S2","base_partial",item]
        o,q = (F(r[f+"_exact"] or r[f])/10000 for f in ("OR_Tools","QAOA"))
        v = (display(o,2),display(q,2),display(q-o,2,signed=True))
        rows.append(("システム費用", label, unit, *v))
    rows.append(("システム費用","実課金（CPU・メモリ、QPU、実機連携）","―","未取得（QPUは適用外）","未取得","未確定"))
    for item,label in (("年間労働費","年間労働費（受付始業・時間給）"),("年間車両走行電力費","年間車両走行電力費")):
        r = comparison["S2","B","1",item]
        v = [display(F(r[f+"_exact"])/10000,2,signed=(f=="Q_minus_OR")) for f in ("OR_Tools","QAOA","Q_minus_OR")]
        rows.append(("業務費用",label,"万円／年",*v))
    rows.append(("勤務・給与条件","評価指標","単位","8:00固定・時間給","受付始業・時間給","受付始業・所得維持"))
    rates = [thresholds["S2",s,p] for s,p in (("A","1"),("B","1"),("B","2"))]
    for field,label,unit,div,digits in (
        ("B_jpy_day","日次業務便益","円／日",1,2),
        ("driver_income_Q_minus_OR_jpy_day","配送員全体の所得変化","円／日",1,2),
        ("npv_jpy","増分NPV（q＝Δc＝0）","万円",10000,2),
        ("q_max_jpy_per_trial","許容QPU利用費用の計算値（Δc＝0）","円／試行",1,2),
        ("initial_max_jpy","許容初期追加投資額の計算値（q＝Δc＝0）","万円",10000,2),
        ("minimum_labor_equivalent_hours","必要純労務費削減換算時間（q＝Δc＝0）","人時／日",1,3),
    ):
        values = [display(F(r[field+"_exact"])/div,digits,signed=field in ("B_jpy_day","driver_income_Q_minus_OR_jpy_day","npv_jpy"),grouping=True) for r in rates]
        rows.append(("条件付き評価",label,unit,*values))
    return ("区分","評価項目","単位","OR-Tools","QAOA","増減（QAOA−OR-Tools）"),rows


def table5():
    return ("評価対象・争点","関係主体","形態IIで得られた知見","利害が一致・不一致となる条件","形態IIIにおける検証条件"),[r[1:] for r in REQUIREMENTS]


def placement_text():
    rows = [
        ("5.4.1–5.4.3","追加分析の前提・算出方法","final_assumptions.csv、工程2の計測仕様、工程4の経済モデル","本文は要点・詳細は付録","結果を読むための境界・比較条件・式","正式実験とT000、実際の給与とシナリオの違い"),
        ("6.1","既存の主要結果の表3点・図2組","正式観測から再整合。差分は final_audit.csv の TH01–TH04","既存本文枠","総走行距離と総荷待ち時間・削減率・両立","S1／S2／S3で両立1／30／22件。掲載候補7点の枠外"),
    ]
    rows += [(section,title,f"[{file}]({file})","本文",role,result) for section,title,file,role,result in PLACEMENT]
    rows += [("付録","工程1〜5の補足","[付録台帳](appendix_inventory.csv)","付録・検証用","分布・計測境界・原記録・技術要求","実験系列と条件ごとの検証が可能")]
    lines = ["# 図表の掲載構成","", "| 配置候補 | 図表名 | ファイル | 区分 | 図表の役割 | 対応する知見 |","|---|---|---|---|---|---|"]
    lines.extend("| "+" | ".join(r)+" |" for r in rows)
    lines += ["","## 掲載時の注記","",
        "- 表1のOR-Toolsは規模別T000で、共通の固定初期計画（Clarke–Wright法）から正式仕様の採択までの削減量を示す。QAOAは各規模30外側試行。shotsは全4枝の合計の試行平均、距離削減量は枝平均をさらに試行平均した値。受付未確定段階の総荷待ち時間は未定義。両方式の投入資源は単位ごとに読む。",
        "- 表2のCPU時間はプロセスCPUの積算。CP-SAT構成比の分母はOR-Toolsの外側試行の総CPU時間。QAOAのA・B・未分類は専属採択親と探索ワーカーの同じ境界で、共有親、実機依存処理は集計外。固定経路の受付調整は正式QAOA内の補足候補で、表の0は受付調整区間に限る。",
        "- 表3の符号付き差はQAOA−OR-Tools。矢印はOR-Tools→QAOA。稼働車両のSDは試行内の標本SDを外側試行で平均。共通稼働車両の割合は各試行で共通稼働枠を分母として平均。配送先割合は各規模のOR-Tools共通計画と配送先IDで照合し、整数秒で判定した。時刻差は正が後期化。",
        "- 表4の上段は費用の絶対額、下段はOR-Toolsからの増分評価。日次業務便益の正は削減・所得変化の正は増加。年間365日、1日1試行、評価3年、実質5%。労働費は休憩を除くモデル拘束時間の差を使用。給与を維持して余裕・追加業務に充てる場合も、労務費削減や追加売上の計上はない。",
        "- 図1はS2、時間給全額反映、追加古典計算費0円。3,029.83円は第1便受付始業の業務改善量を固定して求めたQPU料金上限。1.350人時はQPU利用費を0円に固定して求めた業務改善量の下限。黒丸・白丸の始業条件の点は横軸上の評価点。",
        "- 図2の実線は適用・評価・要求導出、破線は将来の実環境検証に基づく要求更新。表5と形態I・IIIの根拠は要件ID別の追跡台帳に残す。",
        "- 表中の差と比率は丸め前の値から算出し、追加図表は最終表示で四捨五入。既存6.1節には距離0.1 km単位切上げの注記があるため、将来の反映時に各表の表示規則を明示する。",
        "",
    ]
    return "\n".join(lines)


def requirements_links():
    p = STAGES[5]
    return [(A5, row[1], rel(p/"table01_type3_requirements.csv"), row[0], "争点を6行へ統合。V01・V02は一行に集約。") for row in REQUIREMENTS]
