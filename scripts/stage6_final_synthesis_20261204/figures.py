from html import escape

from audit import F, check, display


def start(width, height, title, desc):
    return [f'''<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-labelledby="title desc" xml:lang="ja">
<title id="title">{escape(title)}</title>
<desc id="desc">{escape(desc)}</desc>
<defs>
  <marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto" markerUnits="userSpaceOnUse"><path d="M 0 0 L 10 5 L 0 10 z" fill="#171717"/></marker>
  <pattern id="hatch" width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><path d="M 0 0 V 8" stroke="#aaa" stroke-width="2"/></pattern>
</defs>
<style>text {{font-family:"Noto Sans JP","Hiragino Sans","Yu Gothic",sans-serif;fill:#171717}} .label {{font-weight:600}} .line {{fill:none;stroke:#171717;stroke-width:1.6}} .grid {{stroke:#d2d2d2;stroke-width:1}} .future {{stroke-dasharray:6 5}} .box {{fill:#fff;stroke:#171717;stroke-width:1.6}} .shade {{fill:#efefef}}</style>
<rect width="{width}" height="{height}" fill="#fff"/>''']


def text(parts, x, y, value, size=17, align="start", bold=False):
    style = ' class="label"' if bold else ""
    parts.append(f'<text x="{x}" y="{y}" font-size="{size}" text-anchor="{align}"{style}>{escape(value)}</text>')


def line(parts, path, classes="line", arrow=False):
    marker = ' marker-end="url(#arrow)"' if arrow else ""
    parts.append(f'<path class="{classes}" d="{path}"{marker}/>')


def point(parts, x, y, fill):
    parts.append(f'<circle cx="{x}" cy="{y}" r="5.4" fill="{fill}" stroke="#171717" stroke-width="1.6"/>')


def box(parts, x, y, width, height, shade=False):
    color = " shade" if shade else ""
    parts.append(f'<rect class="box{color}" x="{x}" y="{y}" width="{width}" height="{height}"/>')


def write(path, parts):
    path.write_text("\n".join(parts+["</svg>", ""]), encoding="utf-8")


def cost_figure(path, a, b, labor):
    xa, xb = (F(r["monetized_hours_saved_exact"]) for r in (a,b))
    x0 = F(b["minimum_labor_equivalent_hours_exact"])
    qmax = F(b["q_max_jpy_per_trial_exact"])
    check((xb-x0)*labor==qmax and (xa-x0)*labor==F(a["q_max_jpy_per_trial_exact"]),"figure threshold")
    parts = start(730,500,"業務改善量と許容QPU利用費用の関係",
                  "S2の時間給条件における増分NPVゼロの境界線を示す。横軸に8:00固定と第1便受付始業の純労務費削減換算時間を示す。")
    top, bottom, left, right = 76, 353, 103, 698
    ymin, ymax = 0, 5200
    xmin, xmax = F("-1.5"), F("3.6")

    def x(v):
        return round(float(left+(v-xmin)/(xmax-xmin)*(right-left)),3)

    def y(v):
        return round(float(bottom-(v-ymin)/F(ymax-ymin)*(bottom-top)),3)

    text(parts,left,32,"S2・時間給を全額反映",18,bold=True)
    text(parts,left,58,"QPU利用費用［円／計算試行］",17)
    for value in range(0,5001,1000):
        corner = y(value)
        line(parts,f"M {left} {corner} H {right}", "grid")
        text(parts,left-13,corner+6,display(value,0,grouping=True),15,"end")
    y_end = y((xmax-x0)*labor)
    parts.append(f'<path d="M {x(x0)} {bottom} H {right} V {y_end} Z" fill="url(#hatch)"/>')
    line(parts,f"M {x(x0)} {bottom} L {right} {y_end}")
    line(parts,f"M {left} {top} V {bottom} H {right}")
    for value in (-1,0,1,2,3):
        position = x(F(value))
        line(parts,f"M {position} {bottom} v 7")
        text(parts,position,bottom+25,display(value,0),15,"middle")
    line(parts,f"M {x(xb)} {bottom} V {y(qmax)} H {left}", "line future")
    point(parts,x(xa),bottom,"#fff")
    point(parts,x(xb),bottom,"#171717")
    point(parts,x(x0),bottom,"#fff")
    point(parts,x(xb),y(qmax),"#fff")
    text(parts,219,109,"OR-Tools（ベースライン）に対する",16)
    text(parts,219,132,"増分NPV＝0の境界",17,bold=True)
    line(parts,f"M 429 127 H 526 L {x(F('3.20'))} {y((F('3.20')-x0)*labor)}")
    text(parts,362,223,f"{display(qmax,2,grouping=True)} 円／試行",17,bold=True)
    text(parts,362,246,"第1便受付始業での上限",15)
    text(parts,185,283,f"{display(x0)} 人時／日",17,bold=True)
    text(parts,185,306,"QPU利用費0円での下限",15)
    line(parts,f"M 382 301 H {x(x0)} V {bottom-8}")
    text(parts,638,315,"成立域",16,"middle",True)
    text(parts,(left+right)/2,412,"純労務費削減換算時間［人時／日］",18,"middle")
    point(parts,109,441,"#fff")
    text(parts,123,448,f"8:00固定 {display(xa)}",16)
    point(parts,359,441,"#171717")
    text(parts,373,448,f"第1便受付始業 {display(xb)}",16)
    text(parts,103,479,"年間365日・1日1試行・評価3年・実質5%・追加古典計算費0円",15)
    write(path,parts)


