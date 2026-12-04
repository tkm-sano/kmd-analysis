import argparse
import csv
import hashlib
import json
import subprocess
from pathlib import Path
from xml.etree import ElementTree

from audit import (
    BASE, DETAIL, F, ORIGINAL_OR, ORIGINAL_Q, ROOT, SCALES, STAGES, check,
    digest, display, economic_audit, formal_audit, index, load, read, records, rel, resource_audit,
)
from documentation import (
    OLD_FIGURES, RQ_PATH, STATS_PATH, THESIS_SHA, THESIS_URL, inventory,
    open_issues, proposed_contents, report_md, sources_md, summary_audit,
    traceability, validation_md,
)
from figures import cost_figure, research_figure
from presentation import A1,A2,A3,A4,A5,G1,G2, REQUIREMENTS, placement_text, table1,table2,table3,table4,table5

OUT = BASE / "or_v1_q_v7_final_synthesis_20261204"
SOURCE = Path(__file__).resolve().parent
THESIS_FILES = {
    "0-thesis-jp.tex": ("b341e81aa9c4fd44ba2b56edca917e121267e1046403e409172496d195fba176","L279-L284"),
    "1-intro-jp.tex": ("4b63395dc8ccadbfe00dac4f3e086e3afff5495fcd3b70441529924c5bee5687","L24-L34"),
    "3-relatedworks-jp.tex": ("b4a012df83bbd3cdce627c12b80a2324c185398fdb389c5a928d6f81f29ec481","L146-L188"),
    "4-methodology-jp.tex": ("207c1b4b340f581dfaa3a1b6298484a7b8e983ba7e3e7a89744cd3c50bba340d","L791-L847"),
    "5-experiments-jp.tex": ("8da21d54c28a61e4e78a790e7fea3da42d64f803eef194f6029b3deae631ca6b","L239-L253"),
    "6-results-jp.tex": ("3c044b1d662ec598b71ad85901dc41e617516b9deeea82796f81d1a82ebb206e","L23-L327"),
    "Appendix-jp.tex": ("bedc2c20301367b631fc7a62f7703aec04dcde617256bb4f1ce779f9d6127695","L529-L595"),
    "kmd-thesis.sty": ("504190b66bcbb9e4e35ab7fcbe67f434e3136003feb800c06f45c8bfe323bfa4","L218"),
}


def text_file(path, value):
    path.write_text(value, encoding="utf-8")


def csv_file(path, labels, rows):
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(labels)
        for row in rows:
            check(len(row)==len(labels), (path,row))
            writer.writerow(row)


def thesis_records(git):
    files = {}
    for name,(sha,lines) in THESIS_FILES.items():
        if git is not None:
            source = subprocess.check_output(["git","-C",str(git),"show",f"{THESIS_SHA}:{name}"])
            check(hashlib.sha256(source).hexdigest()==sha, name)
        files[name] = dict(sha256=sha,url=f"{THESIS_URL}/{name}#{lines}")
    old = load(OLD_FIGURES/"verification_v1.json")
    check(old["comparison"] == {"ortools":"OR-v1","qaoa":"Q-v1"},"old figure provenance")
    old_wait = index(records(OLD_FIGURES/"table_2_wait_min_v1.csv"),"scale","method")
    check(display(old_wait["S2","D_quantum"]["reduction_exact"])=="89.491" and display(old_wait["S3","D_quantum"]["mean_exact"])=="195.057","old thesis values")
    old_dual = index(records(OLD_FIGURES/"dual_reduction_summary_v1.csv"),"scale")
    check([int(old_dual[s,]["achieved"]) for s in SCALES] == [1,30,6], "old thesis joint counts")
    return dict(commit=THESIS_SHA,access="read-only",publication_width_mm=146,files=files)


def requirements_check():
    v = {r["要求ID"] for r in read(5,"table01_type3_requirements.csv")}
    t = {r["技術要求ID"] for r in read(5,"table02_type1_technical_requirements.csv")}
    refs = read(5,"requirements_traceability.csv")
    check(len(v)==7 and len(t)==6 and len(refs)==42,"upstream requirements")
    check({k for row in REQUIREMENTS for k in row[0].split("・")} == v,"V requirement coverage")
    check({r["要求ID"] for r in refs}==v|t,"requirements evidence")
    for r in read(5,"table02_type1_technical_requirements.csv"):
        check(any(req in r["共通要求ID"] for req in v), r["技術要求ID"])


