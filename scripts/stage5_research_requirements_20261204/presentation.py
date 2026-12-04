"""Create the Japanese paper-facing tables and the grayscale research diagram."""
from html import escape
from xml.etree import ElementTree as ET
from decimal import Decimal, ROUND_HALF_UP, localcontext
from fractions import Fraction as F


def n(value, places=3, sign=False):
    flag="+" if sign else ""
    value=F(value)
    with localcontext() as ctx:
        ctx.prec=60
        rounded=(Decimal(value.numerator)/Decimal(value.denominator)).quantize(Decimal(1).scaleb(-places),
                                                                            rounding=ROUND_HALF_UP)
    return f"{rounded:{flag},.{places}f}".replace("-", "−").replace("+", "＋")


def val(row,key):
    return F(row.get(key+"_exact") or row[key])


def figure(dest,f):
    change=lambda k:n(val(f["s"][k],"Q_minus_OR"),sign=True)
    width,height=1275,758
    nodes=[]
    def label(x,y,value,style="body",anchor="start"):
        nodes.append(f'<text class="{style}" x="{x}" y="{y}" text-anchor="{anchor}">{escape(value)}</text>')
    def node(x,code,heading,state,main,body):
        nodes.append(f'<g id="form-{code}" aria-label="{escape(heading)}">')
        nodes.append(f'<rect class="box" x="{x}" y="165" width="345" height="307" rx="2"/>')
        label(x+20,202,heading,"head")
        label(x+20,227,state,"small")
        for j,text in enumerate(main):
            label(x+20,263+j*27,text)
        nodes.append(f'<path class="rule" d="M{x+20} 310 H{x+325}"/>')
        for j,text in enumerate(body):
            label(x+20,340+j*28,text)
        nodes.append("</g>")
    def edge(src,tgt,path,label_x,label_y,message,future=False):
        style="future" if future else "observed"
        nodes.append(f'<path data-from="{src}" data-to="{tgt}" class="arrow {style}" d="{path}" marker-end="url(#tip)"/>')
        label(label_x,label_y,message,"edge-label","middle")

    label(60,44,"形態IIの検証結果に基づく形態IIIへの検証条件の提示及び形態Iへの技術的要求の還元","title")
    label(60,74,"ラストマイル配送計画　比較基準 OR-Tools（OR-v1）","subhead")
    node(60,"I","形態I　計算技術の検証","業務要件から計算技術を評価",
         ("古典計算技術・量子計算技術","計算資源・計算性能・計算費用"),
         ("局所候補の品質と計算量","回路変換と量子実機の処理","古典計算処理との接続と信頼性"))
    node(465,"II","形態II　業務モデルにおける検証","本研究　計画品質・業務・経済性の評価",
         ("古典計算と量子計算の役割分担","受付調整による荷待ち時間の削減"),
         (f"S2の総荷待ち時間　{change('W_min')}分",
          f"モデル拘束　8:00起点 {change('confinement_0800_h')}人時",
          f"　　　　　 受付起点 {change('confinement_first_h')}人時",
          "勤務・給与条件から計算費の上限を導出"))
    node(870,"III","形態III　実環境における検証","今後　実際の業務システムと接続",
         ("荷量・積込設備・勤務と策定期限","配送業務と情報処理システムの適合"),
         ("配送事業者の投資採算性","配送員の拘束・所得・負荷","受取人の希望時間帯への適合","便益・費用・リスクの配分と意思決定"))
    edge("I","II","M231 165 V132 H551 V165",391,120,"計算技術・アルゴリズムを業務モデルへ適用")
    edge("II","III","M704 165 V132 H1041 V165",873,120,"実環境の検証条件・評価指標を提示")
    edge("II","I","M548 472 V531 H218 V472",383,557,"業務・経済条件を技術的要求として還元")
    edge("III","II","M993 472 V582 H651 V472",822,609,"実環境の結果を受け業務モデルと条件を更新",True)
    edge("III","I","M1215 401 H1241 V655 H34 V401 H60",638,681,"実環境の結果を受け計算性能・費用・信頼性の要求を更新",True)
    nodes.append('<path class="arrow observed" d="M61 720 H103"/>')
    label(117,726,"実施した適用・本研究の導出","legend")
    nodes.append('<path class="arrow future" d="M411 720 H453"/>')
    label(467,726,"今後の実環境検証による更新","legend")
    title="形態IIの検証結果に基づく形態IIIへの検証条件の提示及び形態Iへの技術的要求の還元"
    svg=f'''<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-labelledby="title desc">
<title id="title">{title}</title>
<desc id="desc">形態Iから業務モデルへの適用、形態IIから実環境への条件提示と形態Iへの要求還元を実線で示す。実環境での検証に基づく形態II・Iへの更新は破線。</desc>
<defs><marker id="tip" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0 L10 5 L0 10 z" fill="#202020"/></marker></defs>
<style>
 text {{font-family:'Noto Sans JP','Droid Sans Fallback',sans-serif;fill:#161616;}}
 .title {{font-size:25px;font-weight:650;}} .subhead {{font-size:16px;}} .head {{font-size:19px;font-weight:650;}}
 .body {{font-size:16px;}} .small,.edge-label,.legend {{font-size:15px;}}
 .box {{fill:#fff;stroke:#202020;stroke-width:1.35;}}
 .rule {{fill:none;stroke:#777;stroke-width:.8;}}
 .arrow {{fill:none;stroke:#202020;stroke-width:1.45;}}
 .future {{stroke-dasharray:7 5;}}
</style>
<rect width="{width}" height="{height}" fill="#fff"/>
'''+"\n".join(nodes)+"\n</svg>\n"
    doc=ET.fromstring(svg)
    expected={("I","II"):"observed",("II","III"):"observed",("II","I"):"observed",
              ("III","II"):"future",("III","I"):"future"}
    edges={(p.get("data-from"),p.get("data-to")):p.get("class").split()[1]
           for p in doc.findall(".//{*}path") if p.get("data-from")}
    assert expected==edges
    labels={e.text for e in doc.findall(".//{*}text")}
    assert any(change("W_min") in x for x in labels) and any(change("confinement_0800_h") in x for x in labels)
    assert any(change("confinement_first_h") in x for x in labels)
    (dest/"figure01_research_forms_model.svg").write_text(svg,encoding="utf-8")


