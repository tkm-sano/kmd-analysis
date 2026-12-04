"""Render the Stage 4 reports and an SVG directly from the calculation tables."""
from fractions import Fraction as F
from html import escape
from xml.etree import ElementTree as ET


def n(v, places=2):
    return "—" if v is None else f"{float(v):,.{places}f}"


def find(rows, **fields):
    [row]=[r for r in rows if all(r[k]==v for k,v in fields.items())]
    return row


SOURCES="""# 情報源

## 既存台帳・実験系列

- 正式OR-v1のC_Idual、正式Q-v7のD_quantum_common_reception_p2_v7、両方式の検証済み配送業務詳細、工程2のT000、工程3の分析と検証を使用した。計画と採択受領書のハッシュ、数学的集計の入力を分析マニフェストに記録した。 [工程3報告](../or_v1_q_v7_resource_quality_20261204/REPORT.md) · [工程2報告](../or_v15_q_v75_resource_pilot_20261203/REPORT.md) · [分析マニフェスト](analysis_manifest.json)
- 2026年12月2日付の公開情報台帳はNotion原本と既存評価に保存された `inputs/notion_public_sources.md` を確認。 `economic_evaluation_additional_research_20261202.md` は同名ファイル及び独立ページを確認できなかった。追加費用の根拠は確認済み台帳に加え、下記一次資料を使用した。 [既存OR-v1/Q-v7評価](../../thesis_discussion_economics_20261202_or_v1_q_v7/REPORT.md) · [価格・出典の保存台帳](../../thesis_discussion_economics_20261202_or_v1_q_v7/economic_parameter_sources.csv) · [Notion公開資料台帳](https://app.notion.com/p/fda152f42ce18209bb6681d91232d1ac)
- 既存OR-v2・旧QAOAの経済性資料は比較系列から除外。既存の関係主体評価におけるS2の給与、拘束と希望時間帯に関する条件を引き継いだ。 [関係主体分析](../or_v1_q_v7_stakeholder_analysis_20261203/REPORT.md)

## 開発費・保守費・既製サービス

| 資料 | 年・参照日 | 使用箇所・税と通貨 |
|---|---|---|
| JUAS ソフトウェア・メトリクス調査2025 ガイドブック | 2025、2026-12-04確認 | p.21 図表2-8-1、195件の工数と総費用の回帰係数127.14万円／人月。税区分の統一化は未確認。4/6人月は分析上の仮定。 [原資料](https://juas.or.jp/cms/media/2025/03/25swm.pdf#page=21) |
| JUAS ソフトウェアメトリックス調査2020 | 2020、2026-12-04確認 | 図表H 2-80、自社開発の稼働後5年の狭義保守年平均7.8%。追加開発年平均12.0%は別項目で費用へ未算入。掲載比率を3年間一定と仮定。 [原資料](https://juas.or.jp/cms/media/2020/05/20swm.pdf) |
| LYNA 自動配車クラウド | 2026-12-04確認 | 月額60,000円から、拠点・台数・利用者の見積り。提供ページの税込・税抜と対象構成の見積りは別途確認。独自開発費に加算しない。 [公式](https://lynacloud.net/) |
| Loogia 配車作成 | 2026-12-04確認 | 月額は導入規模別の個別見積り。方式と内部実装・課金範囲は異なる。 [公式](https://loogia.jp/haisya/) |
| OR-Tools、OR-ToolsとOSRMの構築事例 | 2026-12-02保存 | Routing機能と構築構成の例。研究に必要なデータ連携・業務制約・監視の見積りは未取得。 [Google](https://developers.google.com/optimization/routing) · [構築者の公開資料](https://zenn.dev/genda_jp/articles/2026-08-27-ortools-osrm-vrp-on-aws) |

## 古典計算・量子実機を用いた計算の料金参照

| 資料 | 年・参照日 | 使用箇所・税と通貨 |
|---|---|---|
| AWS Fargate公式料金・東京構成例 | 2026-12-02保存、12-04確認 | 東京Linux例の公開額面0.05056 USD／vCPU時、0.00553 USD／割当GiB時。Linuxのイメージ取得開始〜終了、秒単位切上げ・最短60秒。ログ・転送等別、税と手数料の追加なし。 [料金](https://aws.amazon.com/jp/fargate/pricing/) · [東京の公式試算例](https://aws.amazon.com/jp/cdp/ec-container/) |
| Amazon Braket公式料金 | 2026-12-02保存、12-04確認 | 公開額面USD。Cepheus、Emeraldとも0.30／タスク、0.000425／0.00160 USD／shot。予約は4,100／4,000 USD／時。課税・請求額は未取得。 [料金](https://aws.amazon.com/braket/pricing/) · [クォータ](https://docs.aws.amazon.com/braket/latest/developerguide/braket-quotas.html) |
| Amazon Braket Program sets | 2026-12-04確認 | 対応タスクではプログラム／パラメータセットをまとめられる。別構成のタスク並行投入と費用単位を区別。適応的なCOBYLAは前の測定を参照するため実課金件数を固定できない。 [公式仕様](https://docs.aws.amazon.com/braket/latest/developerguide/braket-batching-tasks.html) |
| IBM Quantum製品と使用量 | 2026-12-02保存、12-04確認 | Pay-As-You-Goの公開開始価格96 USD／分、秒単位。Job、Batch、Sessionで使用量境界が異なる。S2実機課金秒は未取得。 [料金](https://www.ibm.com/quantum/products) · [使用量](https://quantum.cloud.ibm.com/docs/en/ibm-quantum-compute/estimate-job-run-time) |
| 日本銀行 外国為替市況 | 2026-12-01 17:00 JST | 159.75〜159.77円／USDの中値159.76。為替手数料・実決済は含めない。 [原資料](https://www.boj.or.jp/statistics/market/forex/fxdaily/fxlist/fx261201.pdf#page=1) |

## 労働費用・車両運行費

| 資料 | 年・参照日 | 使用箇所・税と通貨 |
|---|---|---|
| 厚生労働省 job tag 宅配便配達員 | 2025年賃金構造基本統計調査、2026-12-02保存 | 一般労働者の時間当たり賃金1,893円、残業代・賞与を含む統計参照。実際の時間給・追加残業割増は別。 [原資料](https://shigoto.mhlw.go.jp/Occupation/Detail?occupationId=483) |
| 厚生労働省 就労条件総合調査 | 令和3年調査、2026-12-02保存 | 第16表、運輸業・郵便業の労働費用378,498円と現金給与312,044円／月。job tagと異なる母集団による参考換算。 [原資料](https://www.mhlw.go.jp/toukei/itiran/roudou/jikan/syurou/21/dl/gaiyou03.pdf#page=1) |
| 三菱自動車 ミニキャブEV | 2026年仕様、2026-12-02保存、12-04諸元確認 | 20kWhのWLTC 127 Wh/km。車両価格はグレード・契約・表示時点で異なる。調達額は基準の計画比較に未算入。 [主要諸元](https://www.mitsubishi-motors.co.jp/lineup/minicab_ev/spec/spe_02.html) · [グレード比較](https://www.mitsubishi-motors.co.jp/lineup/minicab_ev/grade/) |
| 東京電力・経済産業省 | 2026年11月以降／2026年12月分／2026年度、12-02保存 | 法人関東スタンダードL第3段階40.54円と燃料調整−4.65円、賦課金4.18円／kWhを用いた参照月。電力費は1.10で除した税抜の円。 [法人料金](https://www.tepco.co.jp/jiyuuka/sp/service-corporate/kanto/standard/index-j.html) · [調整単価](https://www.tepco.co.jp/ep/private/fuelcost2/newlist/index-j.html) · [賦課金](https://www.meti.go.jp/press/2025/03/20260319004/20260319004.html) |
"""


