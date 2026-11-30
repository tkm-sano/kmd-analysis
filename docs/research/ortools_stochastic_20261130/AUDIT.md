# 正式v7のOR-Tools・QAOA実装と保存結果の監査

正式実験の実行元は、登録 `grouped-formal-v7-20261126` の `EXECUTION_MIRROR.tar.gz` と同じ凍結ソース。起点のローカルGit HEADは `ab79b9ddf52b604d5a162fc66c37b0fc967690d4`。実際の実行は登録アーカイブで特定した。登録SHA-256は `bd834714b614d3bd7e1f7f8eae4b5de9afbdb90b9c9516b22b7b58c0aaa78e9f`、アーカイブSHA-256は `6879e62ea39ea61da7f519858e58498316531ac9b5b0c91448214aed19a9bd01`。登録のチェックサム9件、凍結ミラー270件と入力15件が一致した。起動・完了記録による実績はC、D古典、D量子が各90件。登録時のHOLD記録と実行後の完了記録は時点が異なる。実行環境はCがOR-Tools 9.14.6206、D量子がQiskit 2.1.1とAer 0.17.2のMPSシミュレーション。 [登録・実行・独立監査のハッシュ](../../../results/ortools_stochastic_20261130/V7_PROVENANCE.json)

| 規模 | 正式Cの異なるseed数 | 異なるRoutingの最終経路列 | 異なる最終物理計画 C / D量子 | CがBを保持 | CのD［km］ | CのW［分、厳密値］ |
|---|---:|---:|---:|---:|---:|---:|
| S1 | 30 | 1 | 1 / 26 | 0/30 | 442.5753 | 2788/15 |
| S2 | 30 | 1 | 1 / 22 | 30/30 | 759.6125 | 5609/20 |
| S3 | 30 | 1 | 1 / 30 | 0/30 | 1319.4419 | 25567/60 |

Cは外側試行ごとにRouting初期化で `solver().ReSeed(C_seed)` と `sat_parameters.random_seed=C_seed` を設定し、後段CP-SATの各段階にも同じ `C_seed` を設定した。RoutingのSAT経路は無効で、GLS本体はそのSAT seedを使わない。凍結実装はRouting近傍を確率化する演算子を登録していない。CP-SATは単一worker、`FIXED_SEARCH`、決められた変数順と値順、Bのヒント、presolve・probing・linearization・LNS・restartを無効化した。seedの変更がこの構成の探索列を変えたかは、保存記録からは判定できない。各規模のRouting最終経路、CP段階の状態・時刻・目的値、最終物理ハッシュは30件で一致しており、同じ有限探索設定で同じ出力を返したことが確認できる。

Routingの標準近傍群はRelocate、Exchange、Cross、Lin–Kernighan、2-opt、Or-opt等を定義順に組み合わせる。各演算子の候補を局所探索器が順に生成し、目的・制約フィルタと必要なCP伝播を通じて受理する。GLSの局所最適点では、弧コストを現ペナルティ＋1で割った効用の最大値を取る弧をすべてペナルティ付けする。内部は整数化した道路距離と容量、全配送先訪問を扱い、受付・休憩・FCFSは後段で扱う。Routingは初期・最終経路の和集合だけを保存してCPへ渡す。全近傍、受理解列、CPの全分岐順の記録がないため、保存結果だけから探索過程の決定論性や全履歴の一致は判定しない。 [Routing 9.14](https://github.com/google/or-tools/blob/v9.14/ortools/constraint_solver/routing.cc#L4990)・[局所探索器](https://github.com/google/or-tools/blob/v9.14/ortools/constraint_solver/local_search.cc#L4028)・[GLSのペナルティ](https://github.com/google/or-tools/blob/v9.14/ortools/constraint_solver/search.cc#L4173)

Cは1枝。Routing停止条件は `max(256, 16×配送先数)` 回の `CustomLimit` 検査で、3規模とも実測は16,000、32,000、64,000。Routingから渡った経路集合は18、35、68経路。CP-SATの内部SAT solve当たり競合設定256、段階当たり改善通知8件。物理計画全体の共通評価器への論理提出は1件。30件とも最初の目的段階でFEASIBLEとなり、厳密最適が必要な後続段階へ進まなかった。通知数はS1/S2/S3でそれぞれ8/1/8。S2はCP候補とBの距離・待機が厳密に同値で、物理計画は別だった。選択規則で完全同点時に初期計画Bを保持した。S1とS3は改善したが、経路プール内でも後続同点段階の最適性は未確認。S2の既存の限定感度分析では、同じ35経路で競合設定1,024により距離と待機が改善した。現行予算での改善余地を示す事例である。 [全90件のCの探索と採択の監査CSV](../../../results/ortools_stochastic_20261130/V7_C_AUDIT.csv)

CとD量子は同じ登録ハッシュの固定B、需要、OD、計測定義を使用した。Cのネイティブ初期割当はBの車両・便・訪問順を含む。Dの枝は受付時刻を含む物理計画Bから始まる。CのRouting内部に受付・積込・休憩の変数はなく、Bを物理計画として保全するのは外側処理。CのCPは共通物理制約の表現と候補評価を照合し、Dも共通完成器で全制約を確認する。全270件の科学記録と共通条件を既存の最終整合性検証で独立に確認済み。

D量子は4枝で、枝当たり最大10反復、70物理完成試行、局所12地点。seed台帳は枝・反復・用途別で、局所対象、QAOA初期角、学習・最終測定などで使用する。30×3×4枝は3,600局所呼出し、84,393最適化評価、120,393,000 shots。各学習1,000、最終10,000 shots。局所QUBOは候補生成用。外側の最終枝選定は、B基準両立改善率最大、相対改善の和最大、距離最小、待機最小、枝番号昇順。Bの分母が0なら、その指標を先に最小化する辞書式に切り替わり、率を未定義とする。枝はBを内包し、外側で全4枝を要求する。Cも同じ物理目標の厳密整数表現を後段CPで使い、CP候補とBの同点ではBを優先する。Routing・局所QUBO・候補生成・採択機会は方式ごとに異なる。 [QAOAの全360枝の評価・計数](../../../results/ortools_stochastic_20261130/V7_QAOA_BRANCHES.csv)

## 再現に用いる識別子

- 保存先 `output/iterative_d3/formal_J30_grouped_v7_20261126` の `MANIFEST.json`、`SEEDS.csv`、`ENVIRONMENT.json`、`method_execution/*/{START,COMPLETE}.json`。
- 凍結アーカイブ内の `scripts/run_grouped_formal_v3.py`、`scripts/run_grouped_loading_v2.py`、`src/kmd_toc/common_initial_v1/engines.py`、`src/kmd_toc/grouped_loading_v2/{methods,cp,model,search}.py`。
- 最終整合性検証の `run/{TRIAL_CHECK,TRIAL_METRICS,D_BRANCH_CHECK,FIXED_B_CHECK}.csv`。Cの保存パスから `RESULT.json`、`WORK_ACCOUNTING.json`、`CP_CANDIDATE.json` を参照できる。
