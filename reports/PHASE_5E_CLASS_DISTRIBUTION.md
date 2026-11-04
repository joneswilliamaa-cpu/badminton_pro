# PHASE 5E - Class distribution (from the unified artifacts)

Generated 2026-09-30T17:43:56.662927+00:00. Counted from `outputs/phase5e/unified_features.npz`; never expected or annotation counts.

| Class | Windows | % | Videos | Matches | Players | Named hitters | Datasets | fps | Events / source minute | Rejected |
|---|---|---|---|---|---|---|---|---|---|---|
| Smash | 426 | 13.4% | 12 | 12 | 9 | 9 | {'BFMD': 426} | {'30.0': 426} | 0.49 | 841 |
| Drop | 213 | 6.7% | 12 | 12 | 9 | 9 | {'BFMD': 213} | {'30.0': 213} | 0.245 | 653 |
| Clear | 249 | 7.8% | 12 | 12 | 9 | 9 | {'BFMD': 249} | {'30.0': 249} | 0.286 | 335 |
| Drive | 256 | 8.0% | 12 | 12 | 9 | 9 | {'BFMD': 256} | {'30.0': 256} | 0.295 | 530 |
| Lift | 756 | 23.7% | 12 | 12 | 9 | 9 | {'BFMD': 756} | {'30.0': 756} | 0.87 | 1209 |
| Net Shot | 942 | 29.6% | 12 | 12 | 9 | 9 | {'BFMD': 942} | {'30.0': 942} | 1.084 | 1746 |
| High Serve | 3 | 0.1% | 3 | 3 | 6 | 0 | {'FineBadminton-20K x ShuttleSet': 3} | {'30.0': 3} | 0.015 | 60 |
| Flick Serve | 28 | 0.9% | 5 | 5 | 7 | 7 | {'BFMD': 28} | {'30.0': 28} | 0.071 | 30 |
| Low Serve | 313 | 9.8% | 30 | 30 | 26 | 0 | {'ShuttleSet': 313} | {'30.0': 235, '25.0': 78} | 0.158 | 807 |

## Cross-class source balance

Dataset composition per class: {'smash': {'BFMD': 426}, 'drop': {'BFMD': 213}, 'clear': {'BFMD': 249}, 'drive': {'BFMD': 256}, 'lift': {'BFMD': 756}, 'net_shot': {'BFMD': 942}, 'high_serve': {'FineBadminton-20K x ShuttleSet': 3}, 'flick_serve': {'BFMD': 28}, 'low_serve': {'ShuttleSet': 313}}. Classes drawn from one dataset only: {'smash': 'BFMD', 'drop': 'BFMD', 'clear': 'BFMD', 'drive': 'BFMD', 'lift': 'BFMD', 'net_shot': 'BFMD', 'high_serve': 'FineBadminton-20K x ShuttleSet', 'flick_serve': 'BFMD', 'low_serve': 'ShuttleSet'}. Class aligned with dataset: **True**.

### Smash

