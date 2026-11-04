# PHASE 5D - Class distribution

Generated 2026-09-29T09:51:17.363602+00:00.

## Smash

| Measure | Value |
|---|---|
| feature-ready events | 1147 |
| unique videos / matches / players | 12 / 12 / 9 |
| source datasets | {'BFMD': 1147} |
| feature sources | {'BFMD_ANNOTATION': 1147} |
| accepted / rejected windows | 1147 / 120 |
| rejection reasons | {'PLAYER_SELECTION_UNCERTAIN': 102, 'MISSING_COURT': 14, 'DUPLICATE_EVENT': 1, 'MISSING_SHUTTLE': 1, 'CAMERA_CUT': 2} |
| missing evidence | {'player_absent_frame_rate': 0.0, 'shuttle_absent_frame_rate': 0.0004, 'opponent_absent_frame_rate': 0.0442, 'pose_visibility_mean': 0.6747} |
| pre-contact player / post-contact shuttle presence | {'pre_contact_player_presence': 1.0, 'post_contact_shuttle_presence': 0.9991} |
| NaN / inf / mask violations | 0 / 0 / 0 |
| windows with the player in all 31 frames | 1147 |
| feature ranges by group | {'pose.x_rel': [-0.379, 1.283], 'pose.y_rel': [-0.146, 1.548], 'pose.visibility': [0.055, 1.154], 'player': [-65.733, 77.716], 'joint': [-1.821, 620.661], 'shuttle': [-4286.121, 4530.584], 'interaction': [-8.457, 8.569], 'opponent': [-0.392, 1.27], 'context': [-1.0, 1.0]} |

Windows per match: {'KAPAL-API-Indonesia-Open-2025-Anders-Antonsen-DEN-3-vs.-Chou-Tien-Chen-TPE-6-F': 118, 'KAPAL-API-Indonesia-Open-2025-Chou-Tien-Chen-TPE-6-vs.-Kunlavut-Vitidsarn-THA-2-SF': 122, 'PETRONAS-Malaysia-Open-2025-Kodai-Naraok-JPN-8-vs.-Anders-Antonsen-DEN-2-SF': 120, 'PETRONAS-Malaysia-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Anders-Antonsen-DEN-2-F': 67, 'PETRONAS-Malaysia-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Li-Shi-Feng-CHN-7-SF': 143, 'VICTOR-China-Open-2025-Chou-Tien-Chen-TPE-6-vs.-Shi-Yu-Qi-CHN-3-SF': 71, 'YONEX-All-England-Open-2025-Lee-Chia-Hao-TPE-vs.-Alex-Lanier-FRA-SF': 80, 'YONEX-All-England-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Lee-Chia-Hao-TPE-F': 76, 'KAPAL-API-Indonesia-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Anders-Antonsen-DEN-3-SF': 114, 'VICTOR-China-Open-2025-Shi-Yu-Qi-CHN-3-vs.-Wang-Zheng-Xing-CHN-F': 59, 'VICTOR-China-Open-2025-Wang-Zheng-Xing-CHN-vs.-Anders-Antonsen-DEN-2-SF': 58, 'YONEX-All-England-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Li-Shi-Feng-CHN-6-SF': 119}

## Drop

| Measure | Value |
|---|---|
| feature-ready events | 841 |
| unique videos / matches / players | 12 / 12 / 9 |
| source datasets | {'BFMD': 841} |
| feature sources | {'BFMD_ANNOTATION': 841} |
| accepted / rejected windows | 841 / 25 |
| rejection reasons | {'PLAYER_SELECTION_UNCERTAIN': 14, 'CAMERA_CUT': 2, 'MISSING_COURT': 9} |
| missing evidence | {'player_absent_frame_rate': 0.0004, 'shuttle_absent_frame_rate': 0.0, 'opponent_absent_frame_rate': 0.0091, 'pose_visibility_mean': 0.6887} |
| pre-contact player / post-contact shuttle presence | {'pre_contact_player_presence': 0.9991, 'post_contact_shuttle_presence': 1.0} |
| NaN / inf / mask violations | 0 / 0 / 0 |
| windows with the player in all 31 frames | 839 |
| feature ranges by group | {'pose.x_rel': [-0.395, 1.473], 'pose.y_rel': [-0.125, 1.042], 'pose.visibility': [0.0, 1.167], 'player': [-67.157, 73.262], 'joint': [-1.532, 471.074], 'shuttle': [-6083.219, 6169.065], 'interaction': [-8.203, 8.277], 'opponent': [-0.284, 1.401], 'context': [-1.0, 1.0]} |

