# OR-v1・Q-v7の正式採択計画の詳細データ

**PASS**。方法1により正式採択計画を事後評価し、180件の詳細データを取得した。

| データ項目 | OR-v1の取得件数 | Q-v7の取得件数 | 検証結果 | 保存先 | 残存課題 |
|---|---:|---:|---|---|---|
| 試行別 | 90 | 90 | PASS | [trial_metrics.csv](trial_metrics.csv) | 外側試行を比較単位とし、方式間の試行番号対応は使わない。 |
| 配送員別（配置車両） | 2,100 | 2,100 | PASS | [driver_metrics.csv](driver_metrics.csv) | 実運用の給与・疲労・自由時間は別途検証。 |
| 配送便別（稼働便） | 3,540 | 3,540 | PASS | [trip_metrics.csv](trip_metrics.csv) | モデル上の荷物個数。重量・容積の実測は対象外。 |
| 配送先別 | 210,000 | 210,000 | PASS | [delivery_metrics.csv](delivery_metrics.csv) | 計画上の作業終了。受取希望・実配完・満足度は別途検証。 |
| バース別 | 420 | 420 | PASS | [berth_metrics.csv](berth_metrics.csv) | 共通12時間窓。施設の実績値は別途検証。 |
| 配送業務・拠点イベント | 435,690 | 435,881 | PASS | [activity_events.csv](activity_events.csv) | 施設の待機・占有は半開区間。待機・休憩などは計画上の時間。 |
| 既存資源・候補記録 | 450 | 50,490 | PASS | [computational_resources.csv](computational_resources.csv) | 候補記録も含む。共通境界のwall・CPU・RSSとQの模擬／古典分離は要追加計測。 |

## 表1〜3・図1への利用可能性

| 用途 | 判定 | 充足範囲 |
|---|---|---|
| 表1 配送員の業務時間・負荷 | 充足 | 活動の平均・最大・SD、時間内訳と両起点のモデル拘束。配置・稼働の両分母を明示可能。 |
| 表2 配送サービス水準 | 充足 | 同じ配送先IDでのモデル配完時刻・早期化／後期化／同時割合と完了率。実際の指定時刻・再配達のデータは別途必要。 |
| 表3 主体間の利害 | モデル上の物理量は充足、実際の利害は検証が必要 | 配送員・配送先・拠点の指標変化と負担の移動を照合できる。給与・疲労・自由時間・満足度の評価には現場データが必要。 |
| 図1 主体間の利害関係 | モデル上の関連の記述に充足 | 同じ計画から出る受付・待機・活動・配完・バースの関係を示すデータ。主体の価値判断や因果効果は形態IIIで検証する。 |

## 追加計測

共通の親子計時とRSS、ORのRouting／CPの排他CPU、QのMPS／模擬測定と古典側の処理内訳、候補時点の計時が不足する。各不足の目的と計測点は [resource_measurement_gaps.csv](resource_measurement_gaps.csv) に整理した。

業務評価用の追加最適化は不要。資源の追加計測は各規模・各方式の登録済み1シードを用い、未計測版と計測版を同一条件で各1回比較する範囲から始める。Q-v7では毎回全4枝を対象にし、候補列・乱数来歴・停止理由・shots・採択計画・D/Wに加え、測定の欠測と計測負荷を照合する。Q-v7の既存S2工程計測3件は別の補足系列として扱う。全規模の資源分布や実機値が要る場合は別登録が必要。

## 再生成と来歴

リポジトリルートで、存在しない新規出力先を指定する。

```bash
env -u LD_LIBRARY_PATH -u LD_PRELOAD OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 .envs/classical/bin/python -I -B scripts/extract_or_v1_q_v7_details.py --output output/iterative_d3/or_v1_q_v7_details_recheck
```

実行版・入力・受領書・採択計画は [experiment_manifest.json](experiment_manifest.json)、列・単位は [data_dictionary.md](data_dictionary.md)、検証の詳細は [validation_report.md](validation_report.md)、出典と粒度別件数は [data_inventory.csv](data_inventory.csv) を参照。