| Measure | Value |
|---|---|
| windows | 426 |
| origins | {'phase5e_bfmd_rebuild': 426} |
| resolution | {'1280x720': 426} |
| rejection reasons | {'CONTACT_UNCERTAIN': 774, 'PLAYER_SELECTION_UNCERTAIN': 57, 'MISSING_SHUTTLE': 7, 'MISSING_COURT': 2, 'CAMERA_CUT': 1} |
| events per video / match | {'KAPAL-API-Indonesia-Open-2025-Anders-Antonsen-DEN-3-vs.-Chou-Tien-Chen-TPE-6-F': 60, 'KAPAL-API-Indonesia-Open-2025-Chou-Tien-Chen-TPE-6-vs.-Kunlavut-Vitidsarn-THA-2-SF': 74, 'PETRONAS-Malaysia-Open-2025-Kodai-Naraok-JPN-8-vs.-Anders-Antonsen-DEN-2-SF': 47, 'PETRONAS-Malaysia-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Anders-Antonsen-DEN-2-F': 17, 'PETRONAS-Malaysia-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Li-Shi-Feng-CHN-7-SF': 53, 'VICTOR-China-Open-2025-Chou-Tien-Chen-TPE-6-vs.-Shi-Yu-Qi-CHN-3-SF': 34, 'YONEX-All-England-Open-2025-Lee-Chia-Hao-TPE-vs.-Alex-Lanier-FRA-SF': 11, 'YONEX-All-England-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Lee-Chia-Hao-TPE-F': 12, 'KAPAL-API-Indonesia-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Anders-Antonsen-DEN-3-SF': 76, 'VICTOR-China-Open-2025-Shi-Yu-Qi-CHN-3-vs.-Wang-Zheng-Xing-CHN-F': 7, 'VICTOR-China-Open-2025-Wang-Zheng-Xing-CHN-vs.-Anders-Antonsen-DEN-2-SF': 19, 'YONEX-All-England-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Li-Shi-Feng-CHN-6-SF': 16} |
| events per named hitter | {'chen chou tien': 84, 'anders antonsen': 116, 'kunlavut vitidsarn': 31, 'kodai naraok': 25, 'qi shi yu': 112, 'feng li shi': 28, 'alex lanier': 6, 'chia hao lee': 9, 'wang xing zheng': 15} |
| feature evidence | {'windows': 426, 'pose_visibility_mean': 0.8537, 'pose_visibility_when_player_present': 0.8537, 'pose_x_rel_mean': 0.4873, 'pose_y_rel_mean': 0.3611, 'player_present_rate': 1.0, 'opponent_present_rate': 0.9918, 'shuttle_present_rate': 0.8801, 'court_valid_rate': 1.0, 'zero_value_fraction': 0.036, 'player_bbox_h_norm_mean': 0.2163} |

### Drop

| Measure | Value |
|---|---|
| windows | 213 |
| origins | {'phase5e_bfmd_rebuild': 213} |
| resolution | {'1280x720': 213} |
| rejection reasons | {'CONTACT_UNCERTAIN': 642, 'PLAYER_SELECTION_UNCERTAIN': 8, 'CAMERA_CUT': 1, 'MISSING_COURT': 2} |
| events per video / match | {'KAPAL-API-Indonesia-Open-2025-Anders-Antonsen-DEN-3-vs.-Chou-Tien-Chen-TPE-6-F': 24, 'KAPAL-API-Indonesia-Open-2025-Chou-Tien-Chen-TPE-6-vs.-Kunlavut-Vitidsarn-THA-2-SF': 20, 'PETRONAS-Malaysia-Open-2025-Kodai-Naraok-JPN-8-vs.-Anders-Antonsen-DEN-2-SF': 46, 'PETRONAS-Malaysia-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Anders-Antonsen-DEN-2-F': 20, 'PETRONAS-Malaysia-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Li-Shi-Feng-CHN-7-SF': 28, 'VICTOR-China-Open-2025-Chou-Tien-Chen-TPE-6-vs.-Shi-Yu-Qi-CHN-3-SF': 5, 'YONEX-All-England-Open-2025-Lee-Chia-Hao-TPE-vs.-Alex-Lanier-FRA-SF': 5, 'YONEX-All-England-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Lee-Chia-Hao-TPE-F': 14, 'KAPAL-API-Indonesia-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Anders-Antonsen-DEN-3-SF': 23, 'VICTOR-China-Open-2025-Shi-Yu-Qi-CHN-3-vs.-Wang-Zheng-Xing-CHN-F': 9, 'VICTOR-China-Open-2025-Wang-Zheng-Xing-CHN-vs.-Anders-Antonsen-DEN-2-SF': 4, 'YONEX-All-England-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Li-Shi-Feng-CHN-6-SF': 15} |
| events per named hitter | {'anders antonsen': 60, 'chen chou tien': 22, 'kunlavut vitidsarn': 8, 'kodai naraok': 26, 'qi shi yu': 66, 'feng li shi': 16, 'chia hao lee': 7, 'alex lanier': 1, 'wang xing zheng': 7} |
| feature evidence | {'windows': 213, 'pose_visibility_mean': 0.8602, 'pose_visibility_when_player_present': 0.8602, 'pose_x_rel_mean': 0.4787, 'pose_y_rel_mean': 0.3622, 'player_present_rate': 1.0, 'opponent_present_rate': 0.9938, 'shuttle_present_rate': 0.8979, 'court_valid_rate': 0.9939, 'zero_value_fraction': 0.0302, 'player_bbox_h_norm_mean': 0.2421} |

### Clear

