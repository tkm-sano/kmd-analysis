"""Write reports from the same rows exported to CSV."""
def number(value, places=3, signed=False):
    if value is None:
        return "—"
    flag = "+" if signed else ""
    return f"{float(value):{flag},.{places}f}"


def clock(seconds):
    total=round(seconds)
    hours,remaining=divmod(total,3600)
    minutes,s=divmod(remaining,60)
    return f"{hours:02}:{minutes:02}:{s:02}"


def record(rows, **fields):
    [row]=[r for r in rows if all(r[k]==v for k,v in fields.items())]
    return row


def write_documentation(out, tables, checks):
    publish_report(out,tables)
    (out/"data_dictionary.md").write_text(DICTIONARY,encoding="utf-8")
    counts="\n".join(f"| {label} | {checks[key]:,} |" for key,label in [
        ("formal_adopted_plans","正式計画・公開情報・計画ハッシュ照合"),
        ("formal_archive_resource_records","計測境界付きの正式実験資源記録"),
        ("driver_metrics","車両別集計照合"),("trip_metrics","便別集計照合"),("delivery_metrics","配送先ID・完了時刻照合"),
        ("berth_metrics","バース集計照合"),("activity_events","イベント時間・同時待機照合"),
        ("pilot_trials","対照・計測T000照合"),("pilot_regression_pairs","回帰検証PASS組数"),
        ("pilot_stage_spans","排他CPUと合計の照合"),("pilot_rss_rows","RSSサンプル原表"),
        ("pilot_trace_rows","工程2の探索時点の記録"),("pilot_reception_candidates","正式候補列と計測候補の照合"),
        ("quantum_branches","正式Qの探索枝"),("quantum_local_calls","正式Qの局所原記録照合"),
        ("quantum_circuits","正式Qの全枝回路評価"),
        ("quantum_shots","正式Qの全枝shots"),("quantum_distance_points","各枝0〜10反復の経路観測点"),
        ("formal_fixed_route_pairs","正式Qの同一経路の比較可能な受付候補組"),
        ("stakeholder_exact_aggregate_matches","関係主体分析との厳密集計照合"),
        ("supplement_S2_checkpoint10_matches","既存S2補足・第10反復事後完成との物理照合"),
    ])
    (out/"validation_report.md").write_text(f"""# 工程3　検証結果

**PASS**。新しい最適化又は候補の再評価を呼び出さず、既存の正式記録と工程2の記録を読み取った。

| 照合項目 | 件数 |
|---|---:|
{counts}

- 正式計画の公開情報、入力指紋、Bと採択計画SHA-256を台帳と照合。ORの規模内物理ハッシュは各1種類。方式間の試行番号対応を使用していない。
- Qの全4枝の回路とshotsを、局所ソルバー原記録、探索履歴の選択インデックス、枝・外側台帳で突合。正式OBSERVATIONSのB基準両立改善率を厳密数で照合。
- T000の最終品質、工程2の排他CPU、親・子のCPU合計、RSSピーク、受付候補順と追加shotsが0の区間を照合。Qのハッシュ付き回帰結果は全規模PASS。
- 業務時間はイベント・車両・便と試行の集計を照合し、配送先は各試行の需要ID被覆、完了と作業終了の一致、既存関係主体分析の平均差を確認。
- 探索中の経路だけの点、CP-SAT内部目標、物理評価済みの計画を独立の列で保持。追加資源0を明示できる受付区間以外では、欠測を0へ置き換えていない。

## 再生成

リポジトリルートで実行する。

```sh
python -B scripts/stage3_resource_quality_20261204/analyze.py --output-dir /tmp/stage3-verification
```

[分析マニフェスト](analysis_manifest.json) にソース・実装・出力のSHA-256を保存した。
""",encoding="utf-8")


