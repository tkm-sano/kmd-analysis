# 検証結果

**PASS**。OR-v1とQ-v7の正式採択180件を詳細・工程3の台帳と照合し、全4枝の回路・shotsの計数を確認した。工程2の12試行はT000として別集計した。固定経路補足の外側採用点と保存ハッシュを、凍結評価器を用いて照合した。

| 照合内容 | 件数 |
|---|---:|
| deterministic_distinct_replays | 3 |
| formal_billing_reference_matches | 2 |
| formal_plans | 180 |
| formal_quantum_shots | 119,730,000 |
| formal_quantum_trials | 90 |
| legacy_benefit_matches | 2 |
| pilot_trials | 12 |
| reception_outer_plans | 90 |
| reception_traces | 360 |
| svg_numeric_anchors | 3 |
| threshold_identities | 46 |

- 公開参照価格と分析の仮定は出典・通貨・税区分で識別。旧部分評価とBraket形式換算のS2を照合。
- 累積CPU、外側の実経過とクラウド課金時計を分離。Qの量子回路シミュレーション費と将来の古典計算処理は別。条件付きq=0・Δc=0は実額と区別。
- 休憩控除後の時間と支出差を照合。年保守・運用と初期費用は別。絶対小計と増分年間便益は整合し、初期費用はNPVに1回だけ反映。
- q_max、ΔI_max、B_minを元式へ厳密分数で代入し、各閾値の増分NPVが0になることを確認。
- SVGの文書構造、軸範囲、A/Bの横座標に用いた削減値、境界の切片・傾き・B点の上限が表5の計算と一致。

## 再生成

リポジトリルートで次を実行する。凍結評価器の決定的な再評価を含む。

```sh
env -u LD_LIBRARY_PATH -u LD_PRELOAD OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1   .envs/classical/bin/python -I -B scripts/stage4_economics_20261204/analyze.py --output-dir /tmp/stage4-verification
```

[分析マニフェスト](analysis_manifest.json) のSHA-256で、使用資料と出力を追跡できる。