| Measure | Value |
|---|---|
| windows | 249 |
| origins | {'phase5e_bfmd_rebuild': 249} |
| resolution | {'1280x720': 249} |
| rejection reasons | {'CONTACT_UNCERTAIN': 298, 'MISSING_SHUTTLE': 29, 'PLAYER_SELECTION_UNCERTAIN': 6, 'CAMERA_CUT': 1, 'MISSING_COURT': 1} |
| events per video / match | {'KAPAL-API-Indonesia-Open-2025-Anders-Antonsen-DEN-3-vs.-Chou-Tien-Chen-TPE-6-F': 7, 'KAPAL-API-Indonesia-Open-2025-Chou-Tien-Chen-TPE-6-vs.-Kunlavut-Vitidsarn-THA-2-SF': 15, 'PETRONAS-Malaysia-Open-2025-Kodai-Naraok-JPN-8-vs.-Anders-Antonsen-DEN-2-SF': 96, 'PETRONAS-Malaysia-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Anders-Antonsen-DEN-2-F': 18, 'PETRONAS-Malaysia-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Li-Shi-Feng-CHN-7-SF': 33, 'VICTOR-China-Open-2025-Chou-Tien-Chen-TPE-6-vs.-Shi-Yu-Qi-CHN-3-SF': 8, 'YONEX-All-England-Open-2025-Lee-Chia-Hao-TPE-vs.-Alex-Lanier-FRA-SF': 7, 'YONEX-All-England-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Lee-Chia-Hao-TPE-F': 19, 'KAPAL-API-Indonesia-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Anders-Antonsen-DEN-3-SF': 10, 'VICTOR-China-Open-2025-Shi-Yu-Qi-CHN-3-vs.-Wang-Zheng-Xing-CHN-F': 14, 'VICTOR-China-Open-2025-Wang-Zheng-Xing-CHN-vs.-Anders-Antonsen-DEN-2-SF': 4, 'YONEX-All-England-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Li-Shi-Feng-CHN-6-SF': 18} |
| events per named hitter | {'chen chou tien': 19, 'anders antonsen': 65, 'kunlavut vitidsarn': 8, 'kodai naraok': 51, 'qi shi yu': 56, 'feng li shi': 24, 'alex lanier': 2, 'chia hao lee': 17, 'wang xing zheng': 7} |
| feature evidence | {'windows': 249, 'pose_visibility_mean': 0.8673, 'pose_visibility_when_player_present': 0.8673, 'pose_x_rel_mean': 0.4797, 'pose_y_rel_mean': 0.3633, 'player_present_rate': 1.0, 'opponent_present_rate': 0.9969, 'shuttle_present_rate': 0.8714, 'court_valid_rate': 1.0, 'zero_value_fraction': 0.0322, 'player_bbox_h_norm_mean': 0.2457} |

### Drive

| Measure | Value |
|---|---|
| windows | 256 |
| origins | {'phase5e_bfmd_rebuild': 256} |
| resolution | {'1280x720': 256} |
| rejection reasons | {'CONTACT_UNCERTAIN': 507, 'MISSING_SHUTTLE': 6, 'PLAYER_SELECTION_UNCERTAIN': 8, 'MISSING_COURT': 9} |
| events per video / match | {'KAPAL-API-Indonesia-Open-2025-Anders-Antonsen-DEN-3-vs.-Chou-Tien-Chen-TPE-6-F': 29, 'KAPAL-API-Indonesia-Open-2025-Chou-Tien-Chen-TPE-6-vs.-Kunlavut-Vitidsarn-THA-2-SF': 29, 'PETRONAS-Malaysia-Open-2025-Kodai-Naraok-JPN-8-vs.-Anders-Antonsen-DEN-2-SF': 26, 'PETRONAS-Malaysia-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Anders-Antonsen-DEN-2-F': 9, 'PETRONAS-Malaysia-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Li-Shi-Feng-CHN-7-SF': 26, 'VICTOR-China-Open-2025-Chou-Tien-Chen-TPE-6-vs.-Shi-Yu-Qi-CHN-3-SF': 6, 'YONEX-All-England-Open-2025-Lee-Chia-Hao-TPE-vs.-Alex-Lanier-FRA-SF': 23, 'YONEX-All-England-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Lee-Chia-Hao-TPE-F': 24, 'KAPAL-API-Indonesia-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Anders-Antonsen-DEN-3-SF': 40, 'VICTOR-China-Open-2025-Shi-Yu-Qi-CHN-3-vs.-Wang-Zheng-Xing-CHN-F': 15, 'VICTOR-China-Open-2025-Wang-Zheng-Xing-CHN-vs.-Anders-Antonsen-DEN-2-SF': 7, 'YONEX-All-England-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Li-Shi-Feng-CHN-6-SF': 22} |
| events per named hitter | {'anders antonsen': 60, 'chen chou tien': 35, 'kunlavut vitidsarn': 16, 'kodai naraok': 10, 'qi shi yu': 57, 'feng li shi': 30, 'chia hao lee': 28, 'alex lanier': 8, 'wang xing zheng': 12} |
| feature evidence | {'windows': 256, 'pose_visibility_mean': 0.8581, 'pose_visibility_when_player_present': 0.8581, 'pose_x_rel_mean': 0.4834, 'pose_y_rel_mean': 0.3745, 'player_present_rate': 1.0, 'opponent_present_rate': 0.9966, 'shuttle_present_rate': 0.8332, 'court_valid_rate': 0.9938, 'zero_value_fraction': 0.0397, 'player_bbox_h_norm_mean': 0.234} |