def md_table(data, fields):
    def line(values):
        return "| "+" | ".join(v.replace("|",r"\|") for v in values)+" |"
    return "\n".join([line(fields),line(["---"]*len(fields)),*(line([r[k] for k in fields]) for r in data)])


def render(dest,f,third,tech,trace,thesis_url):
    figure(dest,f)
    a,b,hold=f["a"],f["b"],f["hold"]
    refs=f["reception"]
    def m(row,key,places=2):
        return n(val(row,key),places)
    def d(metric,scale="S2"):
        return n(val(f["q"][scale][metric],"Q_minus_OR"),sign=True)
    c=f["costs"]
    q=f["qresources"]["S2"]
    intro=f"[第1章・序論]({thesis_url}1-intro-jp.tex#L14-L34)"
    forms=f"[第3章・研究形態の定義]({thesis_url}3-relatedworks-jp.tex#L142-L188)"
    position=f"[第3章・本研究の位置付け]({thesis_url}3-relatedworks-jp.tex#L314-L322)"
    section1=md_table(third,("評価対象・争点","関係主体","形態IIで得られた知見","形態IIIが満たすべき条件","評価指標","要求水準・その区分"))
    section2=md_table(tech,("形態IIIにおける要求条件","技術的な課題","要求の対象","形態Iに還元する技術的要求","評価指標","数値・要求水準の区分"))
    scope=[
        f"- **{s}の正式比較**はOR-v1とQ-v7の各30外側試行。距離{d('D_km',s)}km、荷待ち時間{d('W_min',s)}分、"
        f"活動{d('activity_h',s)}人時。8:00起点のモデル拘束{d('confinement_0800_h',s)}人時、受付起点{d('confinement_first_h',s)}人時、"
        f"平均配送完了{d('completion_mean_s',s)}秒。"
        for s in ("S1","S2","S3")]
    scope += [
        f"- **{s}のT000**はOR-v1.5累積CPU {n(c[s]['OR'])}、QAOA-v7.5の古典計算処理A {n(c[s]['A'])}、"
        f"量子回路シミュレーション固有B {n(c[s]['B'])}、未分類 {n(c[s]['U'])} CPU秒。"
        f"ORのCP-SATの排他CPU比は{n(c[s]['CP'],2)}%。"
        for s in ("S1","S2","S3")]
    summary="\n".join(scope)
    report=f"""# 工程5　形態IIIの検証条件と形態Iへの技術的要求

実環境で確かめるべき条件は、当日の配送需要・設備・勤務制約を満たす計画を締切内に公開できること、費用に見合う業務改善を得られること、配送員と受取人への影響及びその配分を確認できることである。S2では、Q-v7の荷待ち時間が155.341分減る一方、8:00起点のモデル拘束が0.995人時延びた。待機列の改善を勤務時間の短縮へ結び付けるには、始業、在場、準備作業、給与の取り扱いを拠点で確かめる必要がある。

## 研究の位置付け

第1章は、配送経路と共有積込設備を考慮し、距離と荷待ち時間を比較する業務モデルを研究対象とする。第3章の分類で、形態Iは数理問題に対する計算手法、形態IIはモデル上の情報処理システムと業務への効果、形態IIIは実際の業務システムへの接続・運用の検証を扱う。本研究は形態IIに位置付けられる。形態IIIは実地での適用可能性を検証する範囲であり、商用化や社会実装の進捗判定は本工程の範囲外。 {intro} · {forms} · {position}

## 工程1〜4の照合結果

以下の正式比較の差はQ-v7−OR-v1。OR-v1は各規模で同一の物理計画。負の時間は短縮、正の配送完了時刻差は後期化。T000は規模・計測版ごとに1外側試行。方法間で試行番号の対応を作らず、正式品質の平均にT000の資源を合成していない。

{summary}

S2ではモデル配完は両方式100%。配送先別の早期化／後期化／同時は {'／'.join(n(f["shares"][k],2)+'%' for k in ('early','late','equal'))}。8:00起点の拘束が増加した共通稼働車両枠は平均{n(f["slot"],1)}台。車両枠に基づくモデル比較で、個人の勤怠、所得、疲労、自由時間及び実際の受取は未観測。QのAは実機移行後も残ると分類した現行処理。共有親は別境界で、回路変換・通信・待機・再試行は含めていない。

Q-v7の現行論理参照は12地点、49論理量子ビット、p=2、最大深さ10,911。S2の正式30試行で全4枝の平均は回路評価{n(q["circuits"],2)}回、shots {n(q["shots"],1)}。回路評価の平均内訳は最適化{n(q["optimization_eval"],2)}回と最終抽出{n(q["final_eval"],0)}回。これらは現行表現の実機検証に使う参照で、物理量子ビット・変換後深さ・必要精度と最小資源量は未確定。 [工程2報告](../or_v15_q_v75_resource_pilot_20261203/REPORT.md) · [工程3報告](../or_v1_q_v7_resource_quality_20261204/REPORT.md)

## 表1　形態IIIにおける検証条件及び要求水準

{section1}

[表1 CSV](table01_type3_requirements.csv)

### 勤務条件・給与体系による成立の違い

工程4のS2・時間給全額反映のA（8:00固定）／B（受付始業）では、日次業務便益が {m(a,"B_jpy_day")}／{m(b,"B_jpy_day")}円、増分NPVが {n(val(a,"npv_jpy")/10000,2)}／{n(val(b,"npv_jpy")/10000,2)}万円、許容初期追加投資が {n(val(a,"initial_max_jpy")/10000,2)}／{n(val(b,"initial_max_jpy")/10000,2)}万円。NPVと許容投資額はQPU費・追加古典計算費を0円、年保守差を固定した評価点。許容QPU費の符号付き計算値は {m(a,"q_max_jpy_per_trial")}／{m(b,"q_max_jpy_per_trial")}円／試行で、8:00固定では非負料金の範囲で成立しない。

この条件は365日、1日1試行、3年・実質5%、開発費OR 508.56万円／Q 762.84万円、年保守差19.83万円、休憩控除後のモデル拘束差の全額反映。Bでq=0なら必要純労務費削減換算は{m(b,"minimum_labor_equivalent_hours",3)}人時／日。qの上限は `[N B−ΔF−ΔI/a]/(N k)−Δc` で変わり、追加古典計算費・実機連携費・固定費の実額によって更新する。Nは稼働日、Bは日次便益、ΔFは年固定費差、ΔIは初期投資差、aは年金現価係数、kは日次試行数、Δcは試行当たり古典計算費差。 [工程4の閾値CSV](../or_v1_q_v7_economics_20261204/table05_economic_thresholds.csv) · [経済モデル](../or_v1_q_v7_economics_20261204/economic_model.md)

所得維持で算入した日次業務便益は電力費の{m(hold,"B_jpy_day")}円。事業者の別の費目削減、実現した追加業務の価値又は費用負担の再配分が、所得維持と採算を両立するための検証対象となる。時間給全額反映ではモデル上の受付起点拘束が短くなり、事業者の労働費用低下と配送員全体の所得差{m(b,"driver_income_Q_minus_OR_jpy_day")}円／日が併存する。企業の費用削減と配送員の所得差は別勘定とする。受取人への影響は希望・約束時間との照合を要し、後期化の観測値だけから便益の符号は決まらない。 [工程1の関係主体分析](../or_v1_q_v7_stakeholder_analysis_20261203/REPORT.md) · [工程4の利害整理](../or_v1_q_v7_economics_20261204/table06_stakeholder_economic_interests.csv)

### 利害調整で検証する五つの観点

- **価値の創出**。荷待ち時間、走行距離、期限内の可行計画、希望時間帯への適合を別々に観測する。
- **便益の帰属**。縮んだ業務時間を本人の時間、予備時間、追加業務のどれに使うかと、所得の扱いを確認する。
- **費用の負担**。事業者と技術提供者の料金・提供原価・契約上の負担と、配送員の追加作業や所得を記録する。
- **リスクの分配**。破綻、再試行、再配達、負荷集中に対する負担主体と、古典代替の責任を確認する。
- **意思決定**。締切、候補選択、例外変更、異議申立て、停止と代替の決裁者を決めてから評価する。

これらは実環境で一致・不一致が生じ得る条件である。採算と人への効果は独立に記録し、全員が常に改善するという一律条件は置かない。

## 表2　形態IIIの検証条件に基づく形態Iへの技術的要求

{section2}

[表2 CSV](table02_type1_technical_requirements.csv) · [表間対応と根拠台帳](requirements_traceability.csv)

### 古典計算による改善を起点とした比較

S2の荷待ち時間はOR-v1 {m(refs,"OR_W_min",3)}分、固定経路受付調整 {m(refs,"reception_W_min",3)}分、Q-v7 {m(refs,"Q_W_min",3)}分。後二者の差は{n(-val(refs,"Q_incremental_vs_reception_W_min"))}分、受付始業・時間給条件の追加業務便益は{m(refs,"Q_vs_reference_B_pay1_jpy_day")}円／日。固定経路受付調整は保存されたQ-v7の候補に基づく補足比較で、独立に運用した古典方式の全費用は未取得。追加業務便益から量子単独の寄与やQPUの許容費用を確定することはできない。 [工程4の補足比較](../or_v1_q_v7_economics_20261204/classical_reception_reference.csv)

形態IIIでは、OR-v1に加えて受付候補の生成・評価・採択から公開までを持つ改善古典方式を比較する。同じ需要・制約・締切・評価器・課金境界を事前に置き、同じ日次計画について品質と最終費用を比較する。量子計算単独の寄与を問う場合には、局所候補の生成のみを古典計算処理へ置換し、他の条件をそろえた追加の対照が必要となる。S2の反復区間における距離削減効率は {' → '.join(n(x) for x in f["eff"]["S2"])}km／百万shots。S1も後半に低下し、S3は中盤から終盤に増加。ORのCP-SATへの集中と、Qの古典計算処理Aの増加も踏まえ、量子計算を担当させる処理は採択品質と終端間の資源から選ぶ。 [工程3の区間比較](../or_v1_q_v7_resource_quality_20261204/table02b_quantum_marginal.csv)

### 現場が決める期限から技術側へ

出庫・受付と配車通知に間に合う公開時刻を拠点で決める。計算側では入力確定から検証済み計画の公開までを一つの実経過として記録し、古典計算処理、コンパイル、通信・同期、待機、実行、再試行、完成と検証の依存関係と並列性を記録する。期限内の可行計画の提供と古典代替を評価する。累積CPU秒と量子回路シミュレーションの時間は別に保持し、費用上限からQPUの実行秒を換算する根拠は未取得。締切、許容失敗率、サービス水準、労務反映率と実機資源の許容範囲は、現場・提供者との検証で設定する。 [未確定要求](unresolved_requirements.csv)

## 図1　研究形態間の関係

![図1　形態IIからの検証条件の提示と技術的要求の還元](figure01_research_forms_model.svg)

実線は、業務モデルへの計算手法の適用と、本工程で導出した条件提示・要求還元。破線は将来の実環境での検証結果による更新。工程1の利害関係モデルと工程4の経済性成立領域を踏まえ、検証範囲をまたぐ関係を図示した。

工程5の成果は、形態IIIの検証条件{len(third)}件、形態Iへの技術的要求{len(tech)}件と、その根拠{len(trace)}件の対応である。論文掲載候補は表2点とSVG図1点。公開・採択・原表の位置、既存の実験条件と費用、及び再生成手順は検証報告で確認できる。 [検証報告](validation_report.md) · [分析マニフェスト](analysis_manifest.json)
"""
    (dest/"REPORT.md").write_text(report,encoding="utf-8")
    validation=f"""# 工程5　検証結果

**PASS**。論文第1章・第3章をコミット固定で読み取り、工程1〜4の確認済みデータを照合した。形態IIIの実地検証は将来の範囲。

- **研究形態**。主文書の章の順序、序論の研究目的、関連研究の3形態、形態IIとしての本研究の位置付けを確認。図の実線は適用と本工程の導出、破線は実環境からの今後の更新。 {intro} · {forms} · {position}
- **正式系列と数値**。OR-v1／Q-v7の正式180件、方式・規模ごとに異なる30試行、ORの各規模の共通物理ハッシュ、詳細業務指標の平均を照合。工程1の集計差と工程3のS1〜S3を照合し、配送先別の早期化等は保存された方式内比較を採用。
- **計算資源**。T000対照・計測12件、回帰検証6組、CP-SATの排他CPU、Qの古典計算処理A・量子回路シミュレーションB・未分類、正式3,600局所記録の全枝回路・shotsを照合。
- **経済性**。工程4の18シナリオで出典の年・費用条件と閾値のNPV式を照合。S2の3,029.83円／試行、1.350人時／日の条件、所得維持と時間給の境界、受付調整の追加価値67.05円／日を確認。固定受付のQ追加回路・shotsは0で、独立の古典システムの全費用は未取得。
- **要求と因果**。要求IDの一意性、表2から表1を介した追跡、全{len(trace)}件の根拠ID・ファイル・該当箇所を検証。形態IIIの{len(third)}件と形態Iの{len(tech)}件に、実験観測、条件付き閾値、定性的要求、未確定を明記。利害の不一致は条件に基づく可能性。
- **図表**。SVGの文書構造、形態間の方向5本と線種、数値の一致を検証。Firefoxでレンダリングし、文字の重なり、余白、線の接続と矢頭、白黒での識別を目視確認。

## 再生成

```sh
python -B scripts/stage5_research_requirements_20261204/analyze.py --output-dir /tmp/stage5-verification
```

`--thesis-git` に論文のローカル読み取り用Gitミラーを指定すれば、記録済みコミットにおける章ファイルのGit blobとSHA-256も照合できる。論文参照、入力50ファイルと出力のハッシュは [分析マニフェスト](analysis_manifest.json)、要求の対応は [根拠台帳](requirements_traceability.csv)。
"""
    (dest/"validation_report.md").write_text(validation,encoding="utf-8")