MODEL="""# 経済性評価モデル

## 対象と価格基準

OR-v1を基準、Q-v7を比較対象とする。S2を主対象とし、S1・S3には同じ投資条件を置いて規模の感度を確認する。品質は各規模・方式30計画、計算資源の追加計測値は各規模T000。外側試行番号で方式間の対応を作らない。費用は独自開発の部分評価。クラウドとQPUの公開額面、税抜換算した走行電力、賃金統計は出典ごとの境界で保持し、実請求時の税・手数料・控除・補助金は計上外。既製サービスは別契約の比較候補であり、同じ方式として扱わない。

導入時点を t=0、評価期間を H=3年とする。導入の暦年や技術進歩は条件化しない。初期開発の差 ΔI は2人月分。ΔF は年保守差。共通基盤の同額部分は相殺。追加実機連携の初期支出は I_extra、追加サポート・基盤差など年間額は F_extra、古典計算の変動差は Δc= c_Q−c_OR、実機利用費は q とする。基本シナリオは Δc=0 を置いた部分評価。q=0 は閾値評価の参照点。その他追加費用の実値は未取得。

## 配送業務

モデル拘束の起点はAが8:00、Bが第1便受付。終点は最終帰着と休憩終了の遅い方。時間給の支払対象時間をモデル拘束から休憩を引いた値と仮定する。正の削減時間 h はOR−Q。賃金 w=1,893円／人時は所得の条件付き変化、事業者の平均労働費用 L=2296.140012…円／人時は事業者の費用変化に使う。時間給では反映率 α を掛け、B = L×αh + 距離削減×電力単価、配送員の所得差 Q−OR = −w×αh。所得維持・勤務維持の増分給与は0、給与絶対額は未取得。維持された余裕時間の付加価値は観測事項。運転時間、荷待ち時間、活動時間は条件付き給与支出の上に加算しない。

旧部分評価はBが活動削減、Aが活動＋受付前削減。現モデルで休憩控除後の拘束を評価する際の差は、S2ではその他時間の差0.0625人時／計画に等しい。距離比例電力費を同じ境界で一度だけ加える。車両固定費・保険・維持費は実額未取得。予定車両・バース数は方式間で同じため、固定費削減は計上外。受取希望と実配送への影響は貨幣換算の対象外。

## 情報処理と投資

Fargateの形式換算は `C = FX × (vCPU×u_cpu + GiB×u_mem) × max(60,ceil(T_bill))/3600`。T000壁時間を代入する参照額は現在のホスト観測ベース。実際の課金秒はイメージ取得〜終了。Qの現行観測には量子回路シミュレーションが含まれ、実機移行後の古典計算処理の課金秒に転用しない。直接単価参考は vCPU秒単価をCPU秒に形式適用し、資源占有や請求額を表さない。常時起動は割当1タスクを8,760時間分の単価で示す。予約やコミットメントは契約量・超過額の変数。

Braketの形式換算は `FX × (課金タスク数×タスク単価 + shots×shots単価)`。公開価格表の試算だけは1評価＝1タスクと置き、最適化と最終抽出を含む全4枝の外側資源を使用。1タスク当たりのshotsは両参照機の公開上限内でも、回路変換・物理量子ビット・可行性・同等品質・課金タスク数は未確認。複数回路を同一タスクにまとめる選択肢、実行時間課金、予約はそれぞれ別の契約。IBMは課金秒×公開額面単価で、秒数は未取得。下記qは将来の試行当たり費用、実機の実行時間への換算には使わない。

年金現価係数 a(H,r) = Σ(1+r)⁻ᵗ、G = NB−ΔF−Nk(Δc+q)、増分NPV = −ΔI+aG。ΔIは期首に1回。年等価額ΔI/aは閾値の表示用。費用全体の式に I_extra と F_extra がある場合はそれぞれΔI、ΔFに加える。その他の変動費はΔc又はBのどちらか一方。ORとQの試行回数が異なるときは計算差を N[k_Q(c_Q+q)−k_OR c_OR] とする。今回の回数感度は両方式同数の変化を扱い、日次採用計画数とBは固定。

- q_max = [NB−ΔF−ΔI/a]/(Nk)−Δc。
- ΔI_max = a[NB−ΔF−Nk(Δc+q)]。ΔFは独立に固定する閾値。保守を変更後の投資に連動する条件 ΔF = ΔF_other + mΔI では、上限は a[NB−ΔF_other−Nk(Δc+q)]/(1+a m)。
- B_min = [ΔI/a+ΔF]/N+k(Δc+q)。
- h_min = (B_min−距離比例電力費削減)/L。h は経済的に実現した純労務費換算時間、荷待ち時間は別尺度。
- 費用がすべて同時に変化する場合は同じNPV式に戻る。負の許容値は、他条件を固定した場合の不足額を表す。

感度はS2条件B・時間給を基準に単一変数を変える。ΔI感度ではΔFを固定。QPU費の例は0、上限の半額、上限、上限＋1,000円。反映率は時間差の正負に同率を適用し、勤務・余裕の効果は時間給と別表。投資回収には情報処理費と業務便益双方を使い、費用を年等価と期首の両方へ重複計上しない。
"""