def manifest(output,inventory_rows,thesis,formal,joint):
    inputs = {ROOT/r[2] for r in inventory_rows if not r[2].endswith("/")}
    inputs.update(DETAIL/name for name in formal["output_sha256"])
    inputs.update({DETAIL/"experiment_manifest.json",RQ_PATH,STATS_PATH,OLD_FIGURES/"verification_v1.json",OLD_FIGURES/"table_2_wait_min_v1.csv",OLD_FIGURES/"dual_reduction_summary_v1.csv",
                   ORIGINAL_OR/"MANIFEST.json",ORIGINAL_OR/"method_execution/C_Idual/COMPLETE.json",
                   ORIGINAL_Q/"DESIGN.json",ORIGINAL_Q/"OBSERVATIONS.csv",ORIGINAL_Q/"REGISTRATION.json",ORIGINAL_Q/"VERIFICATION.json",
                   ROOT/"output/thesis_discussion_economics_20261202_or_v1_q_v7/inputs/notion_public_sources.md"})
    for folder in (STAGES[2]/"source_evidence",):
        inputs.update(f for f in folder.iterdir() if f.is_file())
    for stage in (3,4,5):
        stage_manifest = load(STAGES[stage]/"analysis_manifest.json")
        for name,sha in stage_manifest["output_sha256"].items():
            check(digest(STAGES[stage]/name)==sha,(stage,name))
    outputs = {f.name:digest(f) for f in sorted(output.iterdir())}
    return dict(
        analysis="工程6・既存成果の最終監査と統合",
        formal_series={"OR-v1":"C_Idual","Q-v7":"D_quantum_common_reception_p2_v7"},
        formal_counts={"scales":list(SCALES),"trials_per_method_scale":30,"trials_total":180},
        formal_details_manifest=rel(DETAIL/"experiment_manifest.json"),
        formal_executable_git_commit=formal["git_execution_commit"],
        formal_joint_counts_vs_common_OR=joint,
        pilot_scope={"series":["OR-v1.5","QAOA-v7.5"],"trials_per_arm_method_scale":1,"outer_index":"T000","measurement_comparison_runs":12},
        thesis=thesis,primary_references="sources.md",
        input_sha256={rel(p):digest(p) for p in sorted(inputs)},
        scripts={rel(f):digest(f) for f in sorted(SOURCE.glob("*.py"))},
        output_sha256=outputs,
    )



def assumptions_table(rows):
    labels = (*rows[0],"監査確認")
    text = "工程4の採用設定を維持。公開参照・仮定・未確定は根拠区分を参照。"
    result = [(*r.values(),text) for r in rows]
    inherited = (
        ("正式系列","各規模OR-v1とQ-v7を各30外側試行。ORは物理計画が同一","180","180","外側試行","正式実験の設定値",rel(DETAIL/"experiment_manifest.json"),"試行番号で方式間を対応させない"),
        ("共通初期計画","規模ごとに固定したClarke–Wright法の計画","各規模1","1","計画／規模","正式実験の設定値",rel(STAGES[3]/"fixed_initial_plans.csv"),"表1の古典計算処理の改善基準。正式なOR-Tools比較とは別の参照"),
        ("T000","計測前後6組・12実行のうち計測有りは各方式・各規模1件","12","12","外側実行","追加計測の観測値",rel(STAGES[2]/"regression_check.csv"),"正式30試行の平均と混合しない"),
        ("CPUの比較範囲","親子のCPU時間・排他工程。Qの共有親は外側試行から分離し波単位で別記","ナノ秒の原記録","","CPU秒","追加計測の観測値",rel(STAGES[2]/"measurement_spec.md"),"CPU時間・実経過時間・課金時間を分離"),
        ("配送完了","配送先作業終了の時刻。共通ORと配送先ID別に整数秒比較","サービス終了時刻","","秒","正式実験の結果",rel(DETAIL/"data_dictionary.md"),"実配完・受取希望・再配達は未取得"),
        ("受付始業の適用","第1便受付以前をモデル拘束に算入しない勤務条件","比較シナリオ","","","分析上の仮定",rel(STAGES[4]/"economic_model.md"),"点呼・準備を含む実際の始業と所得は実環境で検証"),
    )
    check(len(labels)==12,"assumptions schema")
    result.extend((*row, "", "2026-12-04", "適用なし", "工程6の出典・計測境界の確認。") for row in inherited)
    return labels,result


