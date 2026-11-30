# 再現手順

## GitHubのCSV・JSON・図を照合する

成果は `results/ortools_stochastic_20261130/` に保存している。公開版には試行・枝の指標、候補順のハッシュ、近傍デルタの先頭、探索計数・ログ、集計コード、EPS、固定seed表が含まれる。正式ODバイナリ、訪問順を含む計画と凍結実行ビューは研究用保存領域に置く。公開版だけで集計と図を再生成でき、最適化と独立物理再検算には研究領域の凍結資産を使用する。 [既存の公開再現範囲](../TOC_PUBLIC_REPRODUCTION.md)

~~~bash
python3.11 -m venv .venv-ortools-report
.venv-ortools-report/bin/python -m pip install 'matplotlib==3.11.2'
(cd results/ortools_stochastic_20261130 && sha256sum -c SHA256SUMS)
.venv-ortools-report/bin/python -B - <<'PY'
from pathlib import Path
import sys

sys.path.insert(0, "scripts")
import analyze_ortools_stochastic_20261130 as audit

src = Path("results/ortools_stochastic_20261130/formal")
out = Path("reproduced_ortools_tables_and_figures")
out.mkdir()
rows = audit.csv_rows(src / "OBSERVATIONS.csv")
for r in rows:
    for key in audit.METRICS:
        r[key] = float(r[key]) if r[key] else None
        r[f"{key}_exact"] = r[f"{key}_exact"] or None
summary = audit.summarize(rows)
audit.write_csv(out / "SUMMARY.csv", summary)
audit.write_csv(out / "CONTRASTS.csv", audit.contrasts(summary))
audit.papers(out, rows, summary)
PY
cmp results/ortools_stochastic_20261130/formal/SUMMARY.csv reproduced_ortools_tables_and_figures/SUMMARY.csv
cmp results/ortools_stochastic_20261130/formal/CONTRASTS.csv reproduced_ortools_tables_and_figures/CONTRASTS.csv
~~~

`*_EXECUTION_RECORDS.jsonl.gz` は各行に元の結果ファイルの相対パス、SHA-256、JSON本文を持つ。公開CSVの候補ハッシュ、呼出し数、採択、停止理由を個々の記録へたどれる。EPSヘッダーの生成日時や実測資源・プロセスIDは実行ごとに変わり得る。科学的再現性は割当・計画のハッシュ、候補列、丸め前のD/Wで照合する。

## 研究領域で予備・正式実験を再実行する

下記は凍結データ、検証済み旧方式の全保存計画、正本実行ミラーを持つhayateでのコマンド。既存結果は読み取り専用で扱う。CPU番号は、指定するホストで物理コアが重複しない番号に置き換えられる。正式の実行時は64〜111、予備は64〜75を使用した。

~~~bash
set -euo pipefail
cd /home/takuma/kmd-analysis
v7="$PWD/output/iterative_d3/formal_J30_grouped_v7_20261126"
target="$(mktemp -d "$PWD/output/iterative_d3/ortools_stochastic_replay.XXXXXX")"
entry="$PWD/scripts/run_ortools_stochastic_20261130.py"
audit="$PWD/scripts/analyze_ortools_stochastic_20261130.py"
py=(env -u LD_LIBRARY_PATH -u LD_PRELOAD "$PWD/.envs/classical/bin/python" -I -B)
(cd "$v7" && sha256sum -c SHA256SUMS)
"${py[@]}" "$entry" seeds > "$target/seeds.csv"
cmp configs/ortools_stochastic_20261130/seeds.csv "$target/seeds.csv"
"${py[@]}" "$entry" pilot --output "$target/pilot" --cpus "$(seq -s, 64 75)" > "$target/pilot-launch.log" 2>&1
"${py[@]}" "$audit" probe --output "$target/probe" > "$target/probe-launch.log" 2>&1
"${py[@]}" "$audit" pilot --source "$target/pilot" --probe "$target/probe" --output "$target/pilot_report"
"${py[@]}" "$entry" formal --output "$target/formal" --cpus "$(seq -s, 64 111)" \
  --freeze "$target/pilot_report/FORMAL_FREEZE.json" > "$target/formal-launch.log" 2>&1
"${py[@]}" "$audit" formal --source "$target/formal" --output "$target/formal_report"
~~~

中断時は同じ設定、seed表、正式Freeze、CPU集合、出力先を指定して実行する。完了枝を検査して利用し、未完了枝を同じseedで実行する。保存結果を検証するだけの場合、最後の集計コマンドに既存の追加実験出力と新しい集計先を指定する。登録環境はPython 3.11.15、OR-Tools 9.14.6206、NumPy 2.3.1、SciPy 1.16.0、Matplotlib 3.11.2。 [元の登録と入力のハッシュ](../../../results/ortools_stochastic_20261130/V7_PROVENANCE.json)