Windows per match: {'KAPAL-API-Indonesia-Open-2025-Anders-Antonsen-DEN-3-vs.-Chou-Tien-Chen-TPE-6-F': 52, 'KAPAL-API-Indonesia-Open-2025-Chou-Tien-Chen-TPE-6-vs.-Kunlavut-Vitidsarn-THA-2-SF': 56, 'PETRONAS-Malaysia-Open-2025-Kodai-Naraok-JPN-8-vs.-Anders-Antonsen-DEN-2-SF': 156, 'PETRONAS-Malaysia-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Anders-Antonsen-DEN-2-F': 77, 'PETRONAS-Malaysia-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Li-Shi-Feng-CHN-7-SF': 96, 'VICTOR-China-Open-2025-Chou-Tien-Chen-TPE-6-vs.-Shi-Yu-Qi-CHN-3-SF': 28, 'YONEX-All-England-Open-2025-Lee-Chia-Hao-TPE-vs.-Alex-Lanier-FRA-SF': 58, 'YONEX-All-England-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Lee-Chia-Hao-TPE-F': 64, 'KAPAL-API-Indonesia-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Anders-Antonsen-DEN-3-SF': 63, 'VICTOR-China-Open-2025-Shi-Yu-Qi-CHN-3-vs.-Wang-Zheng-Xing-CHN-F': 55, 'VICTOR-China-Open-2025-Wang-Zheng-Xing-CHN-vs.-Anders-Antonsen-DEN-2-SF': 37, 'YONEX-All-England-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Li-Shi-Feng-CHN-6-SF': 99}

## Clear

| Measure | Value |
|---|---|
| feature-ready events | 568 |
| unique videos / matches / players | 12 / 12 / 9 |
| source datasets | {'BFMD': 568} |
| feature sources | {'BFMD_ANNOTATION': 568} |
| accepted / rejected windows | 568 / 16 |
| rejection reasons | {'CAMERA_CUT': 3, 'PLAYER_SELECTION_UNCERTAIN': 8, 'MISSING_COURT': 5} |
| missing evidence | {'player_absent_frame_rate': 0.0001, 'shuttle_absent_frame_rate': 0.0001, 'opponent_absent_frame_rate': 0.0041, 'pose_visibility_mean': 0.6951} |
| pre-contact player / post-contact shuttle presence | {'pre_contact_player_presence': 0.9999, 'post_contact_shuttle_presence': 1.0} |
| NaN / inf / mask violations | 0 / 0 / 0 |
| windows with the player in all 31 frames | 567 |
| feature ranges by group | {'pose.x_rel': [-0.253, 1.245], 'pose.y_rel': [-0.189, 1.123], 'pose.visibility': [0.0, 1.111], 'player': [-71.483, 72.29], 'joint': [-1.411, 572.298], 'shuttle': [-3126.012, 3498.03], 'interaction': [-8.417, 9.097], 'opponent': [-0.201, 1.268], 'context': [-1.0, 1.0]} |