### Lift

| Measure | Value |
|---|---|
| windows | 756 |
| origins | {'phase5e_bfmd_rebuild': 756} |
| resolution | {'1280x720': 756} |
| rejection reasons | {'CONTACT_UNCERTAIN': 1148, 'PLAYER_SELECTION_UNCERTAIN': 43, 'MISSING_SHUTTLE': 6, 'CAMERA_CUT': 2, 'MISSING_COURT': 10} |
| events per video / match | {'KAPAL-API-Indonesia-Open-2025-Anders-Antonsen-DEN-3-vs.-Chou-Tien-Chen-TPE-6-F': 78, 'KAPAL-API-Indonesia-Open-2025-Chou-Tien-Chen-TPE-6-vs.-Kunlavut-Vitidsarn-THA-2-SF': 79, 'PETRONAS-Malaysia-Open-2025-Kodai-Naraok-JPN-8-vs.-Anders-Antonsen-DEN-2-SF': 128, 'PETRONAS-Malaysia-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Anders-Antonsen-DEN-2-F': 73, 'PETRONAS-Malaysia-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Li-Shi-Feng-CHN-7-SF': 111, 'VICTOR-China-Open-2025-Chou-Tien-Chen-TPE-6-vs.-Shi-Yu-Qi-CHN-3-SF': 11, 'YONEX-All-England-Open-2025-Lee-Chia-Hao-TPE-vs.-Alex-Lanier-FRA-SF': 25, 'YONEX-All-England-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Lee-Chia-Hao-TPE-F': 54, 'KAPAL-API-Indonesia-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Anders-Antonsen-DEN-3-SF': 88, 'VICTOR-China-Open-2025-Shi-Yu-Qi-CHN-3-vs.-Wang-Zheng-Xing-CHN-F': 32, 'VICTOR-China-Open-2025-Wang-Zheng-Xing-CHN-vs.-Anders-Antonsen-DEN-2-SF': 5, 'YONEX-All-England-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Li-Shi-Feng-CHN-6-SF': 72} |
| events per named hitter | {'chen chou tien': 68, 'anders antonsen': 193, 'kunlavut vitidsarn': 51, 'kodai naraok': 47, 'qi shi yu': 222, 'feng li shi': 105, 'alex lanier': 12, 'chia hao lee': 37, 'wang xing zheng': 21} |
| feature evidence | {'windows': 756, 'pose_visibility_mean': 0.861, 'pose_visibility_when_player_present': 0.861, 'pose_x_rel_mean': 0.4789, 'pose_y_rel_mean': 0.3674, 'player_present_rate': 1.0, 'opponent_present_rate': 0.9815, 'shuttle_present_rate': 0.8377, 'court_valid_rate': 0.9977, 'zero_value_fraction': 0.042, 'player_bbox_h_norm_mean': 0.2149} |

### Net Shot

