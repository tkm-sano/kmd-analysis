# データ辞書

CSVの分数は十進値と厳密な有理数列 `*_exact` を併記。費用・便益は円。NPVは対象期間の増分額、年間純便益は期首投資を除く年間値。差は表2・4と業務比較の一部がQ−OR。削減・便益はOR−Qを正。空欄は未取得、未定義又は適用外。条件付きゼロは明示する。

| ファイル | 主な定義・単位 |
|---|---|
| assumptions / table01 | 採用根拠、資料年・参照日、通貨・税、適用条件。 |
| table02_system_costs | 方式別絶対額と増減。scopeで現行のT000、公開料金の形式換算、将来の未知変数、基準部分評価を識別。 |
| table03_operational_benefits | OR−Qのモデル支払対象人時、労働・走行電力費用の円／日、企業便益、所得のQ−OR。給与維持ケースの金額0は給与差。 |
| table04_cost_benefit_comparison | 方式別部分小計と増分NPV。所得維持ケースでは実給与の絶対額が不明で、共通給与部分を絶対小計から外す。 |
| table05_economic_thresholds | 評価点q=0・Δc=0での増分NPV、q_max、ΔI_max、必要Bと必要純労務費削減換算時間。 |
| table06_stakeholder_economic_interests | 経営のNPV、配送員への時間・条件付き所得と配送サービス指標、責任の帰属。 |
| classical_reception_reference | 枝別・外側採択平均、配送業務の比較、T000受付区間のCPU、独立システム費は空欄。各枝の最初の受付評価群で正式採択規則に従った最後の暫定案を採る。該当更新なしはB。外側の補足採択はW最小、同値は小さい枝ID。 |
| classical_reception_trial_replays / branch_archive | 元試行と各枝, 候補番号, 保存受付, 物理ハッシュ。経路はBを固定して凍結評価器を利用。再評価に0回の量子回路評価。T000のCPUは保存された探索区間で再評価実行の計時は対象外。 |
| quantum_charge_inputs / public_qpu_references | 方式Qの正式外側30件の全枝を対象。平均の最適化と最終抽出、shotとタスク単価別。 |
| sensitivity_analysis | 単一因子。毎日1採択を固定。qやΔIの参照点はシナリオ。 |
| legacy_benefit_crosscheck | 既存部分評価の再計算と今回の時間境界で置き換えた場合の差。 |
| type1_type3_requirements_inputs / data_gaps | 観測された要求水準の入力と未確定の実地条件。 |