DICTIONARY="""# データ辞書

CSVの分数は十進値と厳密な有理数列 `*_exact` を併記。費用・便益は円。NPVは対象期間の増分額、年間純便益は期首投資を除く年間値。差は表2・4と業務比較の一部がQ−OR。削減・便益はOR−Qを正。空欄は未取得、未定義又は適用外。条件付きゼロは明示する。

| ファイル | 主な定義・単位 |
|---|---|
| assumptions / table01 | 採用根拠、資料年・参照日、通貨・税、適用条件。 |
| table02_system_costs | 方式別絶対額と増減。scopeで現行のT000、公開料金の形式換算、将来の未知変数、基準部分評価を識別。 |
| table03_operational_benefits | OR−Qのモデル支払対象人時、労働・走行電力費用の円／日、企業便益、所得のQ−OR。給与維持ケースの金額0は給与差。 |
| table04_cost_benefit_comparison | 方式別部分小計と増分NPV。所得維持ケースでは実給与の絶対額が不明で、共通給与部分を絶対小計から外す。 |
| table05_economic_thresholds | 評価点q=0・Δc=0での増分NPV、q_max、ΔI_max、必要Bと必要純労務費削減換算時間。 |
| table06_stakeholder_economic_interests | 経営のNPV、配送員への時間・条件付き所得と配送サービス指標、責任の帰属。 |
| classical_reception_reference | 枝別・外側採択平均、配送業務の比較、T000受付区間のCPU、独立システム費は空欄。各枝の最初の受付評価群で正式採択規則に従った最後の暫定案を採る。該当更新なしはB。外側の補足採択はW最小、同値は小さい枝ID。 |
| classical_reception_trial_replays / branch_archive | 元試行と各枝, 候補番号, 保存受付, 物理ハッシュ。経路はBを固定して凍結評価器を利用。再評価に0回の量子回路評価。T000のCPUは保存された探索区間で再評価実行の計時は対象外。 |
| quantum_charge_inputs / public_qpu_references | 方式Qの正式外側30件の全枝を対象。平均の最適化と最終抽出、shotとタスク単価別。 |
| sensitivity_analysis | 単一因子。毎日1採択を固定。qやΔIの参照点はシナリオ。 |
| legacy_benefit_crosscheck | 既存部分評価の再計算と今回の時間境界で置き換えた場合の差。 |
| type1_type3_requirements_inputs / data_gaps | 観測された要求水準の入力と未確定の実地条件。 |
"""


