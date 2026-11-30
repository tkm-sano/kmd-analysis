# 確率的OR-Toolsの追加比較実験

予備15外側試行・60枝、正式90外側試行・360枝を完了した。正式値・検証・論文用成果物をまとめる。登録、ソース、seed表は予備検証後のFreezeで結合している。下記のパスはこのコミットの同一ツリーを参照する。

| 成果物 | ファイル |
|---|---|
| 既存実験・実装監査 | [監査報告書](../../docs/research/ortools_stochastic_20261130/AUDIT.md)、[v7来歴](V7_PROVENANCE.json)、[C全90試行の監査CSV](V7_C_AUDIT.csv)、[QAOAの全360枝](V7_QAOA_BRANCHES.csv)、[QAOAの資源記録](V7_QAOA_RESOURCES.csv) |
| 設計 | [追加実験設計仕様](../../docs/research/ortools_stochastic_20261130/DESIGN.md) |
| ソース | [実験ランナー](../../scripts/run_ortools_stochastic_20261130.py)、[検証・集計](../../scripts/analyze_ortools_stochastic_20261130.py) |
| 固定設定・乱数seed | [設定JSON](../../configs/ortools_stochastic_20261130/protocol.json)、[seed一覧](../../configs/ortools_stochastic_20261130/seeds.csv)、[正式Freeze](pilot/FORMAL_FREEZE.json)、[正式実行登録](formal/REGISTRATION.json) |
| 予備実験 | [報告書](../../docs/research/ortools_stochastic_20261130/PILOT_REPORT.md)、[検証JSON](pilot/PILOT_VALIDATION.json)、[全15試行](pilot/OUTER_TRIALS.csv)、[全60枝](pilot/BRANCHES.csv)、[物理候補列](pilot/PHYSICAL_TRACE.csv)、[実行ログ](pilot/launch.log)、[介入ログ](pilot/seed-intervention.log)、[枝の原記録](PILOT_EXECUTION_RECORDS.jsonl.gz)、[介入の原記録](PROBE_EXECUTION_RECORDS.jsonl.gz) |
| 正式実験のログ | [起動・完了ログ](formal/launch.log)、[全試行・全枝の実行JSONL](FORMAL_EXECUTION_RECORDS.jsonl.gz) |
| 正式の全評価結果 | [外側90試行](formal/OUTER_TRIALS.csv)、[360枝](formal/BRANCHES.csv)、[物理候補・採択の追跡](formal/PHYSICAL_TRACE.csv)、[4方式全観測](formal/OBSERVATIONS.csv) |
| 集計 | [記述統計CSV](formal/SUMMARY.csv)、[対比CSV](formal/CONTRASTS.csv)、[集計・検証JSON](formal/SUMMARY.json)、[作業量と資源](WORK_AND_RESOURCES.csv) |
| 論文用表・図 | [LaTeX表](formal/thesis_table.tex)、[詳細表](formal/THESIS_TABLE.md)、[箱ひげEPS](formal/distribution.eps)、[平均±標本SD EPS](formal/mean_sd.eps) |
| 既存結果との比較報告 | [正式比較報告書](../../docs/research/ortools_stochastic_20261130/REPORT.md) |
| 再現 | [コマンドと再現の範囲](../../docs/research/ortools_stochastic_20261130/REPRODUCE.md)、[公開結果のSHA-256](SHA256SUMS) |
| 論文反映案 | [第3〜6章の反映案](../../docs/research/ortools_stochastic_20261130/THESIS_PROPOSAL.md) |