| Measure | Value |
|---|---|
| windows | 942 |
| origins | {'phase5e_bfmd_rebuild': 942} |
| resolution | {'1280x720': 942} |
| rejection reasons | {'CONTACT_UNCERTAIN': 1678, 'MISSING_SHUTTLE': 7, 'PLAYER_SELECTION_UNCERTAIN': 39, 'CAMERA_CUT': 14, 'MISSING_COURT': 8} |
| events per video / match | {'KAPAL-API-Indonesia-Open-2025-Anders-Antonsen-DEN-3-vs.-Chou-Tien-Chen-TPE-6-F': 104, 'KAPAL-API-Indonesia-Open-2025-Chou-Tien-Chen-TPE-6-vs.-Kunlavut-Vitidsarn-THA-2-SF': 110, 'PETRONAS-Malaysia-Open-2025-Kodai-Naraok-JPN-8-vs.-Anders-Antonsen-DEN-2-SF': 84, 'PETRONAS-Malaysia-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Anders-Antonsen-DEN-2-F': 72, 'PETRONAS-Malaysia-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Li-Shi-Feng-CHN-7-SF': 112, 'VICTOR-China-Open-2025-Chou-Tien-Chen-TPE-6-vs.-Shi-Yu-Qi-CHN-3-SF': 26, 'YONEX-All-England-Open-2025-Lee-Chia-Hao-TPE-vs.-Alex-Lanier-FRA-SF': 55, 'YONEX-All-England-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Lee-Chia-Hao-TPE-F': 55, 'KAPAL-API-Indonesia-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Anders-Antonsen-DEN-3-SF': 113, 'VICTOR-China-Open-2025-Shi-Yu-Qi-CHN-3-vs.-Wang-Zheng-Xing-CHN-F': 88, 'VICTOR-China-Open-2025-Wang-Zheng-Xing-CHN-vs.-Anders-Antonsen-DEN-2-SF': 29, 'YONEX-All-England-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Li-Shi-Feng-CHN-6-SF': 94} |
| events per named hitter | {'anders antonsen': 197, 'chen chou tien': 132, 'kunlavut vitidsarn': 41, 'kodai naraok': 50, 'qi shi yu': 248, 'feng li shi': 114, 'chia hao lee': 60, 'alex lanier': 27, 'wang xing zheng': 73} |
| feature evidence | {'windows': 942, 'pose_visibility_mean': 0.8526, 'pose_visibility_when_player_present': 0.8526, 'pose_x_rel_mean': 0.4813, 'pose_y_rel_mean': 0.3628, 'player_present_rate': 1.0, 'opponent_present_rate': 0.9811, 'shuttle_present_rate': 0.8818, 'court_valid_rate': 0.9938, 'zero_value_fraction': 0.0337, 'player_bbox_h_norm_mean': 0.2287} |

### High Serve

| Measure | Value |
|---|---|
| windows | 3 |
| origins | {'phase5b_high_serve': 3} |
| resolution | {'1280x720': 3} |
| rejection reasons | {'CONTACT_UNCERTAIN': 57, 'CAMERA_CUT': 3} |
| events per video / match | {'An_Se_Young_Pornpawee_Chochuwong_TOYOTA_THAILAND_OPEN_2021_QuarterFinals': 1, 'Anders_Antonsen_Sameer_Verma_TOYOTA_THAILAND_OPEN_2021_QuarterFinals': 1, 'Carolina_Marin_Supanida_Katethong_YONEX_Thailand_Open_2021_QuarterFinals': 1} |
| events per named hitter | - (not named in source) |
| feature evidence | {'windows': 3, 'pose_visibility_mean': 0.8769, 'pose_visibility_when_player_present': 0.8769, 'pose_x_rel_mean': 0.4831, 'pose_y_rel_mean': 0.3557, 'player_present_rate': 1.0, 'opponent_present_rate': 1.0, 'shuttle_present_rate': 0.6989, 'court_valid_rate': 1.0, 'zero_value_fraction': 0.0745, 'player_bbox_h_norm_mean': 0.2235} |

### Flick Serve