def svg_plot(dest, a, b, loaded):
    # The SVG uses the same exact boundary as the S2 table, including the energy component.
    xmin,xmax,ymax=-2,6,11000
    left,right,top,bottom=120,960,128,506
    cut=a["minimum_labor_equivalent_hours"]
    slope=loaded/a["trials_per_day"]
    X=lambda q:left+(right-left)*(float(q)-xmin)/(xmax-xmin)
    Y=lambda q:bottom-(bottom-top)*float(q)/ymax
    apex=min(F(xmax),cut+F(ymax)/slope)
    assert F(xmin)<a["monetized_hours_saved"]<cut<b["monetized_hours_saved"]<apex
    assert slope*(b["monetized_hours_saved"]-cut)==b["q_max_jpy_per_trial"]
    assert slope*(a["monetized_hours_saved"]-cut)==a["q_max_jpy_per_trial"]
    ys=Y(slope*(apex-cut))
    xb=X(b["monetized_hours_saved"])
    yb=Y(b["q_max_jpy_per_trial"])
    xa=X(a["monetized_hours_saved"])
    data=[]
    def line(x1,y1,x2,y2,sty="axis"):
        data.append(f'<line class="{sty}" x1="{x1:.3f}" y1="{y1:.3f}" x2="{x2:.3f}" y2="{y2:.3f}"/>')
    def label(x,y,txt,sty="body",anchor="start"):
        data.append(f'<text class="{sty}" x="{x:.3f}" y="{y:.3f}" text-anchor="{anchor}">{escape(txt)}</text>')
    def mark(x,y,kind):
        if kind=="circle":
            data.append(f'<circle class="point" cx="{x:.3f}" cy="{y:.3f}" r="6"/>')
        else:
            data.append(f'<rect class="point" x="{x-5:.3f}" y="{y-5:.3f}" width="10" height="10"/>')
    label(60,44,"図1　配送計画システムの経済性成立領域","title")
    label(60,77,"比較基準 OR-Tools（OR-v1）　S2（2,000配送先）　時間給の反映率100%")
    label(60,102,"365日・1試行／日・3年・実質5%　追加開発254.28万円・年追加保守19.83万円・追加古典計算費差0円","small")
    vertices=[(X(cut),bottom),(X(apex),ys)]
    if apex<xmax:
        vertices.append((right,ys))
    vertices.append((right,bottom))
    data.append('<polygon fill="url(#hatch)" points="'+" ".join(f"{x:.3f},{y:.3f}" for x,y in vertices)+'"/>')
    for y in (0,2000,4000,6000,8000,10000):
        line(left,Y(y),right,Y(y),"grid")
        line(left-5,Y(y),left,Y(y))
        label(left-12,Y(y)+5,f"{y:,}","small","end")
    for x in range(xmin,xmax+1):
        line(X(x),top,X(x),bottom,"grid")
        line(X(x),bottom,X(x),bottom+5)
        label(X(x),bottom+27,str(x).replace("-","−"),"small","middle")
    line(left,top,left,bottom)
    line(left,bottom,right,bottom)
    line(X(cut),bottom,X(apex),ys,"boundary")
    line(xb,bottom,xb,yb,"guide")
    mark(xa,bottom,"square")
    mark(xb,bottom,"circle")
    mark(xb,yb,"circle")
    label(265,229,"不成立　増分NPV ＜ 0","region","middle")
    label(833,431,"成立　増分NPV ＞ 0","region","middle")
    label(xa,485,"A　8:00固定","small","middle")
    label(xb+16,485,"B　第1便受付開始","small")
    label(xb-15,yb-17,f"Bの上限 {n(b['q_max_jpy_per_trial'],0)}円","small","end")
    label((left+right)/2,570,"純労務費削減換算時間［人時／日］","body","middle")
    data.append('<text class="body" x="39" y="320" transform="rotate(-90 39 320)" text-anchor="middle">QPU利用費用［円／計算試行］</text>')
    line(122,605,162,605,"boundary")
    label(175,611,f"増分NPV = 0　q=0の必要削減 {n(cut,3)}人時／日","small")
    label(120,642,"□・○は q=0 の条件付き評価点。現行公開料金の参考額は表2に掲載。","small")
    label(120,665,"未算入の実機連携費・追加固定費等を加えると、その分だけ成立領域は縮小する。","small")
    svg='''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1030 690" width="1030" height="690" role="img" aria-labelledby="title desc">
<title id="title">OR-Tools基準の経済性成立領域</title>
<desc id="desc">S2時間給条件。斜線が正の増分NPV、破線がゼロ。8時固定と受付開始の条件付き評価点を示す。</desc>
<defs><pattern id="hatch" width="9" height="9" patternUnits="userSpaceOnUse"><path d="M-3 3 L3 -3 M0 9 L9 0 M6 12 L12 6" stroke="#c3c3c3" stroke-width=".7"/></pattern></defs>
<style>
text {font-family:'Noto Sans JP','Droid Sans Fallback',sans-serif; fill:#151515;}
.title {font-size:25px;font-weight:650;} .body {font-size:18px;} .small {font-size:14px;}
.region {font-size:20px;font-weight:650; paint-order:stroke;stroke:white;stroke-width:5px;stroke-linejoin:round;}
.axis {stroke:#171717;stroke-width:1.2;} .grid {stroke:#dfdfdf;stroke-width:.72;}
.boundary {stroke:#151515;stroke-width:2;stroke-dasharray:8 4;}
.guide {stroke:#424242;stroke-width:1.25;stroke-dasharray:2 4;}
.point {stroke:#151515;stroke-width:1.7;fill:white;}
</style>
<rect x="0" y="0" width="1030" height="690" fill="white"/>
'''+"\n".join(data)+"\n</svg>\n"
    doc=ET.fromstring(svg)
    ids={i.attrib["id"] for i in doc.iter() if "id" in i.attrib}
    assert {"title","desc","hatch"}<=ids and len(doc.findall("{*}polygon"))==1
    (dest/"figure01_economic_feasibility.svg").write_text(svg,encoding="utf-8")