def research_figure(path):
    parts = start(730,742,"情報処理システムと社会経済システムの関係",
                  "形態IIの配送業務と条件付き経済性の評価から、形態IIIの検証条件と形態Iの技術的要求を導出する。形態IIIの結果を反映する将来の経路を破線で示す。")
    box(parts,80,26,570,102)
    text(parts,365,59,"形態I　計算技術の検証",21,"middle",True)
    text(parts,365,88,"古典計算技術・量子計算技術",17,"middle")
    text(parts,365,113,"計画品質を満たす計算性能・計算資源・費用",17,"middle")
    line(parts,"M 113 128 V 223",arrow=True)
    text(parts,129,164,"計算技術・アルゴリズム",16)
    text(parts,129,187,"を業務モデルに適用",16)
    line(parts,"M 617 223 V 128",arrow=True)
    text(parts,600,164,"業務・費用から",16,"end")
    text(parts,600,187,"技術的要求を還元",16,"end")
    box(parts,80,223,570,272)
    text(parts,365,254,"形態II　業務モデルにおける検証（本研究）",21,"middle",True)
    text(parts,365,283,"OR-Tools（ベースライン）からQAOAへの変更",17,"middle")
    text(parts,365,312,"配送計画品質・配送業務・情報処理費用の変化",17,"middle")
    text(parts,365,339,"勤務条件・給与体系・削減時間の配分",17,"middle")
    line(parts,"M 365 348 V 361 H 225 V 375",arrow=True)
    line(parts,"M 365 361 H 505 V 375",arrow=True)
    box(parts,108,375,234,48,True)
    box(parts,388,375,234,48,True)
    text(parts,225,405,"配送事業者の経済性",17,"middle",True)
    text(parts,505,405,"配送員・受取人への便益",17,"middle",True)
    line(parts,"M 225 423 V 438 H 365 V 450",arrow=True)
    line(parts,"M 505 423 V 438 H 365")
    text(parts,365,475,"関係主体間の利害が一致・不一致となる条件",17,"middle")
    line(parts,"M 113 495 V 578",arrow=True)
    text(parts,129,540,"実環境での検証条件・評価指標を提示",17)
    box(parts,80,578,570,112)
    text(parts,365,609,"形態III　実環境における検証",21,"middle",True)
    text(parts,365,639,"拠点の業務要件・計画の安定性・採算性",17,"middle")
    text(parts,365,665,"配送員・受取人への影響、費用・便益・リスクの分配",17,"middle")
    line(parts,"M 650 637 H 696 V 77 H 650","line future",True)
    line(parts,"M 696 356 H 650","line future",True)
    line(parts,"M 104 719 H 140",arrow=True)
    text(parts,151,725,"本研究の適用・評価・導出",15)
    line(parts,"M 390 719 H 426","line future",True)
    text(parts,437,725,"今後の実環境検証による更新",15)
    write(path,parts)
