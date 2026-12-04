# 出典台帳

正式系列、保存日時、原記録と生成スクリプトのSHA-256は [マニフェスト](analysis_manifest.json)。工程4で使用した料金の公表年・参照日・通貨・税・掲載箇所は同工程の [出典台帳](../or_v1_q_v7_economics_20261204/sources.md) に揃う。以下は2026年12月4日に再照合した主要資料。

| 項目 | 照合結果と適用範囲 | 出典 |
|---|---|---|
| 賃金 | 2025年賃金構造基本統計調査の加工値。全国・一般労働者1,893円／人時。残業代・賞与を含む職業分類の参考値。 | [厚生労働省 job tag](https://shigoto.mhlw.go.jp/Occupation/Detail?occupationId=483) |
| 事業者の労働費用 | 就労条件総合調査・第16表、「運輸業，郵便業」月額378,498円／現金給与312,044円。賃金参照値に比率を乗じると2,296.14円／人時。母集団が異なる参考換算。 | [厚生労働省 令和3年就労条件総合調査](https://www.mhlw.go.jp/toukei/itiran/roudou/jikan/syurou/21/dl/gaiyou03.pdf#page=1) |
| 開発単価 | p.21図表2-8-1の回帰係数127.14万円／人月。税の統一は未確認。開発4・6人月は分析上の設定。 | [JUAS 2025年版](https://juas.or.jp/cms/media/2025/03/25swm.pdf#page=21) |
| 保守費 | 図表H 2-80、稼働後の狭義保守の5年平均7.8%。追加開発平均12.0%は別。一定の率を各年に用いる分析上の設定。 | [JUAS ソフトウェアメトリックス調査2020](https://juas.or.jp/cms/media/2020/05/20swm.pdf) |
| 距離比例電力費 | 電費127 Wh/km、法人関東スタンダードL第3段階40.54円／kWh、低圧12月−4.65円、2026年度賦課金4.18円。参照月・税抜の計算は0.127×(40.54−4.65＋4.18)÷1.10。 | [車両の主要諸元](https://www.mitsubishi-motors.co.jp/lineup/minicab_ev/spec/spe_02.html)・[法人電力料金](https://www.tepco.co.jp/jiyuuka/sp/service-corporate/kanto/standard/index-j.html)・[12月分燃料費調整](https://www.tepco.co.jp/ep/notice/pressrelease/2026/pdf/261029j0202.pdf#page=1)・[賦課金](https://www.meti.go.jp/press/2025/03/20260319004/20260319004.html) |
| クラウド・QPU課金 | 割当・請求境界、回路評価とタスク、shot、時間・予約は別。公開額面は形式換算用。実構成・実費と将来の価格は未確定。 | [Fargate](https://aws.amazon.com/jp/fargate/pricing/)・[Braket](https://aws.amazon.com/braket/pricing/)・[Program sets](https://docs.aws.amazon.com/braket/latest/developerguide/braket-batching-tasks.html)・[IBM Quantum](https://www.ibm.com/quantum/products) |
| 研究の定義 | 正式RQは規模ごとのDとWを評価対象とする。論文の第1章・第3章を読取専用で照合。 | [章1](https://github.com/tkm-sano/kmd-thesis/blob/5619c145b0fed9d91f693e2b16047f9ebf29fce6/1-intro-jp.tex#L24-L34)・[章3](https://github.com/tkm-sano/kmd-thesis/blob/5619c145b0fed9d91f693e2b16047f9ebf29fce6/3-relatedworks-jp.tex#L146-L188)・[第3章の本研究の位置付け](https://github.com/tkm-sano/kmd-thesis/blob/5619c145b0fed9d91f693e2b16047f9ebf29fce6/3-relatedworks-jp.tex#L316-L318) |
| 現行稿の旧系列 | 既存の図表生成記録はOR-v1とQ-v1を対応付ける。現行稿の記載値と一致する古い比較を確認。 | [既存図表の検証記録](../../thesis_results_and_economics/experiment_v1/verification_v1.json)・[現行章6](https://github.com/tkm-sano/kmd-thesis/blob/5619c145b0fed9d91f693e2b16047f9ebf29fce6/6-results-jp.tex#L23-L276) |

指定名 `economic_evaluation_additional_research_20261202.md` は工程4で同定できなかった。保存版の公開情報台帳、工程4の確認済み出典および上の一次資料から来歴を確認した。 [保存台帳](../../thesis_discussion_economics_20261202_or_v1_q_v7/inputs/notion_public_sources.md)・[Notion台帳](https://app.notion.com/p/fda152f42ce18209bb6681d91232d1ac)
