# データ辞書

## 共通の識別・時刻

- `method, scale, trial_id, plan_sha256` が正式採択計画の結合キー。番号は系列内だけで使う。`problem_hash, od_hash` は凍結問題と有向ODの識別子。対象メソッドの内部ID、元計画・受領書のパスとSHA-256はマニフェストと試行表に収録した。
- 時刻の `_s` は当日00:00起点の整数秒。時間差・作業時間の `_s` は秒。原時刻と正式記録の距離は丸めずに保存した。`_exact` は `整数` または `分子/分母`。距離は km、資源表の `waiting_min_exact` は分、比率は0〜1。CPUの `_s` は積算CPU秒。`peak_rss_mib` は MiB。
- CSVはUTF-8。空欄は未定義、未保存、適用外のいずれか。区別は表と行種別の定義を参照。フラグは1/0。配完判定は固定計画上の予測。

## 配送員、配送便、配送先

- `driver_metrics` は試行×全配置車両。1車両を1モデル配送員とする。未稼働車両の件数・距離・稼働作業量は0、受付・休憩・最終配送・帰着・業務終了・拘束および受付前とその他の時間は空欄。
- `trip_metrics` は車両と便番号の組が試行内で一意。距離は凍結ODの距離の厳密和。運転は出庫から最初の配送先、配送先間、最終配送先から拠点までの各有向OD区間秒を区間ごとに切り上げて合計した値。荷待ちは受付から積込開始、積込は開始から終了、サービスは作業開始から終了の和。便内休憩は当該便に割り当てられたもの。
- `activity_s` は運転、積込、配送先サービス、荷待ちの和。拘束の終端 `business_end_s` は最終帰着と休憩終了の遅い方。第1便受付起点の拘束は活動＋休憩＋その他。8:00起点はさらに受付前を含む。その他時間は帰着後に拠点休憩を取る配送員について、帰着から休憩開始まで。受付前とその他はモデル上の経過時間。
- `delivery_metrics` は試行×凍結配送先ID。訪問順は便ごとに1始まり、積載個数は入力需要を結合した。配送完了は `service_end_s`。到着時に休憩を取れば当該配送先の作業開始を繰り下げ、作業終了後の休憩では当該配送先の完了時刻を保持する。
- Q-v7の配完比較は規模別のOR-v1共通物理計画と同じ `stop_id` を照合。照合に使った代表記録は、規模内の物理ハッシュ・全配送先完了時刻が一致したOR-v1の最小試行番号。Qの各訪問行に参照ID・計画SHA・参照時刻を保存。`delta_complete_s` はQ−OR。負が `early`、正が `late`、0が `equal`。試行の割合は照合した配送先数を分母とする。OR側の差分列は空欄。

## 拠点とイベント

- `berth_metrics` は試行×全配置バース。8:00〜20:00の43,200秒をバース1基の分母とし、未使用でも1行を持つ。試行利用率は占有秒の総和÷全配置バースの利用可能秒。占有区間は `activity_events` の `loading` 行（`berth_id, start_s, end_s`）で特定する。
- `activity_events` のすべての区間は `[start_s, end_s)`。0秒の区間は出力しない。車両の時系列は `pre_reception`、`berth_wait`、`loading`、`driving`、`delivery_service`、`break`、`other_after_return`。待機行のバースIDは後に割り当てられた設備。待機中の占有を表さない。`driving` の復路は配送先IDと訪問順の欄が空欄で、区間の両端IDに記録する。
- `facility_state` は8:00〜20:00の各区間の `concurrent_berth_count` と `waiting_vehicle_count`。イベントが同時刻なら増減を合算し、その時刻から次の時刻までの状態を記録する。区間には件数0の時間も含む。最大値と、最終積込終了・最終配送完了・最終帰着・全稼働車両の業務終了は試行表に格納した。

## 試行と集計階層