| Measure | Value |
|---|---|
| windows | 28 |
| origins | {'phase5e_bfmd_rebuild': 28} |
| resolution | {'1280x720': 28} |
| rejection reasons | {'CONTACT_UNCERTAIN': 23, 'CAMERA_CUT': 3, 'PLAYER_SELECTION_UNCERTAIN': 4} |
| events per video / match | {'KAPAL-API-Indonesia-Open-2025-Anders-Antonsen-DEN-3-vs.-Chou-Tien-Chen-TPE-6-F': 2, 'PETRONAS-Malaysia-Open-2025-Kodai-Naraok-JPN-8-vs.-Anders-Antonsen-DEN-2-SF': 14, 'YONEX-All-England-Open-2025-Lee-Chia-Hao-TPE-vs.-Alex-Lanier-FRA-SF': 8, 'YONEX-All-England-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Lee-Chia-Hao-TPE-F': 1, 'YONEX-All-England-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Li-Shi-Feng-CHN-6-SF': 3} |
| events per named hitter | {'chen chou tien': 2, 'anders antonsen': 9, 'kodai naraok': 5, 'alex lanier': 4, 'chia hao lee': 5, 'qi shi yu': 2, 'feng li shi': 1} |
| feature evidence | {'windows': 28, 'pose_visibility_mean': 0.9091, 'pose_visibility_when_player_present': 0.9091, 'pose_x_rel_mean': 0.4814, 'pose_y_rel_mean': 0.3634, 'player_present_rate': 1.0, 'opponent_present_rate': 0.9343, 'shuttle_present_rate': 0.5553, 'court_valid_rate': 1.0, 'zero_value_fraction': 0.0894, 'player_bbox_h_norm_mean': 0.2426} |

### Low Serve

| Measure | Value |
|---|---|
| windows | 313 |
| origins | {'phase5c_low_serve': 313} |
| resolution | {'1280x720': 313} |
| rejection reasons | {'CONTACT_UNCERTAIN': 742, 'CAMERA_CUT': 46, 'PLAYER_SELECTION_UNCERTAIN': 8, 'MISSING_PLAYER': 5, 'MISSING_SHUTTLE': 6} |
| events per video / match | {'An_Se_Young_Pornpawee_Chochuwong_TOYOTA_THAILAND_OPEN_2021_QuarterFinals': 11, 'An_Se_Young_Ratchanok_Intanon_YONEX_Thailand_Open_2021_QuarterFinals': 5, 'Anders_ANTONSEN_Jonatan_CHRISTIE Indonesia_Masters_2020_QuarterFinals': 36, 'Anders_Antonsen_Sameer_Verma_TOYOTA_THAILAND_OPEN_2021_QuarterFinals': 9, 'Anders_Antonsen_Viktor_Axelsen_HSBC_BWF_WORLD_TOUR_FINALS_2020_Finals': 5, 'Anthony_Sinisuka_GINTING_Anders_ANTONSEN_Indonesia_Masters_2020_Final': 12, 'Anthony_Sinisuka_GINTING_Viktor_AXELSEN _Indonesia_Masters_2020_SemiFinals': 2, 'Anthony_Sinisuka_Ginting_Lee_Zii_Jia_HSBC_BWF_WORLD_TOUR_FINALS_2020_QuarterFinals': 22, 'Anthony_Sinisuka_Ginting_Rasmus_Gemke_YONEX_Thailand_Open_2021_QuarterFinals': 11, 'CHEN_Long_CHOU_Tien_Chen_World_Tour_Finals_Group_Stage': 1, 'CHOU_Tien_Chen_Jonatan_CHRISTIE_Indonesia_Open_2019_Quarter-finals': 2, 'Carolina_Marin_An_Se_Young_HSBC_BWF_WORLD_TOUR_FINALS_2020_QuarterFinals': 3, 'Carolina_Marin_An_Se_Young_TOYOTA_THAILAND_OPEN_2021_SemiFinals': 6, 'Carolina_Marin_Neslihan_Yigit_TOYOTA_THAILAND_OPEN_2021_QuarterFinals': 23, 'Carolina_Marin_Pornpawee_Chochuwong_HSBC_BWF_WORLD_TOUR_FINALS_2020_SemiFinals': 10, 'Carolina_Marin_Supanida_Katethong_YONEX_Thailand_Open_2021_QuarterFinals': 17, 'Evgeniya_Kosetskaya_Michelle_Li_HSBC_BWF_WORLD_TOUR_FINALS_2020_QuarterFinals': 7, 'Hans-Kristian_Solberg_Vittinghus_Anders_Antonsen_TOYOTA_THAILAND_OPEN_2021_SemiFinals': 6, 'Kento_MOMOTA_CHOU_Tien_Chen_Denmark_Open_2018_Finals': 7, 'Kento_MOMOTA_CHOU_Tien_Chen_Fuzhou_Open_2019_Finals': 4, 'Mia_Blichfeldt_Busanan_Ongbamrungphan_YONEX_Thailand_Open_2021_QuarterFinals': 7, 'NG_Ka_Long_Angus_Jonatan_CHRISTIE_Malaysia_Masters_2020_QuarterFinals': 1, 'Ng_Ka_Long_Angus_Kidambi_Srikanth_HSBC_BWF_WORLD_TOUR_FINALS_2020_QuarterFinals': 29, 'Ng_Ka_Long_Angus_Lee_Cheuk_Yiu_YONEX_Thailand_Open_2021_QuarterFinals': 10, 'Pusarla_V._Sindhu_Pornpawee_Chochuwong_HSBC_BWF_WORLD_TOUR_FINALS_2020_QuarterFinals': 2, 'Viktor_AXELSEN_NG_Ka_Long_Angus_Malaysia_Masters_2020_SemiFinals': 13, 'Viktor_Axelsen_Hans-Kristian_Solberg_VIittinghus_TOYOTA_THAILAND_OPEN_2021_Finals': 13, 'Viktor_Axelsen_Jonatan_Christie_YONEX_Thailand_Open_2021_QuarterFinals': 12, 'Viktor_Axelsen_Liew_Daren_TOYOTA_THAILAND_OPEN_2021_QuarterFinals': 16, 'Viktor_Axelsen_Ng_Ka_Long_Angus_YONEX_Thailand_Open_2021_Finals': 11} |
| events per named hitter | - (not named in source) |
| feature evidence | {'windows': 313, 'pose_visibility_mean': 0.868, 'pose_visibility_when_player_present': 0.8683, 'pose_x_rel_mean': 0.475, 'pose_y_rel_mean': 0.3478, 'player_present_rate': 0.9996, 'opponent_present_rate': 0.9429, 'shuttle_present_rate': 0.5763, 'court_valid_rate': 1.0, 'zero_value_fraction': 0.0912, 'player_bbox_h_norm_mean': 0.2447} |

