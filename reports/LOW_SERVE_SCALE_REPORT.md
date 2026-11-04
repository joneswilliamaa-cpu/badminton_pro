# Low Serve scale-up (Phase 5C, workstream A)

Every one of the 1,120 evidence-rule Low Serves in alignment-PASS ShuttleSet matches went through the unchanged Phase 5B checks. Generated 2026-09-29T08:11:06.041015+00:00 from `reports/phase5c_serve_scale.json`.

| Measure | Value |
|---|---|
| candidates | 1120 |
| accepted | 313 |
| rejected | 807 |
| acceptance rate | 0.2795 |
| candidate videos / matches | 33 / 33 |
| accepted videos / matches / players | 30 / 30 / 26 |
| feature shape of accepted | [31, 104] |

## Rejection reasons

| Reason | Candidates |
|---|---|
| CAMERA_CUT | 46 |
| INSUFFICIENT_PRECONTACT | 0 |
| INSUFFICIENT_POSTCONTACT | 0 |
| MISSING_SHUTTLE | 6 |
| MISSING_PLAYER | 5 |
| MISSING_COURT | 0 |
| UPSIDE_DOWN_COURT | 0 |
| COURT_GEOMETRY_INVALID | 0 |
| PLAYER_SELECTION_UNCERTAIN | 8 |
| INVALID_WINDOW | 0 |
| FEATURE_GENERATION_FAILURE | 0 |
| CONTACT_UNCERTAIN | 742 |
| SOURCE_VIDEO_UNAVAILABLE | 0 |
| DUPLICATE_EVENT | 0 |

## Contact verification

ShuttleSet's `frame_num` is the annotated hit frame; no documentation makes it the racket-shuttle contact instant, so every candidate starts as CONTACT_REQUIRES_VERIFICATION and keeps its annotated frame only when the Phase 5B flight-onset measurement lands within +-3 frames. The frame is never moved.

| Contact status | Candidates |
|---|---|
| UNCORROBORATED | 742 |
| VALIDATED_BY_EVIDENCE | 373 |
| None | 5 |

Among CONTACT_UNCERTAIN candidates, the hitter association at the annotated frame was: {'AMBIGUOUS_SAME_SIDE': 151, 'ASSOCIATED': 573, 'NO_CANDIDATE_ON_SIDE': 9, 'NO_POSE': 9}. Player ambiguity (AMBIGUOUS_*) therefore also blocks some of them upstream of the player check.

## Accepted per match

| Match | Accepted |
|---|---|
| Anders_ANTONSEN_Jonatan_CHRISTIE Indonesia_Masters_2020_QuarterFinals | 36 |
| Ng_Ka_Long_Angus_Kidambi_Srikanth_HSBC_BWF_WORLD_TOUR_FINALS_2020_QuarterFinals | 29 |
| Carolina_Marin_Neslihan_Yigit_TOYOTA_THAILAND_OPEN_2021_QuarterFinals | 23 |
| Anthony_Sinisuka_Ginting_Lee_Zii_Jia_HSBC_BWF_WORLD_TOUR_FINALS_2020_QuarterFinals | 22 |
| Carolina_Marin_Supanida_Katethong_YONEX_Thailand_Open_2021_QuarterFinals | 17 |
| Viktor_Axelsen_Liew_Daren_TOYOTA_THAILAND_OPEN_2021_QuarterFinals | 16 |
| Viktor_AXELSEN_NG_Ka_Long_Angus_Malaysia_Masters_2020_SemiFinals | 13 |
| Viktor_Axelsen_Hans-Kristian_Solberg_VIittinghus_TOYOTA_THAILAND_OPEN_2021_Finals | 13 |
| Anthony_Sinisuka_GINTING_Anders_ANTONSEN_Indonesia_Masters_2020_Final | 12 |
| Viktor_Axelsen_Jonatan_Christie_YONEX_Thailand_Open_2021_QuarterFinals | 12 |
| An_Se_Young_Pornpawee_Chochuwong_TOYOTA_THAILAND_OPEN_2021_QuarterFinals | 11 |
| Anthony_Sinisuka_Ginting_Rasmus_Gemke_YONEX_Thailand_Open_2021_QuarterFinals | 11 |
| Viktor_Axelsen_Ng_Ka_Long_Angus_YONEX_Thailand_Open_2021_Finals | 11 |
| Carolina_Marin_Pornpawee_Chochuwong_HSBC_BWF_WORLD_TOUR_FINALS_2020_SemiFinals | 10 |
| Ng_Ka_Long_Angus_Lee_Cheuk_Yiu_YONEX_Thailand_Open_2021_QuarterFinals | 10 |
| Anders_Antonsen_Sameer_Verma_TOYOTA_THAILAND_OPEN_2021_QuarterFinals | 9 |
| Evgeniya_Kosetskaya_Michelle_Li_HSBC_BWF_WORLD_TOUR_FINALS_2020_QuarterFinals | 7 |
| Kento_MOMOTA_CHOU_Tien_Chen_Denmark_Open_2018_Finals | 7 |
| Mia_Blichfeldt_Busanan_Ongbamrungphan_YONEX_Thailand_Open_2021_QuarterFinals | 7 |
| Carolina_Marin_An_Se_Young_TOYOTA_THAILAND_OPEN_2021_SemiFinals | 6 |
| Hans-Kristian_Solberg_Vittinghus_Anders_Antonsen_TOYOTA_THAILAND_OPEN_2021_SemiFinals | 6 |
| An_Se_Young_Ratchanok_Intanon_YONEX_Thailand_Open_2021_QuarterFinals | 5 |
| Anders_Antonsen_Viktor_Axelsen_HSBC_BWF_WORLD_TOUR_FINALS_2020_Finals | 5 |
| Kento_MOMOTA_CHOU_Tien_Chen_Fuzhou_Open_2019_Finals | 4 |
| Carolina_Marin_An_Se_Young_HSBC_BWF_WORLD_TOUR_FINALS_2020_QuarterFinals | 3 |
| Anthony_Sinisuka_GINTING_Viktor_AXELSEN _Indonesia_Masters_2020_SemiFinals | 2 |
| CHOU_Tien_Chen_Jonatan_CHRISTIE_Indonesia_Open_2019_Quarter-finals | 2 |
| Pusarla_V._Sindhu_Pornpawee_Chochuwong_HSBC_BWF_WORLD_TOUR_FINALS_2020_QuarterFinals | 2 |
| CHEN_Long_CHOU_Tien_Chen_World_Tour_Finals_Group_Stage | 1 |
| NG_Ka_Long_Angus_Jonatan_CHRISTIE_Malaysia_Masters_2020_QuarterFinals | 1 |