- `trial_metrics` の業務量は全稼働便の合計。 `configured_vehicle_count` と `active_vehicle_count` の両方を保存した。
- `active_driver_activity_*` は**その試行内の稼働配送員間**の指標。平均と標本分散は厳密値、最大は整数秒。標本SDは厳密分散の平方根を40有効桁で数値化し、稼働数2未満は空欄。外側試行間のばらつきは、方式・規模ごとに試行単位の値から別に計算する。配送員、配送先、枝、回路評価を外側試行の標本数に加えない。
- OR-v1で `is_or_scale_reference=1` の行が配送先比較に使った代表記録。OR-v1の同じ規模の全30試行を出力して資源や来歴を保存し、比較の参照計画は規模ごとに1件とした。

## 既存の計算資源

各行の `source_path, source_sha256` が観測や候補の出典。主キーの `plan_sha256` は同じ外側試行の採択計画を指す。候補自体のIDは `route_hash` または `candidate_physical_hash`。枝IDは0始まり、反復と候補順序は1始まり。行種別を混ぜてCPU秒・shotsを二重集計しない。

| `record_type` | 定義 |
|---|---|
| `worker`（OR） | Routing＋CP-SATを含む正式ワーカーの計時・CPU・プロセスRSS高水位・Routingカウント |
| `supervisor_attempt`（OR） | 監督処理のwall、親CPUとguard・workerの子CPU、その和、同時サンプルの木RSS最大。 `selected=1` は公開ポインタの採択試行。ワーカーCPUをこの親子和に重ねない |
| `routing_endpoint`（OR） | 保存された終端経路列のRouting距離目的。登録コードと同様、OD区間を0.1 m単位へ丸めた整数目的の変換値。物理完成のDは別行 |
| `cp_stage`／`cp_completed_candidate`（OR） | CP各段階で保存された終端品質とコールバック数・競合数等、および共通物理評価後の候補。採択と固定B保持の判断は完成候補の `selected` |
| `outer_branches`（Q） | 全4枝のCPU和、最長枝wall、割当CPU4件、局所呼出し・回路・shotsの全枝合計。親処理を含む外側wallと区別する |
| `branch`／`branch_phase`（Q） | 枝全体のwall/CPUと枝内最終計画、または距離探索／物理完成の保存wall。枝の `selected` は外側の最終採択枝 |
| `local_quantum_call`（Q） | 局所求解全体のwall/CPU、終了時点でのプロセス寿命高水位RSS、評価実行数・回路数・shots・層数・量子ビット数・最終局所目的値・測定前論理ゲート深さ。深さは保存角度から作成した既存SDK深さ台帳の値を構造ハッシュで照合 |
| `distance_route_candidate`（Q） | 距離段階の候補列と0.1 m整数目的からの距離。選択はその反復内。受付が未定義のためWは空欄 |
| `physical_candidate`（Q） | 後段の受付評価順、呼出し時刻列、可否、可行時のD/Wと採用時点のフラグ。`selected=1` はその評価での暫定最良更新。候補単位のCPUやwallは空欄 |

ORの量子欄は適用外。Qの `local_quantum_call` の回路数は実際のCOBYLA目的評価数＋最終抽出1件。shotsは最適化と最終抽出を別掲。保存済みのシミュレーション量を示す。回路層数 `qaoa_p` と、監査済みの測定前SDK論理ゲート深さを別列にする。 `resource_measurement_gaps.csv` の不足値を推定で補間していない。

## 目録・来歴

`data_inventory.csv` は各データCSVについての行数（全行と互いに分かれた行種別）、元データ、抽出・算出方法、試行キーの欄を記載した。 `experiment_manifest.json` は入力の識別・ハッシュ、実行版、公開ポインタ・受領書・元計画の台帳、出力CSV／辞書／検証レポートのハッシュを含む。

## CSV列一覧

