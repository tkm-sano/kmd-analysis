# OR-v1・Q-v7の正式実験と再現手順

## 実験系列

| 対象 | 方式の識別 | 公開記録 |
|---|---|---|
| OR-v1 | OR-Tools、`C_Idual` | [正式登録](../../output/iterative_d3/formal_J30_grouped_v7_20261126/MANIFEST.json)・[方式別完了台帳](../../output/iterative_d3/formal_J30_grouped_v7_20261126/method_execution/C_Idual/COMPLETE.json)・[凍結実行ミラー](../../output/iterative_d3/formal_J30_grouped_v7_20261126/EXECUTION_MIRROR.tar.gz) |
| Q-v7 | QAOA、`D_quantum_common_reception_p2_v7` | [正式設計](../../output/iterative_d3/qaoa_comparison_v7_common_reception_20261201/DESIGN.json)・[正式検証](../../output/iterative_d3/qaoa_comparison_v7_common_reception_20261201/VERIFICATION.json)・[観測表](../../output/iterative_d3/qaoa_comparison_v7_common_reception_20261201/OBSERVATIONS.csv) |
| 採択計画 | 各方式・各規模30外側試行、全180件 | [全採択計画と受領書の個別SHA-256](../../output/iterative_d3/or_v1_q_v7_details_20261203/experiment_manifest.json)・[試行別集計](../../output/iterative_d3/or_v1_q_v7_details_20261203/trial_metrics.csv) |

OR-v1の物理計画は規模ごとに同一です。Q-v7の観測表は比較用の他系列も含むため、Q-v7の集計は上記の方式IDで抽出します。工程2のOR-v1.5・QAOA-v7.5は各規模のT000計測版で、正式30試行の品質の集計と区別します。

OR-v1の実行来歴は [v3ランナー](../../scripts/run_grouped_formal_v3.py) と凍結ミラーのSHA-256、Q-v7は [正式入口](../../scripts/qaoa_postrouting_20261201/formal_v7_common_reception.py) と設計の登録ハッシュで追跡できます。正式系列の実行時Gitコミットは未確定です。共通業務評価と独立検査はミラー内の `src/kmd_toc/grouped_loading_v2/model.py` と `recheck.py` を参照します。

## 分析成果物と再生成入口

| 工程 | 成果物 | 分析入口 |
|---|---|---|
| 正式詳細 | [報告・データの定義](../../output/iterative_d3/or_v1_q_v7_details_20261203/REPORT.md) | [保存計画から抽出](../../scripts/extract_or_v1_q_v7_details.py) |
| 1 配送業務・関係主体 | [報告](../../output/iterative_d3/or_v1_q_v7_stakeholder_analysis_20261203/REPORT.md) | [分析スクリプト](../../scripts/analyze_or_v1_q_v7_stakeholders.py) |
| 2 追加計測 | [報告](../../output/iterative_d3/or_v15_q_v75_resource_pilot_20261203/REPORT.md) | [保存済み計測の集計](../../scripts/stage2_resource_pilot_20261203/analyze.py) |
| 3 計算資源と計画品質 | [報告](../../output/iterative_d3/or_v1_q_v7_resource_quality_20261204/REPORT.md) | [分析スクリプト](../../scripts/stage3_resource_quality_20261204/analyze.py) |
| 4 経済性 | [報告](../../output/iterative_d3/or_v1_q_v7_economics_20261204/REPORT.md) | [分析スクリプト](../../scripts/stage4_economics_20261204/analyze.py) |
| 5 研究形態間の要求 | [報告](../../output/iterative_d3/or_v1_q_v7_research_requirements_20261204/REPORT.md) | [分析スクリプト](../../scripts/stage5_research_requirements_20261204/analyze.py) |
| 6 最終監査、5表・2図 | [報告](../../output/iterative_d3/or_v1_q_v7_final_synthesis_20261204/REPORT.md)・[掲載候補と配置](../../output/iterative_d3/or_v1_q_v7_final_synthesis_20261204/figure_table_placement.md) | [統合・再生成](../../scripts/stage6_final_synthesis_20261204/analyze.py) |

各工程の検証報告書を同じディレクトリに保存しています。工程1の分析ファイルの来歴は、[工程6の入力チェックサム](../../output/iterative_d3/or_v1_q_v7_final_synthesis_20261204/analysis_manifest.json) と [公開ファイル台帳](publication_files.csv) を参照してください。

## 公開cloneでの照合

```bash
python -B scripts/verify_or_v1_q_v7_publication.py
```

公開登録、集計、報告書、分析コード、論文掲載候補のファイルサイズとSHA-256を照合します。GitHubは100 MiBを超えるファイルを受理しません。大容量CSVや、多数のファイルを持つ原計画・試行ログ・測定ビット列・OD入力の原本は研究用保存領域にあります。 [GitHubのファイル上限](https://docs.github.com/en/repositories/working-with-files/managing-large-files/about-large-files-on-github)

## 原記録の取得と完全再生成

[保存データ群の台帳](retained_data_groups.json) は原記録の保存ルート、件数、合計バイト数と、個別ファイル名・サイズ・SHA-256を持つ圧縮CSV台帳の保存場所とハッシュを示します。[主要ローカル資料の台帳](retained_reference_files.csv) は大容量CSV、凍結入力、主要な付随資料をファイル単位で示します。原本はHayateの既存研究作業領域にあり、アクセス権のある研究者は掲載したリポジトリ相対パスのまま取得できます。

完全再生成は元の研究環境にて、台帳・マニフェストに示す記録を元の場所へ準備し、別の出力ディレクトリを指定して実行します。アーカイブ台帳の集中照合は時間と読込帯域を要します。分析スクリプトの一部に保存時の絶対パスと環境指紋があるため、既存の研究ホスト上での再生成を基準とします。外部経済資料の保存版や旧図表の監査入力は、正式な評価標本と区別して使用します。

```bash
# 研究ホストで、取得した台帳・元データを照合（ディレクトリは保存台帳を参照）
python -B scripts/verify_or_v1_q_v7_publication.py --retained-ledgers "$KMD_RETAINED_LEDGER_DIR"
# 統合図表・報告の事後再生成（新しい出力先を指定）
python -B scripts/stage6_final_synthesis_20261204/analyze.py --output-dir /tmp/kmd-stage6-reproduced
diff -qr output/iterative_d3/or_v1_q_v7_final_synthesis_20261204 /tmp/kmd-stage6-reproduced
```

工程1は `--output`、工程2〜6は `--output-dir` に別出力を指定します。工程4は検証報告に記載された古典計算環境で保存済み計画を再評価します。工程2の `analyze.py` は保存済み計測の読み取り入口です。各工程の依存関係と境界は上の報告書と [工程6の検証報告書](../../output/iterative_d3/or_v1_q_v7_final_synthesis_20261204/validation_report.md) で確認できます。