DICTIONARY=r"""# 工程3　データ辞書

外側試行が記述統計の標本単位。OR-v1・Q-v7の正式系列は規模別・方式別30件。OR-v1.5・QAOA-v7.5とその対照は規模別・方式別T000各1件。旧方式は集計に含めない。秒・分・人時・kmは原記録から変換する。CSVの有理数列は40桁精度の十進列と有理数の \*_exact 列を併記し、標本SDは標本分散（有理数）の平方根を保存する。空欄は未取得、未定義又は適用外。

| 指標 | 定義、単位、範囲 | 取得元 |
|---|---|---|
| 外側実経過、最適化実経過 | 秒。受付〜公開、探索開始〜採択。単調時計。並列の壁時間を加算しない | 工程2 trial_resources |
| 累積CPU時間、工程別CPU時間 | CPU秒。ORの外側は専用親＋reap済みguard・子、Qは4枝＋専用親。入れ子の直下計測を差し引いた排他CPUを工程で合算。候補時点では枝内の開始からのCPU | 工程2 trial / process / stage / search trace |
| 割当、RSS | 物理コアに対応した論理CPU IDで枝を固定。親コアは別。同時観測RSS和の最大［MiB］。OR監督木、Q試行は活動ワーカーのみ | 工程2計測仕様、trial / memory |
| 探索計数 | ORのRouting停止判定、CP目的段階の通知、Qの反復／物理評価。各方式固有の単位 | 探索履歴、正式台帳 |
| 論理回路、shots | 各局所は12地点、49論理量子ビット、p=2。最適化の各回1,000 shots、最終抽出1回10,000 shots。SDKの測定前論理深さ。外側資源は非採択を含む全4枝 | 工程1詳細 computational_resources・正式各局所RESULT・工程2量子台帳 |
| DとW | 総走行距離［km］、全便の総積込荷待ち［分］。経路のみの距離は整数OD（0.1 m）をkmへ換算。CP内部D/Wとは別に物理D/Wを保持 | 採択計画、候補記録、工程2 search_trace |
| B基準、OR基準と両立改善率 | 基準−計画、割合は基準で除して100倍。両立改善率は二つの低い方。正式比較の両立改善率はB基準。OR基準の値も別フィールド。OR基準の物理計画は規模内共通 | 固定B、正式180計画、正式記述統計Freeze |
| 活動、受付前、モデル拘束 | 人時。活動は運転・積込・配送先作業・荷待ち。モデル拘束の終了は帰着と休憩終了の遅い方、起点は8:00又は第1便受付。未稼働は稼働時間合計に加えない | 工程1詳細、固定B・キャンディデート時系列 |
| 配送完了時刻 | 作業終了、00:00からの整数秒。完了配送先で試行内平均し、30外側試行を等重みで集計 | 詳細 delivery_metrics |
| 実行可能性 | 完成・共通評価済み計画の可否。CP単体の可否は別。配車や受付を持たない経路のみの点は空欄 | 正式計画・工程2探索履歴 |

## 表と算出

- 表1-A（table01本表）のCPU起点はORワーカー計測区間の開始。wallの外側起点は受付。1-Bの区間差には同じワーカーの時計だけを使う。隣接点の物理量が揃わない場合は、Bと共通評価・採択を直接結んだ区間を別行にする。1-CのRoutingは native、その他、経路プールの排他CPU。CP-SATは native、コールバックの観測、目的段階終了、その他の排他CPU。T000各1件。
- 表2-A（table02本表）は正式各枝の0・1・5・10反復の選択経路。T000の時計は一致した反復・候補を照合した補助列。反復0は固定入力で回路投入0。表2-Bで、同じ外側の4枝の削減量と資源を一旦集約する。比の合計方式（全枝距離削減の合計÷資源の合計）、枝ごとの比の平均、外側ごとの合計方式の平均を別々に保持する。主表の平均距離削減は4枝平均とし、分子が4枝合計の列を別記する。正式の標本SDは外側試行に対して算出する。表2-Cは正式Qの全枝資源と採択計画、n=30。全局所の回路指標は quantum_local_resources。
- 表3-Aは計測T000の枝別。距離探索の古典CPU欄は区間内に完全に収まるA分類済みの排他イベントの和。以降の古典CPUは候補評価境界間の枝CPUで、介在処理を含む。外側採択には選択そのものの専用親排他CPUと、選択までに観測した親＋全枝CPUを分けて記載する。表3-Bの同一経路組は同一枝の完全一致route_hashで照合し、各受付段階で荷待ちが最小の実行可能候補を選ぶ。前候補を保持可能な削減量はmax(0, 前W−後W)。原採択規則の暫定計画比較も別行で保持する。候補間CPUは他候補の評価を含み、個別候補の純費用へ換算しない。3-Cの正式90件の補足は同じ手順を保存D/Wへ適用し、同一試行内で枝を等重み集計してから外側統計を出す。正式探索履歴には活動時間と候補時点CPUを付与しない。
- 表4-A/B/Cの分母はT000のCPU秒。OR分類済みCPUは全体から工程内未分類と工程外の差を引いた値。OR全CPUは古典計算である。Q分類A/BとUの和が観測CPUに等しい。Cは未取得。A÷ORの比と、A+Uを用いた参考比を別記。Q共有親・起動終了の残差は未配賦。
- 表5の増減はQ−OR。配完の遅化割合は規模内のOR共通計画と配送先IDで比較。5-Bは各Q試行の指標が同時にどう変わったかをOR共通参照に対して計数し、方式間の試行番号を対応させない。
- 表6の負荷量はT000と正式平均を出典欄で追跡できる。業務削減の2方式欄はB基準、追加のOR_minus_Q列は方式間の削減量。CPU・wallを課金秒に換算するルールや量子実機の費用は未取得。
- formal_resource_boundaries のORは正式採択を含む監督区間、Qは4枝のCPU和と最長枝の壁時間。Qの最長枝wallには共通の公開境界を含まない。正式の各方式内の補助統計は、工程2の比較用時計と別系列。
- resource_quality_trace は正式Qの全反復経路、正式180件の採択点、工程2の既存イベント群。同じT000の正式列と計測列を識別する。最終参照の物理ハッシュを伴わない途中経路はroute_hashで識別する。
- descriptive_statistics の標本SDは正式系列の観測分布。T000にSDや区間推定を設けない。同一物理計画の観測SDが0でも将来の決定性を意味しない。
"""