Windows per match: {'KAPAL-API-Indonesia-Open-2025-Anders-Antonsen-DEN-3-vs.-Chou-Tien-Chen-TPE-6-F': 23, 'KAPAL-API-Indonesia-Open-2025-Chou-Tien-Chen-TPE-6-vs.-Kunlavut-Vitidsarn-THA-2-SF': 34, 'PETRONAS-Malaysia-Open-2025-Kodai-Naraok-JPN-8-vs.-Anders-Antonsen-DEN-2-SF': 195, 'PETRONAS-Malaysia-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Anders-Antonsen-DEN-2-F': 38, 'PETRONAS-Malaysia-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Li-Shi-Feng-CHN-7-SF': 54, 'VICTOR-China-Open-2025-Chou-Tien-Chen-TPE-6-vs.-Shi-Yu-Qi-CHN-3-SF': 26, 'YONEX-All-England-Open-2025-Lee-Chia-Hao-TPE-vs.-Alex-Lanier-FRA-SF': 27, 'YONEX-All-England-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Lee-Chia-Hao-TPE-F': 40, 'KAPAL-API-Indonesia-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Anders-Antonsen-DEN-3-SF': 20, 'VICTOR-China-Open-2025-Shi-Yu-Qi-CHN-3-vs.-Wang-Zheng-Xing-CHN-F': 51, 'VICTOR-China-Open-2025-Wang-Zheng-Xing-CHN-vs.-Anders-Antonsen-DEN-2-SF': 11, 'YONEX-All-England-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Li-Shi-Feng-CHN-6-SF': 49}

## Drive

| Measure | Value |
|---|---|
| feature-ready events | 736 |
| unique videos / matches / players | 12 / 12 / 9 |
| source datasets | {'BFMD': 736} |
| feature sources | {'BFMD_ANNOTATION': 736} |
| accepted / rejected windows | 736 / 50 |
| rejection reasons | {'MISSING_PLAYER': 1, 'PLAYER_SELECTION_UNCERTAIN': 15, 'MISSING_COURT': 23, 'CAMERA_CUT': 9, 'MISSING_SHUTTLE': 1, 'DUPLICATE_EVENT': 1} |
| missing evidence | {'player_absent_frame_rate': 0.0007, 'shuttle_absent_frame_rate': 0.0013, 'opponent_absent_frame_rate': 0.0139, 'pose_visibility_mean': 0.7185} |
| pre-contact player / post-contact shuttle presence | {'pre_contact_player_presence': 0.9992, 'post_contact_shuttle_presence': 0.9986} |
| NaN / inf / mask violations | 0 / 0 / 0 |
| windows with the player in all 31 frames | 733 |
| feature ranges by group | {'pose.x_rel': [-0.433, 1.356], 'pose.y_rel': [-0.125, 1.472], 'pose.visibility': [0.0, 1.171], 'player': [-71.462, 71.647], 'joint': [-1.401, 561.38], 'shuttle': [-3820.055, 4530.584], 'interaction': [-5.551, 5.849], 'opponent': [-0.308, 1.099], 'context': [-1.0, 1.0]} |

Windows per match: {'KAPAL-API-Indonesia-Open-2025-Anders-Antonsen-DEN-3-vs.-Chou-Tien-Chen-TPE-6-F': 64, 'KAPAL-API-Indonesia-Open-2025-Chou-Tien-Chen-TPE-6-vs.-Kunlavut-Vitidsarn-THA-2-SF': 79, 'PETRONAS-Malaysia-Open-2025-Kodai-Naraok-JPN-8-vs.-Anders-Antonsen-DEN-2-SF': 64, 'PETRONAS-Malaysia-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Anders-Antonsen-DEN-2-F': 38, 'PETRONAS-Malaysia-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Li-Shi-Feng-CHN-7-SF': 65, 'VICTOR-China-Open-2025-Chou-Tien-Chen-TPE-6-vs.-Shi-Yu-Qi-CHN-3-SF': 38, 'YONEX-All-England-Open-2025-Lee-Chia-Hao-TPE-vs.-Alex-Lanier-FRA-SF': 91, 'YONEX-All-England-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Lee-Chia-Hao-TPE-F': 53, 'KAPAL-API-Indonesia-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Anders-Antonsen-DEN-3-SF': 75, 'VICTOR-China-Open-2025-Shi-Yu-Qi-CHN-3-vs.-Wang-Zheng-Xing-CHN-F': 60, 'VICTOR-China-Open-2025-Wang-Zheng-Xing-CHN-vs.-Anders-Antonsen-DEN-2-SF': 45, 'YONEX-All-England-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Li-Shi-Feng-CHN-6-SF': 64}

