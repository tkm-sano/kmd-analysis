# 情報源

## 既存台帳・実験系列

- 正式OR-v1のC_Idual、正式Q-v7のD_quantum_common_reception_p2_v7、両方式の検証済み配送業務詳細、工程2のT000、工程3の分析と検証を使用した。計画と採択受領書のハッシュ、数学的集計の入力を分析マニフェストに記録した。 [工程3報告](../or_v1_q_v7_resource_quality_20261204/REPORT.md) · [工程2報告](../or_v15_q_v75_resource_pilot_20261203/REPORT.md) · [分析マニフェスト](analysis_manifest.json)
- 2026年12月2日付の公開情報台帳はNotion原本と既存評価に保存された `inputs/notion_public_sources.md` を確認。 `economic_evaluation_additional_research_20261202.md` は同名ファイル及び独立ページを確認できなかった。追加費用の根拠は確認済み台帳に加え、下記一次資料を使用した。 [既存OR-v1/Q-v7評価](../../thesis_discussion_economics_20261202_or_v1_q_v7/REPORT.md) · [価格・出典の保存台帳](../../thesis_discussion_economics_20261202_or_v1_q_v7/economic_parameter_sources.csv) · [Notion公開資料台帳](https://app.notion.com/p/fda152f42ce18209bb6681d91232d1ac)
- 既存OR-v2・旧QAOAの経済性資料は比較系列から除外。既存の関係主体評価におけるS2の給与、拘束と希望時間帯に関する条件を引き継いだ。 [関係主体分析](../or_v1_q_v7_stakeholder_analysis_20261203/REPORT.md)

## 開発費・保守費・既製サービス

| 資料 | 年・参照日 | 使用箇所・税と通貨 |
|---|---|---|
| JUAS ソフトウェア・メトリクス調査2025 ガイドブック | 2025、2026-12-04確認 | p.21 図表2-8-1、195件の工数と総費用の回帰係数127.14万円／人月。税区分の統一化は未確認。4/6人月は分析上の仮定。 [原資料](https://juas.or.jp/cms/media/2025/03/25swm.pdf#page=21) |
| JUAS ソフトウェアメトリックス調査2020 | 2020、2026-12-04確認 | 図表H 2-80、自社開発の稼働後5年の狭義保守年平均7.8%。追加開発年平均12.0%は別項目で費用へ未算入。掲載比率を3年間一定と仮定。 [原資料](https://juas.or.jp/cms/media/2020/05/20swm.pdf) |
| LYNA 自動配車クラウド | 2026-12-04確認 | 月額60,000円から、拠点・台数・利用者の見積り。提供ページの税込・税抜と対象構成の見積りは別途確認。独自開発費に加算しない。 [公式](https://lynacloud.net/) |
| Loogia 配車作成 | 2026-12-04確認 | 月額は導入規模別の個別見積り。方式と内部実装・課金範囲は異なる。 [公式](https://loogia.jp/haisya/) |
| OR-Tools、OR-ToolsとOSRMの構築事例 | 2026-12-02保存 | Routing機能と構築構成の例。研究に必要なデータ連携・業務制約・監視の見積りは未取得。 [Google](https://developers.google.com/optimization/routing) · [構築者の公開資料](https://zenn.dev/genda_jp/articles/2026-08-27-ortools-osrm-vrp-on-aws) |

## 古典計算・量子実機を用いた計算の料金参照

| 資料 | 年・参照日 | 使用箇所・税と通貨 |
|---|---|---|
| AWS Fargate公式料金・東京構成例 | 2026-12-02保存、12-04確認 | 東京Linux例の公開額面0.05056 USD／vCPU時、0.00553 USD／割当GiB時。Linuxのイメージ取得開始〜終了、秒単位切上げ・最短60秒。ログ・転送等別、税と手数料の追加なし。 [料金](https://aws.amazon.com/jp/fargate/pricing/) · [東京の公式試算例](https://aws.amazon.com/jp/cdp/ec-container/) |
| Amazon Braket公式料金 | 2026-12-02保存、12-04確認 | 公開額面USD。Cepheus、Emeraldとも0.30／タスク、0.000425／0.00160 USD／shot。予約は4,100／4,000 USD／時。課税・請求額は未取得。 [料金](https://aws.amazon.com/braket/pricing/) · [クォータ](https://docs.aws.amazon.com/braket/latest/developerguide/braket-quotas.html) |
| Amazon Braket Program sets | 2026-12-04確認 | 対応タスクではプログラム／パラメータセットをまとめられる。別構成のタスク並行投入と費用単位を区別。適応的なCOBYLAは前の測定を参照するため実課金件数を固定できない。 [公式仕様](https://docs.aws.amazon.com/braket/latest/developerguide/braket-batching-tasks.html) |
| IBM Quantum製品と使用量 | 2026-12-02保存、12-04確認 | Pay-As-You-Goの公開開始価格96 USD／分、秒単位。Job、Batch、Sessionで使用量境界が異なる。S2実機課金秒は未取得。 [料金](https://www.ibm.com/quantum/products) · [使用量](https://quantum.cloud.ibm.com/docs/en/ibm-quantum-compute/estimate-job-run-time) |
| 日本銀行 外国為替市況 | 2026-12-01 17:00 JST | 159.75〜159.77円／USDの中値159.76。為替手数料・実決済は含めない。 [原資料](https://www.boj.or.jp/statistics/market/forex/fxdaily/fxlist/fx261201.pdf#page=1) |

## 労働費用・車両運行費

| 資料 | 年・参照日 | 使用箇所・税と通貨 |
|---|---|---|
| 厚生労働省 job tag 宅配便配達員 | 2025年賃金構造基本統計調査、2026-12-02保存 | 一般労働者の時間当たり賃金1,893円、残業代・賞与を含む統計参照。実際の時間給・追加残業割増は別。 [原資料](https://shigoto.mhlw.go.jp/Occupation/Detail?occupationId=483) |
| 厚生労働省 就労条件総合調査 | 令和3年調査、2026-12-02保存 | 第16表、運輸業・郵便業の労働費用378,498円と現金給与312,044円／月。job tagと異なる母集団による参考換算。 [原資料](https://www.mhlw.go.jp/toukei/itiran/roudou/jikan/syurou/21/dl/gaiyou03.pdf#page=1) |
| 三菱自動車 ミニキャブEV | 2026年仕様、2026-12-02保存、12-04諸元確認 | 20kWhのWLTC 127 Wh/km。車両価格はグレード・契約・表示時点で異なる。調達額は基準の計画比較に未算入。 [主要諸元](https://www.mitsubishi-motors.co.jp/lineup/minicab_ev/spec/spe_02.html) · [グレード比較](https://www.mitsubishi-motors.co.jp/lineup/minicab_ev/grade/) |
| 東京電力・経済産業省 | 2026年11月以降／2026年12月分／2026年度、12-02保存 | 法人関東スタンダードL第3段階40.54円と燃料調整−4.65円、賦課金4.18円／kWhを用いた参照月。電力費は1.10で除した税抜の円。 [法人料金](https://www.tepco.co.jp/jiyuuka/sp/service-corporate/kanto/standard/index-j.html) · [調整単価](https://www.tepco.co.jp/ep/private/fuelcost2/newlist/index-j.html) · [賦課金](https://www.meti.go.jp/press/2025/03/20260319004/20260319004.html) |