def write_reports(dest, tables, checks, prices, task_hour):
    thresholds=tables["table05_economic_thresholds"]
    a,b=[find(thresholds,scale="S2",start_condition=start,salary_scenario="1") for start in ("A","B")]
    s=[find(thresholds,scale="S2",start_condition="B",salary_scenario=pay) for pay in ("1","2","3")]
    costs=tables["table02_system_costs"]
    info=find(costs,scale="S2",scope="base_partial",cost_or_metric="年間情報処理費 q=0・Δc=0")
    cloud=find(costs,scale="S2",scope="public_proxy_current_sim",cost_or_metric="CPU・メモリ従量の形式的換算")
    capex=find(costs,scale="S2",scope="base_partial",cost_or_metric="初期開発")
    rdata=find(tables["classical_reception_reference"],scale="S2")
    legacy=tables["legacy_benefit_crosscheck"]
    savings=find(tables["sensitivity_analysis"],factor="費用反映率",level="1/2")
    qvalues=[find(tables["public_qpu_references"],scale="S2",device=x) for x in ("Cepheus","Emerald")]
    loaded=prices["labor_cost_jpy_per_hour"]
    svg_plot(dest,a,b,loaded)
    checks["svg_numeric_anchors"]=3
    note=[
        "# 工程4　配送計画システムの経済性評価",
        "",
        f"S2の独自開発シナリオで、勤務開始を第1便受付に合わせ、休憩控除後の拘束時間の差が労働費用に全額反映される場合、"
        f"**QPU費の許容上限は{n(b['q_max_jpy_per_trial'])}円／試行**。"
        f"QPU費と古典計算費差を0と置いた増分NPVは **{n(b['npv_jpy'],0)}円**。"
        f"8:00固定では同じ費用条件で **{n(a['npv_jpy'],0)}円**。"
        "いずれも公開参照単価と明示した投資・勤務条件に基づく部分評価。",
        "",
        "## 表1　前提と比較範囲", "",
        "正式結果はOR-v1とQ-v7の各規模30外側試行、計180計画。計算資源の追加計測は各規模・方式のT000。"
        "S2は2,000配送先・20台／20名・4バース。S1・S3は規模別の補足。"
        "基準は年365日・日次採択1計画・各方式1試行、独自開発4／6人月、導入後3年、実質5%。"
        "導入暦年や将来の古典方式の性能・単価は未設定。"
        "公開平均賃金1,893円／人時、平均労働費用2,296.140円／人時、距離比例電力費4.62626円／kmを採用した。 "
        "[表1 前提](table01_economic_assumptions.csv) · [公開出典と参照日](sources.md)",
        "",
        "## 表2　情報処理費用", "",
        f"初期開発はOR **{n(capex['OR_Tools'],0)}円**、Q **{n(capex['QAOA'],0)}円**。差は **{n(capex['Q_minus_OR'],0)}円**。"
        "年保守の仮定はそれぞれ396,676.80円、595,015.20円で、差は198,338.40円／年。"
        f"S2の基準部分小計は年{n(info['OR_Tools'],0)}円と{n(info['QAOA'],0)}円。"
        "両方式の古典計算費を同額と置き、QPU費0の参照点で保守を加えた額。"
        "実機連携や共通基盤の見積りは未取得。",
        "",
        f"現行T000のS2壁時間を東京Fargateの仮の1タスク（4 vCPU、8 GiB、{n(task_hour,4)}円／時）に代入した参考額は、"
        f"OR {n(cloud['OR_Tools'],3)}円、現在の量子回路シミュレーション込みQ {n(cloud['QAOA'],3)}円／試行。"
        "CPU秒は実測した計算使用量で、クラウドの割当・課金秒は未取得。Qの実機移行後の古典計算処理の費用は変数とした。"
        "S2計測のAは35.035 CPU秒、シミュレーション固有Bは1,522.165 CPU秒、未分類は13.879 CPU秒。共有親は別。"
        "常時稼働、直接CPU秒単価、予約・コミットメントは別の請求形態。 ",
        "",
        f"S2のQ-v7は平均967.87回（最適化927.87回、最終抽出40回）と平均1,327,866.7 shots（最適化927,866.7、最終抽出400,000）。"
        f"1回路評価を1課金タスクとした公開額面換算はCepheus **{n(qvalues[0]['reference_jpy_per_trial'],0)}円**、"
        f"Emerald **{n(qvalues[1]['reference_jpy_per_trial'],0)}円／試行**。"
        f"いずれの換算額もS2の許容上限{n(b['q_max_jpy_per_trial'])}円を上回る。適応的な探索の課金タスク数や実機の同等品質は未検証。"
        "時間課金、タスク・shots課金、予約は個別の契約で評価する。既製サービスの月額は独自開発の小計に含めていない。 "
        "[表2 情報処理費用](table02_system_costs.csv) · [回路・shotsの母数](quantum_charge_inputs.csv) · "
        "[Amazon Braket公開料金](https://aws.amazon.com/braket/pricing/) · [AWS Fargate公開料金](https://aws.amazon.com/jp/fargate/pricing/)",
        "",
        "## 表3・4　勤務条件、業務費用と増分NPV", "",
        "| S2の条件 | 労働費用削減［円／日］ | 電力費削減［円／日］ | 企業便益［円／日］ | 所得差 Q−OR［円／日、車両全体］ | 増分NPV［円］ |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for row in (a,b,s[1],s[2]):
        note.append("| "+row["work_start"]+"・"+row["salary"]+" | "+" | ".join(
            n(row[k],0 if k=="npv_jpy" else 2) for k in ("labor_saving_jpy_day","vehicle_saving_jpy_day","B_jpy_day",
                                                       "driver_income_Q_minus_OR_jpy_day","npv_jpy"))+" |")
    olda=find(legacy,start_condition="A")
    oldb=find(legacy,start_condition="B")
    note+=["", f"既存の部分評価はAで{n(olda['old_B_jpy_day'])}円、Bで{n(oldb['old_B_jpy_day'])}円／日と厳密に再現。"
           "旧式は活動時間（Aのみ受付前を加える）と電力費。計算費は控除していなかった。"
           f"今回の時間給試算は休憩を除くモデル拘束を使用したため、S2でA・Bとも1日{n(b['B_jpy_day']-oldb['old_B_jpy_day'])}円増えた。"
           "差は「その他の時間」が0.0625人時短くなったことによる。労務費と所得の差は別集計。",
           "", "参考の電力費は距離比例分。購入・保険・整備等の固定比較額は未取得。"
           "所得維持では企業の給与支出削減を計上せず、勤務維持の場合の追加業務・余裕時間の売上は未観測。"
           "NPVのOR欄は増分の基準点。方式別の初期開発・年間労働費・電力費・部分小計は表4で確認できる。 "
           "[表3 業務費用の便益](table03_operational_benefits.csv) · [表4 費用・便益の絶対額と増分](table04_cost_benefit_comparison.csv) · "
           "[旧計算との照合](legacy_benefit_crosscheck.csv)",
           "", "## 表5・図1　経済性の成立条件", "",
           "| S2・時間給100% | A 8:00固定 | B 第1便受付開始 |",
           "|---|---:|---:|"]
    for k,label in [
        ("B_jpy_day","日次便益［円］"),("q_max_jpy_per_trial","許容QPU費［円／試行］"),
        ("initial_max_jpy","許容初期追加投資［円、q=0］"),("minimum_B_year_jpy","必要年間便益［円、q=0］"),
        ("minimum_labor_equivalent_hours","必要純労務費削減換算時間［人時／日、q=0］"),
        ("additional_labor_equivalent_hours","観測対象の時間差に対する不足（＋）・余裕（−）［人時／日、q=0］"),
        ("npv_jpy","増分NPV［円、q=0］")]:
        note.append(f"| {label} | {n(a[k],3 if 'hours' in k else 2)} | {n(b[k],3 if 'hours' in k else 2)} |")
    note += [f"| QPU費0円の成立 | {a['q_zero_sign']} | {b['q_zero_sign']} |","",
             "許容初期投資は年保守差を固定した値。負の許容額は、設定条件の既存業務差と費用だけでは非負の支出を賄えないことを示す。"
             f"S2の条件Bでは、q=0で労働費用へ反映すべき割合は約 **{n(100*b['minimum_labor_equivalent_hours']/b['paid_hours_saved'],1)}%**。"
             f"反映率50%では許容QPU費は{n(savings['q_max_jpy_per_trial'])}円／試行。"
             "追加古典計算費が1円／試行増えるごとに許容QPU費は1円下がる。実機連携の追加投資・固定費があればさらに下がる。",
             "",
             "| 規模（時間給反映100%） | Aのq上限［円／試行］ | Bのq上限［円／試行］ |",
             "|---|---:|---:|"]
    for scale in ("S1","S2","S3"):
        aa,bb=[find(thresholds,scale=scale,start_condition=j,salary_scenario="1") for j in ("A","B")]
        note.append(f"| {scale} | {n(aa['q_max_jpy_per_trial'])} | {n(bb['q_max_jpy_per_trial'])} |")
    note += ["", "S1・S3にはS2と同じ独自開発・保守仮定を置いた。規模ごとの実見積りは要取得。"
              "感度分析では給与反映、初期投資、年額、期間、稼働日、計算回数、qを一変数ずつ変更した。 "
              "[表5 成立閾値](table05_economic_thresholds.csv) · [感度分析](sensitivity_analysis.csv) · [数式と境界](economic_model.md)",
              "", "![図1　OR-Tools基準の経済性成立領域](figure01_economic_feasibility.svg)", "",
              "## 固定初期経路と古典計算による受付調整", "",
              "各Q枝の初期受付段階が保持した最後の暫定案を取り出し、外側ごとに荷待ちが最小の枝を採った。同値は枝IDの小さい方。"
              "保存された受付時刻を凍結評価器で再評価し、物理ハッシュを照合した。"
              "正式試行の評価点に基づく補足方式で、独立システムの予算・資源を推定するための実験は範囲外。",
              "",
              "| S2の指標 | OR-v1 | 固定経路＋受付調整 | Q-v7 |",
              "|---|---:|---:|---:|",
    ]
    for key,label in (("D_km","距離 km"),("W_min","荷待ち 分"),("activity_h","活動 人時"),
                      ("confinement_0800_h","8:00拘束 人時"),("confinement_first_h","受付起点拘束 人時"),
                      ("completion_mean_s","平均配完 秒（00:00起点）")):
        note.append(f"| {label} | "+" | ".join(n(rdata[f"{j}_{key}"],3) for j in ("OR","reception","Q"))+" |")
    note += ["", f"S2では、固定経路での受付調整が初期計画から荷待ちを平均{n(rdata['outer_selected_mean_W_gain_vs_B'],3)}分削減した。"
              f"Q-v7の最終計画との差は{n(-rdata['Q_incremental_vs_reception_W_min'],3)}分。"
              f"Qの追加的な日次業務便益は、時間給条件Aで{n(rdata['Q_vs_reference_A_pay1_jpy_day'])}円、Bで{n(rdata['Q_vs_reference_B_pay1_jpy_day'])}円。"
              f"固定経路の受付区間はT000の採用枝{n(rdata['T000_selected_branch_cpu_s'],3)} CPU秒、全4枝の区間合計{n(rdata['T000_all4_window_cpu_s'],3)} CPU秒。"
              "同区間の追加回路とshotsは0。単独システムの計算・運用費と、量子計算単独の因果的寄与は未取得。 "
              "[固定経路比較CSV](classical_reception_reference.csv)",
              "", "## 表6　利害調整と形態I・IIIへの還元", "",
              "企業の予算と配送員の便益は別勘定。受付起点で所得を維持すれば、勤務短縮の余地と事業者の給与削減0円が併存する。"
              "時間給を適用すると、企業の労働費用は減る一方、配送員の所得も減る条件がある。8:00固定でも活動時間は短縮した。"
              "S2では全4バースの占有率は同水準で同時待機の最大が5台から3台へ減った。"
              "平均配送完了は353.821秒後期化し、希望時間や再配達への影響と受取人の貨幣損失は未取得。",
              "",
              "形態Iには、qの上限と許容資源の同時予算、可行性・締切・業務上の労務費削減を合わせた要求を渡す。"
              "49論理量子ビット・p=2・最大論理深さ10,911・約133万shotsは現行方式の観測値。"
              "形態IIIでは勤怠・点呼・準備作業、実給与・請求・電費、希望時間帯、実配完・再配達、障害時の代替策と利益配分を検証する。",
              "",
              "追加の計測が必要な場合、最小の境界確認はS2各方式1外側。親、初期化、公開、割当、請求秒、可行性を同じ試行に結び付ける。"
              "量子実機の費用・性能評価は機種、変換、通信・待機、適応依存、締切、品質の照合条件を登録して行う。"
              "独立の固定経路方式を次の経済基準候補とする場合、受付候補の生成・採用・運用までの全境界が必要。 "
              "[表6 利害関係](table06_stakeholder_economic_interests.csv) · [形態I・IIIへの入力](type1_type3_requirements_inputs.csv) · "
              "[未取得情報](data_gaps.csv)",
              "", "[検証結果](validation_report.md) · [データ辞書](data_dictionary.md) · [出典](sources.md) · [分析マニフェスト](analysis_manifest.json)",""]
    files={"REPORT.md":"\n".join(note),"sources.md":SOURCES,"economic_model.md":MODEL,"data_dictionary.md":DICTIONARY}
    check_text="\n".join(f"| {k} | {v:,} |" for k,v in sorted(checks.items()))
    files["validation_report.md"]=f"""# 検証結果

**PASS**。OR-v1とQ-v7の正式採択180件を詳細・工程3の台帳と照合し、全4枝の回路・shotsの計数を確認した。工程2の12試行はT000として別集計した。固定経路補足の外側採用点と保存ハッシュを、凍結評価器を用いて照合した。

| 照合内容 | 件数 |
|---|---:|
{check_text}

- 公開参照価格と分析の仮定は出典・通貨・税区分で識別。旧部分評価とBraket形式換算のS2を照合。
- 累積CPU、外側の実経過とクラウド課金時計を分離。Qの量子回路シミュレーション費と将来の古典計算処理は別。条件付きq=0・Δc=0は実額と区別。
- 休憩控除後の時間と支出差を照合。年保守・運用と初期費用は別。絶対小計と増分年間便益は整合し、初期費用はNPVに1回だけ反映。
- q_max、ΔI_max、B_minを元式へ厳密分数で代入し、各閾値の増分NPVが0になることを確認。
- SVGの文書構造、軸範囲、A/Bの横座標に用いた削減値、境界の切片・傾き・B点の上限が表5の計算と一致。

## 再生成

リポジトリルートで次を実行する。凍結評価器の決定的な再評価を含む。

```sh
env -u LD_LIBRARY_PATH -u LD_PRELOAD OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 \
  .envs/classical/bin/python -I -B scripts/stage4_economics_20261204/analyze.py --output-dir /tmp/stage4-verification
```

[分析マニフェスト](analysis_manifest.json) のSHA-256で、使用資料と出力を追跡できる。
"""
    for name,content in files.items():
        (dest/name).write_text(content,encoding="utf-8")