## Lift

| Measure | Value |
|---|---|
| feature-ready events | 1822 |
| unique videos / matches / players | 12 / 12 / 9 |
| source datasets | {'BFMD': 1822} |
| feature sources | {'BFMD_ANNOTATION': 1822} |
| accepted / rejected windows | 1822 / 143 |
| rejection reasons | {'PLAYER_SELECTION_UNCERTAIN': 75, 'CAMERA_CUT': 17, 'MISSING_COURT': 50, 'DUPLICATE_EVENT': 1} |
| missing evidence | {'player_absent_frame_rate': 0.0006, 'shuttle_absent_frame_rate': 0.0013, 'opponent_absent_frame_rate': 0.016, 'pose_visibility_mean': 0.6844} |
| pre-contact player / post-contact shuttle presence | {'pre_contact_player_presence': 0.9988, 'post_contact_shuttle_presence': 0.9997} |
| NaN / inf / mask violations | 0 / 0 / 0 |
| windows with the player in all 31 frames | 1811 |
| feature ranges by group | {'pose.x_rel': [-0.633, 1.625], 'pose.y_rel': [-0.197, 1.569], 'pose.visibility': [0.0, 1.199], 'player': [-68.395, 79.238], 'joint': [-1.057, 365.634], 'shuttle': [-3379.083, 4757.687], 'interaction': [-8.238, 8.24], 'opponent': [-0.268, 1.127], 'context': [-1.0, 1.0]} |

Windows per match: {'KAPAL-API-Indonesia-Open-2025-Anders-Antonsen-DEN-3-vs.-Chou-Tien-Chen-TPE-6-F': 155, 'KAPAL-API-Indonesia-Open-2025-Chou-Tien-Chen-TPE-6-vs.-Kunlavut-Vitidsarn-THA-2-SF': 148, 'PETRONAS-Malaysia-Open-2025-Kodai-Naraok-JPN-8-vs.-Anders-Antonsen-DEN-2-SF': 242, 'PETRONAS-Malaysia-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Anders-Antonsen-DEN-2-F': 149, 'PETRONAS-Malaysia-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Li-Shi-Feng-CHN-7-SF': 220, 'VICTOR-China-Open-2025-Chou-Tien-Chen-TPE-6-vs.-Shi-Yu-Qi-CHN-3-SF': 94, 'YONEX-All-England-Open-2025-Lee-Chia-Hao-TPE-vs.-Alex-Lanier-FRA-SF': 111, 'YONEX-All-England-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Lee-Chia-Hao-TPE-F': 128, 'KAPAL-API-Indonesia-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Anders-Antonsen-DEN-3-SF': 161, 'VICTOR-China-Open-2025-Shi-Yu-Qi-CHN-3-vs.-Wang-Zheng-Xing-CHN-F': 126, 'VICTOR-China-Open-2025-Wang-Zheng-Xing-CHN-vs.-Anders-Antonsen-DEN-2-SF': 84, 'YONEX-All-England-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Li-Shi-Feng-CHN-6-SF': 204}

## Net Shot

| Measure | Value |
|---|---|
| feature-ready events | 2417 |
| unique videos / matches / players | 12 / 12 / 9 |
| source datasets | {'BFMD': 2417} |
| feature sources | {'BFMD_ANNOTATION': 2417} |
| accepted / rejected windows | 2417 / 271 |
| rejection reasons | {'MISSING_COURT': 83, 'PLAYER_SELECTION_UNCERTAIN': 98, 'CAMERA_CUT': 88, 'MISSING_SHUTTLE': 2} |
| missing evidence | {'player_absent_frame_rate': 0.0017, 'shuttle_absent_frame_rate': 0.0028, 'opponent_absent_frame_rate': 0.0141, 'pose_visibility_mean': 0.6894} |
| pre-contact player / post-contact shuttle presence | {'pre_contact_player_presence': 0.9966, 'post_contact_shuttle_presence': 0.9995} |
| NaN / inf / mask violations | 0 / 0 / 0 |
| windows with the player in all 31 frames | 2390 |
| feature ranges by group | {'pose.x_rel': [-0.51, 1.815], 'pose.y_rel': [-0.135, 1.527], 'pose.visibility': [0.0, 1.15], 'player': [-79.591, 83.816], 'joint': [-1.037, 385.075], 'shuttle': [-3881.267, 4985.619], 'interaction': [-7.627, 5.935], 'opponent': [-0.488, 1.278], 'context': [-1.0, 1.0]} |