def validate_figures(out):
    ns = "{http://www.w3.org/2000/svg}"
    points = ElementTree.parse(out/G1).getroot()
    shapes = ElementTree.parse(out/G2).getroot()
    for root in (points,shapes):
        check(root.tag==ns+"svg" and root.get("role")=="img","SVG structure")
        check(len(root.findall(ns+"text"))>10 and len(root.findall(ns+"path"))>7,"SVG structure")
        width,height = (int(root.get(k)) for k in ("width","height"))
        check(all(0<float(t.get("x"))<width and 0<float(t.get("y"))<height for t in root.findall(ns+"text")), "SVG labels in viewBox")
    labels = {t.text for t in points.findall(ns+"text")}
    check({"3,029.83 円／試行","1.350 人時／日","8:00固定 −0.995","第1便受付始業 2.669"}.issubset(labels),"SVG economic values")
    check(len([p for p in shapes.findall(ns+"path") if p.get("class")=="line future" and p.get("marker-end")])==3,"future feedback and legend")


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("--output-dir", type=Path, default=OUT)
    cli.add_argument("--thesis-git", type=Path)
    args = cli.parse_args()
    out = args.output_dir.resolve()
    check(not out.exists(), f"New output directory required: {out}")
    check(not any(out.is_relative_to(p) for p in (*STAGES.values(),DETAIL,ORIGINAL_OR,ORIGINAL_Q)), out)

    thesis = thesis_records(args.thesis_git)
    formal,by_group,business,shares,joint,observations = formal_audit()
    classical,hybrid,quantum = resource_audit(observations)
    thresholds,reception,labor,assumptions = economic_audit(by_group)
    requirements_check()
    inv,appendix = inventory()
    check(all((ROOT/r[2]).exists() for r in inv),"inventory paths")
    check(all((ROOT/r[2]).exists() for r in traceability()),"trace paths")
    for s in SCALES:
        row = next(r for r in read(3,"table02c_quantum_formal_outcomes.csv") if r["scale"]==s)
        subset = [r for r in quantum if r["scale"]==s]
        for recorded,summary in (("circuits","circuits_mean_exact"),("shots","shots_mean_exact")):
            check(F(sum(int(r[recorded]) for r in subset),30)==F(row[summary]),(s,recorded))
    totals = "量子回路評価87,330回・119,730,000 shots（90外側試行の全4枝）"
    out.mkdir(parents=True)
    tables = {
        A1:table1(classical),
        A2:table2(classical,hybrid,reception),
        A3:table3(by_group,business,shares),
        A4:table4(thresholds),
        A5:table5(),
        "artifact_inventory.csv":(("工程","成果物","ファイルパス","内容","使用データ","検証状況","最終的な利用方法"),inv),
        "final_audit.csv":(("監査ID","判定","監査項目","根拠","現状・原因","影響・検証結果","対応又は利用条件"),summary_audit(joint)),
        "figure_table_traceability.csv":(("統合図表","対象項目","根拠ファイル","該当箇所","対応関係"),traceability()),
        "final_assumptions.csv":assumptions_table(assumptions),
        "appendix_inventory.csv":(("工程","資料","参照先","役割","区分"),appendix),
        "unresolved_issues.csv":(("事項ID","区分","残存事項","最小限の対応","根拠"),open_issues()),
    }
    for name,(cols,rows) in tables.items():
        csv_file(out/name,cols,rows)
    cost_figure(out/G1,thresholds["S2","A","1"],thresholds["S2","B","1"],labor)
    research_figure(out/G2)
    validate_figures(out)
    documents = {
        "sources.md":sources_md(),
        "proposed_contents.md":proposed_contents(),
        "figure_table_placement.md":placement_text(),
        "validation_report.md":validation_md(totals),
        "REPORT.md":report_md(joint,len(inv),totals),
    }
    for name,value in documents.items():
        text_file(out/name,value)
    data = manifest(out,inv,thesis,formal,joint)
    text_file(out/"analysis_manifest.json",json.dumps(data,ensure_ascii=False,indent=2)+"\n")
    check(len(list(out.iterdir())) == 19,"deliverable count")
    print(f"PASS: {out} (19 files, 180 formal plans, {len(inv)} inventory records)")


if __name__=="__main__":
    main()