def publish_report(out, t):
    classical=t["table01c_classical_stage_cpu"]
    margins=t["table02b_quantum_marginal"]
    q_summary=t["table02c_quantum_formal_outcomes"]
    hybrid=t["table03c_formal_hybrid_statistics"]
    cpu=t["table04b_q_cpu_composition"]
    ratios=t["table04c_cpu_ratios"]
    business=t["table05_quality_business_metrics"]
    s2={r["metric"]:r["Q_minus_OR"] for r in business if r["scale"]=="S2"}
    s2_share=record(cpu,scale="S2")
    s2_extra=record(hybrid,scale="S2",phase="additional_reception",metric="W_min_reduced_keep_incumbent")
    s2_initial=record(hybrid,scale="S2",phase="initial_reception",metric="W_min_reduced")
    lines=[
        "# 工程3　計算資源の投入量と配送計画品質",
        "",
        f"S2の正式30試行では、Q-v7の総荷待ち時間はOR-v1より **{number(-s2['W_min'])}分／計画少なく**、"
        f"総活動時間も **{number(-s2['activity_h'])}人時少なかった**。8:00起点のモデル拘束は "
        f"**{number(s2['confinement_0800_h'])}人時長く**、平均配送完了は **{number(s2['completion_mean_s'])}秒遅かった**。"
        "計画品質の変化と、勤務開始条件や配完時刻への影響は指標ごとに評価する。",
        "",
        "正式系列はS1・S2・S3の各方式30外側試行、計180件。配置は順に1,000／2,000／4,000配送先、10／20／40台、2／4／8バース。"
        "工程2のCPU・wall・RSSは各規模・計測方式T000の観測。正式品質との直接対応には同じ試行又は同じ評価点のみを使用した。"
        "OR-v1の正式物理計画は各規模で1種類。共通初期計画BはClarke–Wrightから作った凍結計画。",
        "",
        "方式間の試行番号はペアにせず、各方式の平均及び規模内OR共通参照との差を集計。量子計算の資源と品質の関係は、"
        "固定探索予算内における反復履歴の記述である。以下の表で削減は基準−比較後、表5の増減はQ−OR。",
        "",
        "## 表1　OR-Toolsの資源投入と配送計画品質",
        "",
        "[表1-A 観測点](table01_classical_resource_quality.csv) · [表1-B 区間別](table01b_classical_intervals.csv) · [工程CPU](table01c_classical_stage_cpu.csv)",
        "",
        "Routing、CP-SATは対象工程の排他CPUの和。D/W/活動の削減はT000で固定Bから採択計画までの物理評価点の差。",
        "",
        "| 規模 | Routing［CPU秒］ | CP-SAT［CPU秒］ | 外側合計［CPU秒］ | CP-SAT比率 | 距離削減［km］ | 荷待ち削減［分］ | 活動削減［人時］ |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in classical:
        lines.append(f"| {r['scale']} | {number(r['routing_cpu_s'])} | {number(r['cp_sat_cpu_s'])} | "
                     f"{number(r['outer_cpu_s'])} | {number(r['cp_share_pct'],2)}% | {number(r['D_km_reduced'])} | "
                     f"{number(r['W_min_reduced'])} | {number(r['activity_h_reduced'])} |")
    no_gain=[r["scale"] for r in classical if all(r[k]==0 for k in ("D_km_reduced","W_min_reduced","activity_h_reduced"))]
    lines += ["", f"OR-ToolsのCPUは全規模でCP-SATに最も多く投入された。S1からS3にかけてT000のCP-SATは "
              f"{number(classical[0]['cp_sat_cpu_s'])}から{number(classical[-1]['cp_sat_cpu_s'])} CPU秒に増えた。"
              f"{'・'.join(no_gain)}ではBからのD・W・活動の改善はいずれも0。"
              "Routingの途中受理解の列は保存されていない。終端の経路距離とCP-SAT内部の目的値は、共通評価で物理的に実行可能になった計画のD/Wと区別した。",
              "", "## 表2　量子資源の投入と経路品質", "",
              "[表2-A 枝別観測点](table02_quantum_resource_quality.csv) · [表2-B 反復区間](table02b_quantum_marginal.csv) · "
              "[表2-C 正式外側](table02c_quantum_formal_outcomes.csv) · [記述統計](descriptive_statistics.csv)",
              "", "表2-Bのshotsは4枝合計の試行平均。距離は1外側試行で4枝を等重みにした平均。"
              "効率の分子は対応する4枝の削減量の和で、全試行のその合計を全試行・全枝の追加shotsで割った。"
              "枝ごとの効率の平均、外側ごとの比の平均、回路評価1回当たりの改善量はCSVに収録した。",
              "", "| 規模 | 反復区間 | 追加回路／外側 | 追加shots／外側 | 距離削減［km／枝］ | km／百万shots | 改善0の枝区間 |",
              "|---|---|---:|---:|---:|---:|---:|"]
    for r in margins:
        lines.append(f"| {r['scale']} | {r['interval']} | {number(r['mean_added_circuits_all4'],2)} | "
                     f"{number(r['mean_added_shots_all4'],1)} | {number(r['mean_distance_reduced_per_branch_km'],4)} | "
                     f"{number(r['ratio_pooled_km_per_million'],4)} | {r['no_gain_branches']}/120 |")
    lines.append("")
    for r in q_summary:
        sub=[v for v in margins if v["scale"]==r["scale"]]
        trends=" → ".join(number(v["ratio_pooled_km_per_million"],4) for v in sub)
        lines += [f"- {r['scale']}の改善効率の推移は {trends} km／百万shots。"]
    lines += ["", "各区間の経路採用には古典計算による局所問題選択・再割当・候補選択を含む。"
              "別々のshots予算を比較する設計ではなく、反復とともに変わる解や候補集合の履歴を示す。",
              "", "| 規模 | 外側n | 回路評価 平均 | 総shots 平均 | D 平均［km］ | W 平均［分］ | B基準両立改善率 平均 |",
              "|---|---:|---:|---:|---:|---:|---:|"]
    for r in q_summary:
        lines.append(f"| {r['scale']} | {r['n_outer']} | {number(r['circuits_mean'],2)} | {number(r['shots_mean'],1)} | "
                     f"{number(r['D_km_mean'])} | {number(r['W_min_mean'])} | {number(r['dual_B_pct_mean'],4)}% |")
    lines += ["", "各尺度の全4枝を集計した。両立改善率は試行ごとにB基準D削減率とW削減率の小さい方を取ってから平均した。"
              "OR-v1基準の削減量・削減率は正式計画表の別列。正式30試行の平均とT000のCPUを同じ標本の平均として組み合わせていない。",
              "", "## 表3　ハイブリッド探索の段階別の役割", "",
              "[表3-A T000工程と品質](table03_hybrid_stage_quality.csv) · [表3-B 追加shotsなしの区間](table03b_hybrid_intervals.csv) · "
              "[正式の工程別補足](table03c_formal_hybrid_statistics.csv) · [同一経路の候補組](table03c_formal_same_route_pairs.csv)",
              "", "距離探索の後に、固定初期経路の受付調整、経路候補に元の受付を適用する評価、経路に応じた受付評価、追加受付調整を順に行った。"
              "各枝の受付調整を通じた追加回路と追加shotsは0。",
              "",
              "| 規模 | 固定B経路の初期受付で減ったW［分］ | 同じ候補経路を使う追加受付の改善組／比較組 | 改善した組のW削減範囲［分］ |",
              "|---|---:|---:|---:|"]
    for r in q_summary:
        scale=r["scale"]
        a=record(hybrid,scale=scale,phase="initial_reception",metric="W_min_reduced")
        b=record(hybrid,scale=scale,phase="additional_reception",metric="W_min_reduced_keep_incumbent")
        limits=f"{number(b['positive_pair_min'])}〜{number(b['positive_pair_max'])}" if b["improved_pairs"] else "該当なし"
        lines.append(f"| {scale} | {number(a['mean'])} | {b['improved_pairs']}/{b['route_pairs']} | {limits} |")
    lines += ["", f"S2では、経路を固定した最初の受付調整だけで **{number(s2_initial['mean'])}分**の荷待ちを削減した。"
              f"その後の追加受付の同一経路比較で改善した組は {s2_extra['improved_pairs']} 件。"
              "組数は枝・経路に属する観測回数で、外側試行数とは異なる。"
              "受付調整の候補を評価するCPUは枝の観測点間の資源で、他候補の処理も含む。",
              "", "| 規模 | T000採択枝 | 距離探索終端のD［km］ | 初期受付後のW［分］ | 最終枝W［分］ | 終端後〜枝終了のCPU秒 |",
              "|---|---:|---:|---:|---:|---:|"]
    for r in q_summary:
        stage=[x for x in t["table03_hybrid_stage_quality"] if x["scale"]==r["scale"] and x.get("final_selected_branch")]
        selected={x["stage"]:x for x in stage}
        distance=selected["distance_phase_end"]
        tail=sum(v["classical_cpu_s"] for k,v in selected.items() if k not in ("common_initial_plan","distance_phase_end"))
        lines.append(f"| {r['scale']} | {distance['branch']} | {number(distance['routing_D_km'],4)} | "
                     f"{number(selected['initial_reception']['W_min'])} | {number(selected['branch_end']['W_min'])} | {number(tail)} |")
    lines += ["", "採択枝は説明用に最終結果から特定した。距離探索終端のWと活動は未定義なので、終端から完成計画へのWや活動の差は算出対象外。"
              "既存S2補足の事後完成は30件の第10反復だけ正式採択と照合し、区間別の事後完成をオンラインの観測と混在させていない。 "
              "[既存補足との照合表](supplement_s2_checkpoint_reference.csv)",
              "", "## 表4　量子実機を用いた計算へ移行する際のCPU処理", "",
              "[表4-A 方式比較](table04_cpu_partition.csv) · [表4-B CPU構成](table04b_q_cpu_composition.csv) · [表4-C CPU比](table04c_cpu_ratios.csv)",
              "", "| 規模 | OR全体［CPU秒］ | Q A［CPU秒］ | Q B［CPU秒］ | Q C | Q U［CPU秒］ | A比 | B比 | A÷OR |",
              "|---|---:|---:|---:|---|---:|---:|---:|---:|"]
    for r,s in zip(cpu,ratios):
        lines.append(f"| {r['scale']} | {number(s['or_outer_cpu_s'])} | {number(r['A_classical_cpu_s'])} | "
                     f"{number(r['B_simulator_cpu_s'])} | 未取得 | {number(r['U_unclassified_cpu_s'])} | "
                     f"{number(r['A_pct'],2)}% | {number(r['B_pct'],2)}% | {number(s['ratio_A_to_OR_pct'],2)}% |")
    lines += ["", f"S2のAは全観測CPUに対して {number(s2_share['A_pct'],2)}%、Bは {number(s2_share['B_pct'],2)}%。"
              f"S1からS3にかけてAは {number(cpu[0]['A_classical_cpu_s'])}から{number(cpu[-1]['A_classical_cpu_s'])} CPU秒へ増え、"
              f"構成比は {number(cpu[0]['A_pct'],2)}%から{number(cpu[-1]['A_pct'],2)}%へ上がった。"
              "局所問題の大きさ、各枝の反復数、回路評価予算が規模間で共通なため、正式試行の平均shotsの規模差は小さい。"
              "Aは現在の古典計算処理の分類済み観測値。Qは共有親とプールの起動・終了残差を試行へ配賦していない。"
              "Cの実機向け回路変換、精度確認、実機処理・通信・同期・キューは現行実装では観測していない。"
              "将来の壁時間とQPUの許容実行時間を求めるには、処理の依存順、並列度、サービスの待機時間、計画の締切を確定する必要がある。",
              "", "## 表5　配送計画品質と配送業務", "",
              "[表5 全規模](table05_quality_business_metrics.csv) · [同時に起きた変化の件数](table05b_quality_business_joint.csv) · "
              "[正式180計画の算出根拠](formal_plan_quality.csv)",
              "", "| 規模 | D差［km］ | W差［分］ | 運転差［人時］ | 活動差［人時］ | 受付前差［人時］ | 8:00拘束差［人時］ | 受付起点拘束差［人時］ | 平均配完差［秒］ |",
              "|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for scale in [r["scale"] for r in q_summary]:
        values=[record(business,scale=scale,metric=k)["Q_minus_OR"] for k in ("D_km","W_min","driving_h","activity_h",
                                                                                    "pre_h","confinement_0800_h","confinement_first_h","completion_mean_s")]
        lines.append("| "+scale+" | "+" | ".join(number(v,3,True) for v in values)+" |")
    mean=record(business,scale="S2",metric="completion_mean_s")
    both=record(t["table05b_quality_business_joint"],scale="S2",quality_condition="D_and_W_reduced",metric="completion_mean_s")
    lines += ["", f"S2の平均配完は {clock(mean['OR_v1'])} から {clock(mean['Q_v7'])} に後期化し、"
              f"配送先単位では外側平均 {number(s2['late_pct'],2)}% がOR共通計画より後期化した。"
              f"DとWの両方が減ったQ計画は{both['n_condition']}/30件で、そのうち{both['higher_or_later']}件は平均配完が後期化した。"
              "希望時間帯、実際の受取や給与支払額は本モデルで観測していない。",
              "", "## 表6　後続評価に渡す入力", "",
              "[表6 経済性の入力変数](table06_economic_inputs.csv) · [取得上の制約](data_gaps.csv)",
              "", "費用分析には、方式ごとのT000資源と、正式30試行の全枝回路／shots・業務削減の観測を出典付きで渡す。"
              "正式CPU補助記録の境界は方式間で異なる。T000の壁時間差に加え、請求対象となる割当コア・予約枠・利用可能時間を確定する。"
              "給与・勤務の条件と既存費用条件は関係主体分析の資料を引き継いだ。金額への換算及び採算の最終判定は本工程の範囲外。 "
              "[正式補助資源の境界](formal_resource_boundaries.csv) · "
              "[関係主体分析と経済条件](../or_v1_q_v7_stakeholder_analysis_20261203/REPORT.md)",
              "", "## 最終判定", "",
              "| 評価対象 | 判定 | 得られた知見 | 残存課題 |", "|---|---|---|---|",
              "| 古典計算資源と配送計画品質の関係 | CONDITIONAL PASS | ORのT000でRouting・CP-SAT・完成の時計と品質を対応 | Routing内部列の全観測、資源の分布 |",
              "| 量子計算資源と配送計画品質の関係 | PASS | 90外側×4枝で回路・shotsと反復内の距離変化を記述 | 独立予算下での因果効果と実機性能 |",
              "| 古典計算と量子計算の役割分担 | CONDITIONAL PASS | 距離探索と追加shotsゼロの受付を識別 | 量子計算単独の寄与、実機移行処理 |",
              "| 配送規模と計算資源の関係 | CONDITIONAL PASS | 3規模のT000工程CPU、正式量子投入の分布 | 独立シードでのCPU・wall分布及び負荷の統一 |",
              "| 配送計画品質と配送業務の関係 | PASS | 正式180計画のモデル時間・拘束・配完を照合 | 現場の労務・実配送・受取の観測 |",
              "| 経済性評価への利用可能性 | CONDITIONAL PASS | CPU・量子論理資源・業務量を入力台帳に収録 | 実機と実請求、親配賦及び実環境の便益 |",
              "| 形態Iへの技術的要求の導出可能性 | CONDITIONAL PASS | 論理資源、締切までの完成品質、CPU容量の観測水準 | QPU実装・運用の閾値、同等品質及び失敗率 |",
              "", "S2から経済性評価用の追加計測が必要な場合は、OR・Qとも親込みの単独外側試行を同一ホスト・同一課金境界で観測し、"
              "共有初期化、実経過、累積CPU、RSSと可行性を同じ試行に結び付ける。"
              "最小の境界確認はS2の各方式1外側。分布を得る必要がある場合は、各方式の独立シード5〜10件を初期候補とし、必要精度と計画期限を事前に登録する。"
              "外側平均の分布が必要な場合は標本SD、MCSE及び欠測・失敗を確認して試行数を確定する。"
              "尺度の一般化が必要な場合はS1・S3に拡張する。実機側は別工程で対象機と回路変換、実際の計時・請求、同等品質を検証する。",
              "", "[分析マニフェスト](analysis_manifest.json) · [データ辞書](data_dictionary.md) · [検証報告](validation_report.md)",
              ""]
    (out/"REPORT.md").write_text("\n".join(lines),encoding="utf-8")