Windows per match: {'KAPAL-API-Indonesia-Open-2025-Anders-Antonsen-DEN-3-vs.-Chou-Tien-Chen-TPE-6-F': 246, 'KAPAL-API-Indonesia-Open-2025-Chou-Tien-Chen-TPE-6-vs.-Kunlavut-Vitidsarn-THA-2-SF': 251, 'PETRONAS-Malaysia-Open-2025-Kodai-Naraok-JPN-8-vs.-Anders-Antonsen-DEN-2-SF': 166, 'PETRONAS-Malaysia-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Anders-Antonsen-DEN-2-F': 196, 'PETRONAS-Malaysia-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Li-Shi-Feng-CHN-7-SF': 250, 'VICTOR-China-Open-2025-Chou-Tien-Chen-TPE-6-vs.-Shi-Yu-Qi-CHN-3-SF': 115, 'YONEX-All-England-Open-2025-Lee-Chia-Hao-TPE-vs.-Alex-Lanier-FRA-SF': 161, 'YONEX-All-England-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Lee-Chia-Hao-TPE-F': 142, 'KAPAL-API-Indonesia-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Anders-Antonsen-DEN-3-SF': 262, 'VICTOR-China-Open-2025-Shi-Yu-Qi-CHN-3-vs.-Wang-Zheng-Xing-CHN-F': 214, 'VICTOR-China-Open-2025-Wang-Zheng-Xing-CHN-vs.-Anders-Antonsen-DEN-2-SF': 151, 'YONEX-All-England-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Li-Shi-Feng-CHN-6-SF': 263}

## High Serve

| Measure | Value |
|---|---|
| feature-ready events | 3 |
| unique videos / matches / players | 3 / 3 / 6 |
| source datasets | {'FineBadminton-20K x ShuttleSet': 3} |
| feature sources | {'PERCEPTION': 3} |
| accepted / rejected windows | 3 / 60 |
| rejection reasons | {'CONTACT_UNCERTAIN': 57, 'CAMERA_CUT': 3} |
| missing evidence | {'player_absent_frame_rate': 0.0, 'shuttle_absent_frame_rate': 0.3011, 'opponent_absent_frame_rate': 0.0, 'pose_visibility_mean': 0.8769} |
| pre-contact player / post-contact shuttle presence | {'pre_contact_player_presence': 1.0, 'post_contact_shuttle_presence': 0.7556} |
| NaN / inf / mask violations | 0 / 0 / 0 |
| windows with the player in all 31 frames | 3 |
| feature ranges by group | {'pose.x_rel': [-0.064, 1.117], 'pose.y_rel': [0.012, 0.902], 'pose.visibility': [0.17, 1.108], 'player': [-3.489, 5.532], 'joint': [-0.424, 48.375], 'shuttle': [-1454.292, 1633.807], 'interaction': [-2.893, 2.58], 'opponent': [0.158, 1.0], 'context': [-1.0, 1.0]} |

Windows per match: {'An_Se_Young_Pornpawee_Chochuwong_TOYOTA_THAILAND_OPEN_2021_QuarterFinals': 1, 'Anders_Antonsen_Sameer_Verma_TOYOTA_THAILAND_OPEN_2021_QuarterFinals': 1, 'Carolina_Marin_Supanida_Katethong_YONEX_Thailand_Open_2021_QuarterFinals': 1}

## Flick Serve

