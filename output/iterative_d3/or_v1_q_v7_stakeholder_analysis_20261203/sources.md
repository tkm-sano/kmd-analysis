# 情報源及び参照先

## 実験・既存分析

- 正式入力一式 `output/iterative_d3/or_v1_q_v7_details_20261203/`。180計画の台帳、採択SHA-256、問題・ODは `experiment_manifest.json`。
- 入力の `data_dictionary.md` と `validation_report.md` で算出条件と先行検証を確認し、 `data_inventory.csv` で読み取り件数を照合した。
- 既存経済性評価 `output/thesis_discussion_economics_20261202_or_v1_q_v7/`。 `input_manifest.json` でOR-v1/Q-v7の正式系列を確認し、価格条件は `economic_parameters.json`・`economic_parameter_sources.csv` の保存版を採用。試算は `economic_results_s2.csv`、課金の参考は `cost_trial_references_s2.csv`。
- 円換算・各単価は2026年12月2日の保存資料に基づく参照。現在価格への差し替えや、実課金の推定補完はしていない。

## 公開資料

- 厚生労働省の改善基準告示。実地の拘束・休息・運転条件の評価枠。モデル休憩の充足率を法令適合判定へ代入しない。 [改善基準告示](https://driver-roudou-jikan.mhlw.go.jp/truck/notice)
- 厚生労働省の労働時間把握ガイドライン。指揮命令下の手待時間や指示された準備・後始末の扱い、客観的記録の根拠。 [ガイドライン掲載資料](https://jsite.mhlw.go.jp/gifu-roudoukyoku/content/contents/000674070.pdf#page=11)
- 国土交通省の再配達削減資料と事業者の受取変更案内。希望帯・通知・受取方法・不在を観測する根拠。公表再配達率を実験の入力や欠測補完に使用していない。 [国土交通省](https://www.mlit.go.jp/seisakutokatsu/freight/re_delivery_reduce.html) · [ヤマト運輸](https://www.kuronekoyamato.co.jp/ytc/customer/redelivery/change/date/)
- 既存評価の賃金・企業負担換算の出典。job tagの賃金は給与条件に仮置きした場合の例示、総合調査は第16表の運輸業・郵便業欄の月額2項目を使う。母集団が異なる。 [job tag](https://shigoto.mhlw.go.jp/Occupation/Detail?occupationId=483) · [就労条件総合調査・第16表](https://www.mhlw.go.jp/toukei/itiran/roudou/jikan/syurou/21/dl/gaiyou03.pdf#page=1)

### 既存の費用パラメータの直接出典

| パラメータ | 出典 | 保存台帳の参照時点 |
|---|---|---|
| distance_cost_jpy_per_km | [三菱 ミニキャブEV主要諸元](https://www.mitsubishi-motors.co.jp/lineup/minicab_ev/spec/spe_02.html) | 2026-12-02参照 |
| distance_cost_jpy_per_km | [東京電力 法人向けスタンダードプラン 関東](https://www.tepco.co.jp/jiyuuka/sp/service-corporate/kanto/standard/index-j.html) | 2026-11-01以降 |
| distance_cost_jpy_per_km | [東京電力 燃料費調整単価等一覧](https://www.tepco.co.jp/ep/private/fuelcost2/newlist/index-j.html) | 2026年12月分 |
| distance_cost_jpy_per_km | [経済産業省 2026年度再エネ賦課金](https://www.meti.go.jp/press/2025/03/20260319004/20260319004.html) | 2026年5月～2027年4月検針 |
| fargate_vcpu_usd_per_hour | [AWS ECS/Fargate 東京リージョン構成・料金試算例](https://aws.amazon.com/jp/cdp/ec-container/) | 2026-12-02参照 |
| fargate_vcpu_usd_per_hour | [AWS Fargate料金](https://aws.amazon.com/jp/fargate/pricing/) | 2026-12-02参照 |
| braket_task_usd | [Amazon Braket Pricing](https://aws.amazon.com/braket/pricing/) | 2026-12-02参照 |
| cepheus_shot_usd | [Amazon Braket Pricing](https://aws.amazon.com/braket/pricing/) | 2026-12-02参照 |
| emerald_shot_usd | [Amazon Braket Pricing](https://aws.amazon.com/braket/pricing/) | 2026-12-02参照 |
| ibm_payg_usd_per_minute | [IBM Quantum Products and services](https://www.ibm.com/quantum/products) | 2026-12-02参照 |
| fx_jpy_per_usd | [日本銀行 外国為替市況 2026年12月1日](https://www.boj.or.jp/statistics/market/forex/fxdaily/fxlist/fx261201.pdf#page=1) | 2026-12-01 17:00 JST |

## 入力の指紋（SHA-256）

- 正式詳細データのマニフェスト `11b43ddf219f1b35222d0178833c4cf2706e43d0e46089be56053dd0db05bee6`。
- 詳細データ `REPORT.md` `b397f850419b71c9b5a2073b529069c5ce1b3f06a5ca2a613404f041b03e1193`。
- 詳細データ `activity_events.csv` `bab29cc337c1870e16007533b1416f339d62ee5702d582a373cdbc1e1cb1130d`。
- 詳細データ `berth_metrics.csv` `815f42113e57f1519613a4441358ad79ed63743e260676928a71eedc219707b3`。
- 詳細データ `computational_resources.csv` `ef4e7fd40bf91c087b5bfc8fe3089cc2159e2d6cfc5795c9178048719e272526`。
- 詳細データ `data_dictionary.md` `06a8d42bb9322eec47b064390eeffe507892fa693218bc0f28e8eb72a319a9e5`。
- 詳細データ `data_inventory.csv` `fab248b7d88593546fc82457ed3d333e7010a0923475f766a2f0a3d79b601379`。
- 詳細データ `delivery_metrics.csv` `debedd1d95f8dba5708bb8141de731b3573b8589c01f4c47985e5c02087eec33`。
- 詳細データ `driver_metrics.csv` `943ee41e9be923efb7f9eb33ab2f8e6b206d3ed17211d9eb32f39f2d779091c8`。
- 詳細データ `resource_measurement_gaps.csv` `f8679ed0e2fbb7dc31c548000af8433210bebac5e28c83545105e5d1f7f57865`。
- 詳細データ `trial_metrics.csv` `369d2215718885c276f0c45e23fde1d27c57aa2fe918d45a12f87c708b56e744`。
- 詳細データ `trip_metrics.csv` `3b73f14046ec8a8c52aaac86e1a2c0c2778da02b0977399be738bc595a7d6c55`。
- 詳細データ `validation_report.md` `5b1e5f1dd1c323cde35b6036c257d74f15a26ba02a6872001002df828b5148b2`。
- 既存経済性資料 `input_manifest.json` `85ff8dbaafd737a5027fa3448c9eb4deb8ffee09d661df2dad57a6914baae5bf`。
- 既存経済性資料 `economic_parameters.json` `8d68675e0661428a1d4af81f4cb7edee7aaa62809c591dfcc64f3fc7c0a96390`。
- 既存経済性資料 `economic_parameter_sources.csv` `75afcfd4191697d8df8959d854a2f679821385f409974a4b8b86462dc3de94e3`。
- 既存経済性資料 `economic_results_s2.csv` `bac2c1672bb2f9c118dcd0025291fc6b298f30a236eeaf2dc67e2f78af9afb76`。
- 既存経済性資料 `cost_trial_references_s2.csv` `10f08b839660bbbcf1696937c27976d7ced3607cfe5241a993a635c4fbdb38d6`。