- `trial_metrics.csv` — `method`、`scale`、`trial_id`、`plan_sha256`、`problem_hash`、`od_hash`、`outer_index`、`physical_hash`、`plan_path`、`receipt_path`、`receipt_sha256`、`selected_branch`、`configured_vehicle_count`、`active_vehicle_count`、`active_trip_count`、`delivery_stop_count`、`parcel_count`、`distance_km_exact`、`driving_s`、`loading_s`、`service_s`、`waiting_s`、`activity_s`、`pre_reception_s`、`break_s`、`other_s`、`confinement_from_0800_s`、`confinement_from_reception_s`、`active_driver_activity_mean_s_exact`、`active_driver_activity_max_s`、`active_driver_activity_sample_variance_s2_exact`、`active_driver_activity_sample_sd_s`、`final_loading_end_s`、`final_delivery_complete_s`、`final_return_s`、`final_business_end_s`、`max_waiting_vehicle_count`、`max_concurrent_berth_count`、`configured_berth_count`、`occupied_berth_s`、`available_berth_s`、`berth_utilization_exact`、`model_completed_count`、`is_or_scale_reference`、`reference_trial_id`、`reference_plan_sha256`、`early_count`、`late_count`、`equal_count`、`matched_delivery_count`、`early_share_exact`、`late_share_exact`、`equal_share_exact`
- `driver_metrics.csv` — `method`、`scale`、`trial_id`、`plan_sha256`、`problem_hash`、`od_hash`、`vehicle_id`、`active`、`trip_count`、`delivery_stop_count`、`parcel_count`、`distance_km_exact`、`driving_s`、`loading_s`、`service_s`、`waiting_s`、`activity_s`、`pre_reception_s`、`break_s`、`other_s`、`first_reception_s`、`break_start_s`、`break_end_s`、`break_placement`、`final_delivery_complete_s`、`final_return_s`、`business_end_s`、`confinement_from_0800_s`、`confinement_from_reception_s`
- `trip_metrics.csv` — `method`、`scale`、`trial_id`、`plan_sha256`、`problem_hash`、`od_hash`、`vehicle_id`、`trip_no`、`berth_id`、`reception_s`、`loading_start_s`、`loading_end_s`、`departure_s`、`return_s`、`delivery_stop_count`、`parcel_count`、`distance_km_exact`、`driving_s`、`loading_s`、`service_s`、`waiting_s`、`activity_s`、`in_trip_break_s`
- `delivery_metrics.csv` — `method`、`scale`、`trial_id`、`plan_sha256`、`problem_hash`、`od_hash`、`stop_id`、`vehicle_id`、`trip_no`、`visit_sequence`、`arrival_s`、`service_start_s`、`service_end_s`、`delivery_complete_s`、`parcel_count`、`model_completed`、`reference_trial_id`、`reference_plan_sha256`、`reference_delivery_complete_s`、`delta_complete_s`、`completion_comparison`
- `berth_metrics.csv` — `method`、`scale`、`trial_id`、`plan_sha256`、`problem_hash`、`od_hash`、`berth_id`、`opening_s`、`closing_s`、`occupied_s`、`available_s`、`utilization_exact`、`occupied_interval_count`
- `activity_events.csv` — `method`、`scale`、`trial_id`、`plan_sha256`、`problem_hash`、`od_hash`、`event_type`、`vehicle_id`、`trip_no`、`berth_id`、`stop_id`、`visit_sequence`、`from_location_id`、`to_location_id`、`break_placement`、`start_s`、`end_s`、`duration_s`、`concurrent_berth_count`、`waiting_vehicle_count`
- `computational_resources.csv` — `method`、`scale`、`trial_id`、`plan_sha256`、`problem_hash`、`od_hash`、`record_type`、`scope`、`branch`、`iteration`、`candidate_index`、`selected`、`status`、`origin`、`source_path`、`source_sha256`、`depth_source_path`、`depth_source_sha256`、`wall_s`、`cpu_s`、`parent_cpu_s`、`child_cpu_s`、`cpu_count`、`cpu_ids_json`、`native_threads_per_worker`、`peak_rss_mib`、`memory_scope`、`routing_checks`、`route_pool_size`、`cp_callbacks`、`cp_conflicts`、`cp_internal_branches`、`local_call_count`、`evaluations`、`physical_evaluation_count`、`circuit_executions`、`training_shots`、`final_shots`、`total_shots`、`qaoa_p`、`sdk_qubits`、`sdk_gate_depth_unmeasured`、`sdk_structure_hash`、`route_hash`、`candidate_physical_hash`、`calls_s_json`、`distance_km_exact`、`waiting_min_exact`、`objective_exact_integer`、`local_objective`、`status_detail`