| Measure | Value |
|---|---|
| feature-ready events | 48 |
| unique videos / matches / players | 10 / 10 / 9 |
| source datasets | {'BFMD': 48} |
| feature sources | {'BFMD_ANNOTATION': 48} |
| accepted / rejected windows | 48 / 10 |
| rejection reasons | {'CAMERA_CUT': 9, 'MISSING_COURT': 1} |
| missing evidence | {'player_absent_frame_rate': 0.1875, 'shuttle_absent_frame_rate': 0.4872, 'opponent_absent_frame_rate': 0.1875, 'pose_visibility_mean': 0.5913} |
| pre-contact player / post-contact shuttle presence | {'pre_contact_player_presence': 0.6125, 'post_contact_shuttle_presence': 0.9819} |
| NaN / inf / mask violations | 0 / 0 / 0 |
| windows with the player in all 31 frames | 11 |
| feature ranges by group | {'pose.x_rel': [-0.008, 1.026], 'pose.y_rel': [0.0, 0.939], 'pose.visibility': [0.0, 0.988], 'player': [-8.302, 9.748], 'joint': [-0.473, 61.283], 'shuttle': [-708.429, 804.072], 'interaction': [-4.645, 4.65], 'opponent': [0.0, 1.0], 'context': [-1.0, 1.0]} |

Windows per match: {'KAPAL-API-Indonesia-Open-2025-Anders-Antonsen-DEN-3-vs.-Chou-Tien-Chen-TPE-6-F': 2, 'KAPAL-API-Indonesia-Open-2025-Chou-Tien-Chen-TPE-6-vs.-Kunlavut-Vitidsarn-THA-2-SF': 2, 'PETRONAS-Malaysia-Open-2025-Kodai-Naraok-JPN-8-vs.-Anders-Antonsen-DEN-2-SF': 18, 'PETRONAS-Malaysia-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Anders-Antonsen-DEN-2-F': 1, 'PETRONAS-Malaysia-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Li-Shi-Feng-CHN-7-SF': 1, 'VICTOR-China-Open-2025-Chou-Tien-Chen-TPE-6-vs.-Shi-Yu-Qi-CHN-3-SF': 1, 'YONEX-All-England-Open-2025-Lee-Chia-Hao-TPE-vs.-Alex-Lanier-FRA-SF': 14, 'YONEX-All-England-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Lee-Chia-Hao-TPE-F': 5, 'VICTOR-China-Open-2025-Wang-Zheng-Xing-CHN-vs.-Anders-Antonsen-DEN-2-SF': 1, 'YONEX-All-England-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Li-Shi-Feng-CHN-6-SF': 3}

## Low Serve

| Measure | Value |
|---|---|
| feature-ready events | 313 |
| unique videos / matches / players | 30 / 30 / 26 |
| source datasets | {'ShuttleSet': 313} |
| feature sources | {'PERCEPTION': 313} |
| accepted / rejected windows | 313 / 807 |
| rejection reasons | {'CONTACT_UNCERTAIN': 742, 'CAMERA_CUT': 46, 'PLAYER_SELECTION_UNCERTAIN': 8, 'MISSING_PLAYER': 5, 'MISSING_SHUTTLE': 6} |
| missing evidence | {'player_absent_frame_rate': 0.0004, 'shuttle_absent_frame_rate': 0.4237, 'opponent_absent_frame_rate': 0.0571, 'pose_visibility_mean': 0.868} |
| pre-contact player / post-contact shuttle presence | {'pre_contact_player_presence': 0.9991, 'post_contact_shuttle_presence': 0.7883} |
| NaN / inf / mask violations | 0 / 0 / 0 |
| windows with the player in all 31 frames | 311 |
| feature ranges by group | {'pose.x_rel': [-0.387, 1.09], 'pose.y_rel': [0.0, 0.963], 'pose.visibility': [0.0, 1.139], 'player': [-16.093, 21.898], 'joint': [-0.451, 86.731], 'shuttle': [-1363.76, 2497.953], 'interaction': [-2.005, 2.139], 'opponent': [-0.41, 1.417], 'context': [-1.0, 1.0]} |