## Existing split (audited, not modified, not extended)

The only split is badminton_dataset/unified/splits (video-level, BFMD only). Serve windows have no partition; none was assigned.

| Partition | Smash | Drop | Clear | Drive | Lift | Net Shot | High Serve | Flick Serve | Low Serve | videos |
|---|---|---|---|---|---|---|---|---|---|---|
| UNASSIGNED (no split covers this source) | 0 | 0 | 0 | 0 | 0 | 0 | 3 | 0 | 313 | 30 |
| test | 19 | 4 | 4 | 7 | 5 | 29 | 0 | 0 | 0 | 1 |
| train | 308 | 162 | 203 | 172 | 559 | 618 | 0 | 25 | 0 | 8 |
| unseen_video_test | 16 | 15 | 18 | 22 | 72 | 94 | 0 | 3 | 0 | 1 |
| val | 83 | 32 | 24 | 55 | 120 | 201 | 0 | 0 | 0 | 2 |

## Unseen-video coverage

| Class | Unseen-video events | Unseen videos | Unseen matches |
|---|---|---|---|
| Smash | 16 | 1 | 1 |
| Drop | 15 | 1 | 1 |
| Clear | 18 | 1 | 1 |
| Drive | 22 | 1 | 1 |
| Lift | 72 | 1 | 1 |
| Net Shot | 94 | 1 | 1 |
| High Serve | 0 | 0 | 0 |
| Flick Serve | 3 | 1 | 1 |
| Low Serve | 0 | 0 | 0 |

Unseen-video test videos: 1. Unseen-video leakage (an unseen video or match found in any other partition or source, from event identities): none.


Absent from the unseen-video test: ['High Serve', 'Low Serve']. Nothing was moved into it. Covering them needs NEW source video of those classes held out at video level - a future acquisition requirement.

## Player overlap (reported, not leakage under a match-level split)

| Pair | Players shared | Names |
|---|---|---|
| train_val | 2 | anders antonsen, qi shi yu |
| train_test | 1 | anders antonsen |
| val_test | 2 | anders antonsen, wang xing zheng |
| unseen_vs_train | 2 | feng li shi, qi shi yu |
| serve_sources_vs_bfmd | 2 | anders antonsen, chen chou tien |

A match-level split measures NEW-MATCH generalisation. Wherever the same players appear on both sides it does not measure NEW-PLAYER generalisation; the production evaluation must report the two separately. No player was removed.
