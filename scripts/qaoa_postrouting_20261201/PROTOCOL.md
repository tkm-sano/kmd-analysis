# QAOAの距離探索と共通の後段評価

固定Clarke–Wright計画から4本の独立した枝を開始する。各枝で以前と同じ割当近傍とQAOA局所訪問順候補を生成する。全経路の有向OD距離を、Routingと同じ辺ごとの0.1 m丸めで合計する。各反復の走行距離が最小の候補を次の状態にする。同点は現在の状態を優先し、その後は候補生成順とする。候補の重複を除いたすべての構造上可行な割当を生成順に保存する。等距離の別割当や距離で選ばれなかった候補も後段評価の候補群に含める。

経路候補を保存して生成フェーズを終えたところで、2026年11月30日の確率的OR-Toolsランナーの後段処理を呼ぶ。経路候補を供給する関数だけをQAOAの候補群に差し替える。経路候補の選び方（最大25件・最終候補を含む）、初期経路に対する受付時刻候補（上限20件）、受付時刻の2案、全車両の勤務・FCFS等による再生、候補の重複除外・可行性、1枝70件上限、初期計画の扱い、両立度・同点処理を共通化する。4枝からも既存の共通順位規則に従って選ぶ。

QAOAの局所深さ・サイズ・評価回数・ショット条件には各深さの保存済み正式設定を読み取り専用で用いる。p=2は局所12地点、p=8とp=16は局所6地点。保存済みQAOAとこの変更の影響を探索的に比較するため、同じ規模・試行番号のQAOAの枝seedと用途別seedを使う。追加OR-Toolsの乱数との対応は仮定しない。距離探索中に配送時刻評価が呼び出された場合は停止する。局所のQAOAは同じ局所区間距離で採点する。

経路生成法、探索内部の作業量、候補の実件数は方式によって異なる。実行例は1外側試行の動作検証であり、既存の正式統計の標本とは別である。

## S3・p=16の検証コマンド

```bash
cd /home/takuma/kmd-analysis
env -u LD_LIBRARY_PATH -u LD_PRELOAD OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 \
  MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1 BLIS_NUM_THREADS=1 \
  .envs/quantum/bin/python -I -B scripts/qaoa_postrouting_20261201/run.py \
  --scale S3 --p 16 --trial 0 --cpus 120 123 143 144 --controller 90 \
  --output output/iterative_d3/qaoa_postrouting_s3_p16_replay
```

各枝の `ROUTE_BANK.json` と `DISTANCE_SELECTION.json` は経路生成、`RESULT.json` は後段の候補評価を記録する。`SUMMARY.json` と `COMPARISON.csv` に最終採択計画と保存済み比較をまとめる。すでに存在するディレクトリを指定すると停止する。