Windows per match: {'An_Se_Young_Pornpawee_Chochuwong_TOYOTA_THAILAND_OPEN_2021_QuarterFinals': 11, 'An_Se_Young_Ratchanok_Intanon_YONEX_Thailand_Open_2021_QuarterFinals': 5, 'Anders_ANTONSEN_Jonatan_CHRISTIE Indonesia_Masters_2020_QuarterFinals': 36, 'Anders_Antonsen_Sameer_Verma_TOYOTA_THAILAND_OPEN_2021_QuarterFinals': 9, 'Anders_Antonsen_Viktor_Axelsen_HSBC_BWF_WORLD_TOUR_FINALS_2020_Finals': 5, 'Anthony_Sinisuka_GINTING_Anders_ANTONSEN_Indonesia_Masters_2020_Final': 12, 'Anthony_Sinisuka_GINTING_Viktor_AXELSEN _Indonesia_Masters_2020_SemiFinals': 2, 'Anthony_Sinisuka_Ginting_Lee_Zii_Jia_HSBC_BWF_WORLD_TOUR_FINALS_2020_QuarterFinals': 22, 'Anthony_Sinisuka_Ginting_Rasmus_Gemke_YONEX_Thailand_Open_2021_QuarterFinals': 11, 'CHEN_Long_CHOU_Tien_Chen_World_Tour_Finals_Group_Stage': 1, 'CHOU_Tien_Chen_Jonatan_CHRISTIE_Indonesia_Open_2019_Quarter-finals': 2, 'Carolina_Marin_An_Se_Young_HSBC_BWF_WORLD_TOUR_FINALS_2020_QuarterFinals': 3, 'Carolina_Marin_An_Se_Young_TOYOTA_THAILAND_OPEN_2021_SemiFinals': 6, 'Carolina_Marin_Neslihan_Yigit_TOYOTA_THAILAND_OPEN_2021_QuarterFinals': 23, 'Carolina_Marin_Pornpawee_Chochuwong_HSBC_BWF_WORLD_TOUR_FINALS_2020_SemiFinals': 10, 'Carolina_Marin_Supanida_Katethong_YONEX_Thailand_Open_2021_QuarterFinals': 17, 'Evgeniya_Kosetskaya_Michelle_Li_HSBC_BWF_WORLD_TOUR_FINALS_2020_QuarterFinals': 7, 'Hans-Kristian_Solberg_Vittinghus_Anders_Antonsen_TOYOTA_THAILAND_OPEN_2021_SemiFinals': 6, 'Kento_MOMOTA_CHOU_Tien_Chen_Denmark_Open_2018_Finals': 7, 'Kento_MOMOTA_CHOU_Tien_Chen_Fuzhou_Open_2019_Finals': 4, 'Mia_Blichfeldt_Busanan_Ongbamrungphan_YONEX_Thailand_Open_2021_QuarterFinals': 7, 'NG_Ka_Long_Angus_Jonatan_CHRISTIE_Malaysia_Masters_2020_QuarterFinals': 1, 'Ng_Ka_Long_Angus_Kidambi_Srikanth_HSBC_BWF_WORLD_TOUR_FINALS_2020_QuarterFinals': 29, 'Ng_Ka_Long_Angus_Lee_Cheuk_Yiu_YONEX_Thailand_Open_2021_QuarterFinals': 10, 'Pusarla_V._Sindhu_Pornpawee_Chochuwong_HSBC_BWF_WORLD_TOUR_FINALS_2020_QuarterFinals': 2, 'Viktor_AXELSEN_NG_Ka_Long_Angus_Malaysia_Masters_2020_SemiFinals': 13, 'Viktor_Axelsen_Hans-Kristian_Solberg_VIittinghus_TOYOTA_THAILAND_OPEN_2021_Finals': 13, 'Viktor_Axelsen_Jonatan_Christie_YONEX_Thailand_Open_2021_QuarterFinals': 12, 'Viktor_Axelsen_Liew_Daren_TOYOTA_THAILAND_OPEN_2021_QuarterFinals': 16, 'Viktor_Axelsen_Ng_Ka_Long_Angus_YONEX_Thailand_Open_2021_Finals': 11}
