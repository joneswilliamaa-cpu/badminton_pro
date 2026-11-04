# Broadcast video download report

Generated from `data/raw/broadcast/*/*/download_metadata.json`, the acquisition log and the alignment reports. Every number below is computed.

> **Acquisition is not clearance.** No downloaded file is cleared. BWF TV uploads resolve `LICENSE_BLOCKED` from their uploader evidence; the one personal-channel re-upload resolves `NEEDS_HUMAN_RIGHTS_REVIEW`, because an uploader's name establishes neither ownership nor a block. The download succeeding is recorded; it grants nothing.

## Summary by dataset

| dataset | candidate videos | source reference | mechanism | downloaded | failed | access required | no reference | alignment PASS |
|---|---|---|---|---|---|---|---|---|
| ShuttleSet | 44 | `match.csv` YouTube URL | yt-dlp, 720p avc1 video-only | 41 | 2 | 0 | 1 | 36 |
| BadmintonDB | 9 | README table YouTube URL | yt-dlp, 720p avc1 video-only | 9 | 0 | 0 | 0 | 0 |
| BFMD | 19 | `Badminton_video_list.csv` | already local (acquired 2026-09-11) | 0 new | 0 | 0 | 0 | 12 |
| ShuttleSet22 | 58 | **none published** | - | 0 | - | - | 58 (8 inherit ShuttleSet's video) | - |
| S2 Doubles | 3 matches / 6 sets | prose only: *"fetched from BWF YouTube channel"* | - | 0 | - | - | 3 | - |
| TemPose | - | no public code or data release found | - | 0 | - | - | - | - |
| Badminton-hit-detection | - | Google Drive folder; no source video | - | 0 | - | - | - | - |
| BST | - | re-references ShuttleSet `match.csv` | covered by ShuttleSet | 0 | - | - | - | - |

## Per-video detail

| dataset | video_id | match | sha256 (16) | duration | fps | resolution | codec | alignment | rights |
|---|---|---|---|---|---|---|---|---|---|
| ShuttleSet | `yt_TXT-qlniM90` | An_Se_Young_Pornpawee_Chochuwong_TOYOTA_THAILAND | `585c3558de66715b` | 3250 s | 30.0 | 1280x720 | h264 | PASS | LICENSE_BLOCKED |
| ShuttleSet | `yt_gloiZ_gTJaE` | An_Se_Young_Ratchanok_Intanon_YONEX_Thailand_Ope | `407be20d3a3f4b04` | 3345 s | 30.0 | 1280x720 | h264 | PASS | LICENSE_BLOCKED |
| ShuttleSet | `yt_5W6txLGZ1Rs` | Anders_ANTONSEN_Jonatan_CHRISTIE Indonesia_Maste | `8719b0df25a5578d` | 4838 s | 25.0 | 1280x720 | h264 | PASS | LICENSE_BLOCKED |
| ShuttleSet | `yt_YP8YlZkrQq8` | Anders_Antonsen_Sameer_Verma_TOYOTA_THAILAND_OPE | `0a1ccbf2a3af436e` | 5475 s | 30.0 | 1280x720 | h264 | PASS | LICENSE_BLOCKED |
| ShuttleSet | `yt_j7_cjmJDYNU` | Anders_Antonsen_Viktor_Axelsen_HSBC_BWF_WORLD_TO | `6c6659cc624e0914` | 4815 s | 30.0 | 1280x720 | h264 | PASS | LICENSE_BLOCKED |
| ShuttleSet | `yt_yu9oyMXRGHY` | Anthony_Sinisuka_GINTING_Anders_ANTONSEN_Indones | `0fc33a1d91c67919` | 5979 s | 25.0 | 1280x720 | h264 | PASS | LICENSE_BLOCKED |
| ShuttleSet | `yt_5kS_a7vS5xI` | Anthony_Sinisuka_GINTING_Viktor_AXELSEN _Indones | `2ef7e7e071f192df` | 3682 s | 25.0 | 1280x720 | h264 | PASS | LICENSE_BLOCKED |
| ShuttleSet | `yt_XYY6YXv6Nss` | Anthony_Sinisuka_Ginting_Lee_Zii_Jia_HSBC_BWF_WO | `25f516fd11bf591b` | 3630 s | 30.0 | 1280x720 | h264 | PASS | LICENSE_BLOCKED |
| ShuttleSet | `yt_NlDrJyQUTSI` | Anthony_Sinisuka_Ginting_Rasmus_Gemke_YONEX_Thai | `a9cc7fbb2571d52b` | 4495 s | 30.0 | 1280x720 | h264 | PASS | LICENSE_BLOCKED |
| ShuttleSet | `yt_y6QbtrTV-K0` | CHEN_Long_CHOU_Tien_Chen_Denmark_Open_2019_Quart | `6586c56e74a7a297` | 4139 s | 25.0 | 1280x720 | h264 | PASS | LICENSE_BLOCKED |
| ShuttleSet | `yt_-aOI9_JxoWc` | CHEN_Long_CHOU_Tien_Chen_World_Tour_Finals_Group | `8ce64390a71c1561` | 3817 s | 25.0 | 1280x720 | h264 | PASS | LICENSE_BLOCKED |
| ShuttleSet | `yt_32j2Tg64Zbg` | CHOU_Tien_Chen_Anders_ANTONSEN_Fuzhou_Open_2019_ | `2f81119f059a8dff` | 3437 s | 25.0 | 1280x720 | h264 | PASS | LICENSE_BLOCKED |
| ShuttleSet | `yt_yD6WKVqsAKc` | CHOU_Tien_Chen_Jonatan_CHRISTIE_Indonesia_Open_2 | `80c20028bb085875` | 5223 s | 25.0 | 1280x720 | h264 | PASS | LICENSE_BLOCKED |
| ShuttleSet | `yt_8E98Gpk-fOM` | CHOU_Tien_Chen_Jonatan_CHRISTIE_Sudirman_Cup_201 | `08f910dcf1bde070` | 2950 s | 25.0 | 1280x720 | h264 | FAIL | LICENSE_BLOCKED |
| ShuttleSet | `yt_li1sbr6S34g` | CHOU_Tien_Chen_NG_Ka_Long_Angus_Sudirman_Cup_201 | `97ad8b781d6b7d36` | 3440 s | 25.0 | 1280x720 | h264 | FAIL | LICENSE_BLOCKED |
| ShuttleSet | `yt_OH6dnTXhZy4` | Carolina_Marin_An_Se_Young_HSBC_BWF_WORLD_TOUR_F | `872d483e4fa2f2f6` | 3965 s | 30.0 | 1280x720 | h264 | PASS | LICENSE_BLOCKED |
| ShuttleSet | `yt_XmJ-OdVFQtk` | Carolina_Marin_An_Se_Young_TOYOTA_THAILAND_OPEN_ | `cac5d0c3ac8339f5` | 3755 s | 30.0 | 1280x720 | h264 | PASS | LICENSE_BLOCKED |
| ShuttleSet | `yt_gJ_KHu0EC6I` | Carolina_Marin_Neslihan_Yigit_TOYOTA_THAILAND_OP | `c26e0cb2e9d8fb27` | 2640 s | 30.0 | 1280x720 | h264 | PASS | LICENSE_BLOCKED |
| ShuttleSet | `yt_vfzkc3lFTdM` | Carolina_Marin_Pornpawee_Chochuwong_HSBC_BWF_WOR | `95a54e5d917216dd` | 3265 s | 30.0 | 1280x720 | h264 | PASS | LICENSE_BLOCKED |
| ShuttleSet | `yt_FZPrpoGdyHI` | Carolina_Marin_Supanida_Katethong_YONEX_Thailand | `f20dee8c3438d0a2` | 3150 s | 30.0 | 1280x720 | h264 | PASS | LICENSE_BLOCKED |
| ShuttleSet | `yt_IDSr0z5f52k` | Evgeniya_Kosetskaya_Michelle_Li_HSBC_BWF_WORLD_T | `987409c5ee3dcd2b` | 2630 s | 30.0 | 1280x720 | h264 | PASS | LICENSE_BLOCKED |
| ShuttleSet | `yt_D27aAZvuRTw` | Hans-Kristian_Solberg_Vittinghus_Anders_Antonsen | `26857e92bb837fca` | 3335 s | 30.0 | 1280x720 | h264 | PASS | LICENSE_BLOCKED |
| ShuttleSet | `yt_SYyvDrUgClc` | Kento_MOMOTA_CHOU_Tien_Chen_Denmark_Open_2018_Fi | `40be42f792f007a2` | 6052 s | 25.0 | 1280x720 | h264 | PASS | LICENSE_BLOCKED |
| ShuttleSet | `yt_xhUi2KpmVkI` | Kento_MOMOTA_CHOU_Tien_Chen_Fuzhou_Open_2018_Fin | `4bbc6213663fb1d7` | 5151 s | 25.0 | 1280x720 | h264 | PASS | LICENSE_BLOCKED |
| ShuttleSet | `yt_O669aZhH0LI` | Kento_MOMOTA_CHOU_Tien_Chen_Fuzhou_Open_2019_Fin | `8d5bbc888e370491` | 6176 s | 25.0 | 1280x720 | h264 | PASS | LICENSE_BLOCKED |
| ShuttleSet | `yt_eugfCRwSBJo` | Kento_MOMOTA_CHOU_Tien_Chen_KOREA_OPEN_2019_Fina | `3cb10ad9b37b0b05` | 4316 s | 25.0 | 1280x720 | h264 | PASS | LICENSE_BLOCKED |
| ShuttleSet | `yt_Y0tCJ6DWXKM` | Kento_MOMOTA_CHOU_Tien_Chen_Malaysia_Open_2018_Q | `192671838513603c` | 4093 s | 25.0 | 1280x720 | h264 | PASS | LICENSE_BLOCKED |
| ShuttleSet | `yt_boQC4J4E1ZQ` | Kento_MOMOTA_Viktor_AXELSEN_Malaysia_Masters_202 | `fb29d856fe7daa03` | 4550 s | 25.0 | 1280x720 | h264 | REVIEW | LICENSE_BLOCKED |
| ShuttleSet | `yt_8u_UHCnYSkk` | Mia_Blichfeldt_Busanan_Ongbamrungphan_YONEX_Thai | `8c1e9bba83e5df80` | 3363 s | 30.0 | 1280x720 | h264 | PASS | LICENSE_BLOCKED |
| ShuttleSet | `yt_G9r400zkkz8` | NG_Ka_Long_Angus_Jonatan_CHRISTIE_Malaysia_Maste | `694c729153ef51eb` | 4429 s | 25.0 | 1280x720 | h264 | PASS | LICENSE_BLOCKED |
| ShuttleSet | `yt_yr2JQTdzNjY` | Ng_Ka_Long_Angus_Kidambi_Srikanth_HSBC_BWF_WORLD | `3a2667b9c3412999` | 4465 s | 30.0 | 1280x720 | h264 | PASS | LICENSE_BLOCKED |
| ShuttleSet | `yt_rSK9Qx8LapE` | Ng_Ka_Long_Angus_Lee_Cheuk_Yiu_YONEX_Thailand_Op | `4103979529a2ad18` | 3235 s | 30.0 | 1280x720 | h264 | PASS | LICENSE_BLOCKED |
| ShuttleSet | `yt_Mawo3l3Hb9E` | Pusarla_V._Sindhu_Pornpawee_Chochuwong_HSBC_BWF_ | `52fc13227bcba52d` | 3305 s | 30.0 | 1280x720 | h264 | PASS | LICENSE_BLOCKED |
| ShuttleSet | `yt_o51ingUOU20` | Ratchanok_Intanon_Pusarla_V._Sindhu_TOYOTA_THAIL | `d0b018b225c02cd1` | 2905 s | 30.0 | 1280x720 | h264 | PASS | LICENSE_BLOCKED |
| ShuttleSet | `yt_8lHAsyRhYYQ` | Viktor_AXELSEN _SHI_Yu_Qi_All_England_Open_2020_ | `3fb5811c70da0e1a` | 3012 s | 25.0 | 1280x720 | h264 | REVIEW | LICENSE_BLOCKED |
| ShuttleSet | `yt_YmW83aQFADg` | Viktor_AXELSEN_CHEN_Long_Malaysia_Masters_2020_Q | `e01ef97c7dcad8b1` | 4835 s | 25.0 | 1280x720 | h264 | REVIEW | LICENSE_BLOCKED |
| ShuttleSet | `yt_4e3JJ4rvT3Q` | Viktor_AXELSEN_NG_Ka_Long_Angus_Malaysia_Masters | `bf8df23b301f2ac8` | 3266 s | 25.0 | 1280x720 | h264 | PASS | LICENSE_BLOCKED |
| ShuttleSet | `yt_4rQUHv9oGpI` | Viktor_Axelsen_Hans-Kristian_Solberg_VIittinghus | `59411446be1030d3` | 3480 s | 30.0 | 1280x720 | h264 | PASS | LICENSE_BLOCKED |
| ShuttleSet | `yt_RRI_k2KZgOM` | Viktor_Axelsen_Jonatan_Christie_YONEX_Thailand_O | `d003144c5bf1dfaa` | 3035 s | 30.0 | 1280x720 | h264 | PASS | LICENSE_BLOCKED |
| ShuttleSet | `yt_OzRtd3D0hEo` | Viktor_Axelsen_Liew_Daren_TOYOTA_THAILAND_OPEN_2 | `57d215398175c9b6` | 3315 s | 30.0 | 1280x720 | h264 | PASS | LICENSE_BLOCKED |
| ShuttleSet | `yt_IuXmsimDOW8` | Viktor_Axelsen_Ng_Ka_Long_Angus_YONEX_Thailand_O | `674c2bd424758404` | 3820 s | 30.0 | 1280x720 | h264 | PASS | LICENSE_BLOCKED |
| BadmintonDB | `yt_YKjJVB3d860` | 2018-27-2R16-MS-Anthony Sinisuka GINTING (INA)-K | `7390568c85d4447d` | 3500 s | 25.0 | 1280x720 | h264 | REVIEW | LICENSE_BLOCKED |
| BadmintonDB | `yt_3mMzr0Rc94c` | 2018-38-5F-MS-Anthony Sinisuka GINTING (INA)-Ken | `78de04625ec10ec6` | 4967 s | 25.0 | 1280x720 | h264 | REVIEW | LICENSE_BLOCKED |
| BadmintonDB | `yt_KDRdcHx3dmI` | 2019-04-3QF-MS-Anthony Sinisuka GINTING (INA)-Ke | `45c8aec3050bd86b` | 3184 s | 25.0 | 1280x720 | h264 | REVIEW | LICENSE_BLOCKED |
| BadmintonDB | `yt_KkwNopIQkP4` | 2019-15-5F-MS-Anthony Sinisuka GINTING (INA)-Ken | `458fbd6410c899ae` | 5588 s | 25.0 | 1280x720 | h264 | REVIEW | LICENSE_BLOCKED |
| BadmintonDB | `yt_1kZwH8SU4BQ` | 2019-20-6SF-MS-Anthony Sinisuka GINTING (INA)-Ke | `6b190594a84c7325` | 4844 s | 25.0 | 1280x720 | h264 | REVIEW | LICENSE_BLOCKED |
| BadmintonDB | `yt_YfyTSydRknQ` | 2019-30-3QF-MS-Anthony Sinisuka GINTING (INA)-Ke | `4b656d5e4e1d16a6` | 5955 s | 25.0 | 1280x720 | h264 | REVIEW | LICENSE_BLOCKED |
| BadmintonDB | `yt_zPAuJIkpR3k` | 2019-38-5F-MS-Anthony Sinisuka GINTING (INA)-Ken | `92090605dab221e3` | 6573 s | 25.0 | 1280x720 | h264 | REVIEW | LICENSE_BLOCKED |
| BadmintonDB | `yt_MkBe-khRTNs` | 2019-43-3QF-MS-Anthony Sinisuka GINTING (INA)-Ke | `2c64ac73bb4931b1` | 2786 s | 50.0 | 1280x720 | h264 | REVIEW | NEEDS_HUMAN_RIGHTS_REVIEW |
| BadmintonDB | `yt_-vBEdAfSX4w` | 2019-50-5F-MS-Anthony Sinisuka GINTING (INA)-Ken | `92ab3cad9457b28f` | 6751 s | 25.0 | 1280x720 | h264 | REVIEW | LICENSE_BLOCKED |
| BFMD | `KAPAL-API-Indonesia-Open-2025-Anders-Ant` | - | `bacad333eac979ca` | 4865 s | 30.0 | 1280x720 | h264 | PASS | LICENSE_BLOCKED |
| BFMD | `KAPAL-API-Indonesia-Open-2025-Chou-Tien-` | - | `27e848072e9bbf2a` | 4155 s | 30.0 | 1280x720 | h264 | PASS | LICENSE_BLOCKED |
| BFMD | `KAPAL-API-Indonesia-Open-2025-Shi-Yu-Qi-` | - | `a6215524493bc9bb` | 4690 s | 30.0 | 1280x720 | h264 | PASS | LICENSE_BLOCKED |
| BFMD | `PETRONAS-Malaysia-Open-2025-Kodai-Naraok` | - | `9cec8cc5432e2f30` | 4135 s | 30.0 | 1280x720 | h264 | PASS | LICENSE_BLOCKED |
| BFMD | `PETRONAS-Malaysia-Open-2025-Shi-Yu-Qi-CH` | - | `251a7b61db3eff99` | 3215 s | 30.0 | 1280x720 | h264 | PASS | LICENSE_BLOCKED |
| BFMD | `PETRONAS-Malaysia-Open-2025-Shi-Yu-Qi-CH` | - | `c328441670a207c1` | 4490 s | 30.0 | 1280x720 | h264 | PASS | LICENSE_BLOCKED |
| BFMD | `VICTOR-China-Open-2025-Chou-Tien-Chen-TP` | - | `85301b979d0e97c0` | 3420 s | 30.0 | 1280x720 | h264 | PASS | LICENSE_BLOCKED |
| BFMD | `VICTOR-China-Open-2025-Shi-Yu-Qi-CHN-3-v` | - | `40fe3ba967842e0b` | 4965 s | 30.0 | 1280x720 | h264 | PASS | LICENSE_BLOCKED |
| BFMD | `VICTOR-China-Open-2025-Wang-Zheng-Xing-C` | - | `131a35fbee859561` | 3665 s | 30.0 | 1280x720 | h264 | PASS | LICENSE_BLOCKED |
| BFMD | `YONEX-All-England-Open-2025-Lee-Chia-Hao` | - | `e9d6ba28d2c347fd` | 4805 s | 30.0 | 1280x720 | h264 | PASS | LICENSE_BLOCKED |
| BFMD | `YONEX-All-England-Open-2025-Shi-Yu-Qi-CH` | - | `4dc9559bc6aa44ea` | 4430 s | 30.0 | 1280x720 | h264 | PASS | LICENSE_BLOCKED |
| BFMD | `YONEX-All-England-Open-2025-Shi-Yu-Qi-CH` | - | `a77307da96494986` | 5320 s | 30.0 | 1280x720 | h264 | PASS | LICENSE_BLOCKED |
| BFMD | `PETRONAS-Malaysia-Open-2023-Rankireddy-S` | - | `0d735c13743a9707` | 4793 s | 30.0 | 1280x720 | h264 | REVIEW | LICENSE_BLOCKED |
| BFMD | `PETRONAS-Malaysia-Open-2024-Liang-Wang -` | - | `f783eb5ebf6fff6f` | 4465 s | 30.0 | 1280x720 | h264 | REVIEW | LICENSE_BLOCKED |
| BFMD | `VICTOR-China-Open-2024-Fikri-Marthin-INA` | - | `e4e0e7e43f684201` | 3160 s | 30.0 | 1280x720 | h264 | REVIEW | LICENSE_BLOCKED |
| BFMD | `VICTOR-China-Open-2024-Fikri-Marthin-INA` | - | `06379866ccbde0fb` | 3140 s | 30.0 | 1280x720 | h264 | REVIEW | LICENSE_BLOCKED |
| BFMD | `VICTOR-China-Open-2024-Goh-Izzuddin-MAS-` | - | `29b2e50ed85409a2` | 4635 s | 30.0 | 1280x720 | h264 | REVIEW | LICENSE_BLOCKED |
| BFMD | `VICTOR-China-Open-2024-Ong-Teo-MAS-vs.-A` | - | `27b9a33503d611c1` | 4050 s | 30.0 | 1280x720 | h264 | REVIEW | LICENSE_BLOCKED |
| BFMD | `VICTOR-China-Open-2024-Ong-Teo-MAS-vs.-H` | - | `201a44e91850e5d5` | 3205 s | 30.0 | 1280x720 | h264 | REVIEW | LICENSE_BLOCKED |

## Not acquired

| dataset | match | status | reason | required action |
|---|---|---|---|---|
| ShuttleSet | Hans-Kristian_Solberg_Vittinghus_Lee_Cheuk_Yu_TOYO | DOWNLOAD_FAILED | [download] Got error: 17192 bytes read, 10195468 more expected. Giving up after 5 retries | retry; if persistent, the reference may be dead and the match stays an |
| ShuttleSet | Viktor_Axelsen_Anthony_Sinisuka_Ginting_YONEX_Thai | DOWNLOAD_FAILED | ERROR: [youtube] HTBf9wFL0mk: Video unavailable | retry; if persistent, the reference may be dead and the match stays an |
| ShuttleSet | NG_Ka_Long_Angus_SHI_Yu_Qi_Thailand_Masters_2020_S | MISSING_SOURCE_VIDEO | the dataset publishes no video reference for this match. A video is never guessed: a simil | supply the exact source video the annotators used, or leave this match |

## Not acquired, and why

| match | cause |
|---|---|
| Hans-Kristian_Solberg_Vittinghus_Lee_Cheuk_Yu_TOYOTA_THAILAN | NETWORK - the transfer broke off; retried once, failed again |
| Viktor_Axelsen_Anthony_Sinisuka_Ginting_YONEX_Thailand_Open_ | DEAD_REFERENCE - the published URL no longer serves a video |

Transient failures were retried **once**, with the same ordinary request; a 401/403 or throttling was never worked around. A dead reference is not retried - the dataset's published source no longer exists, and a substitute is never guessed.

Every stage is resumable and incremental:

```
python scripts/acquire_broadcast_videos.py --dataset ShuttleSet   # skips completed, resumes .part
.venv313/Scripts/python.exe scripts/verify_broadcast_alignment.py  # only new sha256s
python scripts/build_production_stroke_manifest.py
python scripts/report_phase4.py
```

**The rights outcome cannot change as a result.** 41 of 41 ShuttleSet downloads were BWF TV uploads. `rights_from_evidence()` can only ever return `LICENSE_BLOCKED` or `NEEDS_HUMAN_RIGHTS_REVIEW`; it has no path to `RIGHTS_CLEARED` - a property of the code, pinned by a test, not an expectation about uploaders.

## Storage

50 files downloaded this phase, 26.3 GB, under `data/raw/broadcast/<dataset>/<video_id>/` with `source.mp4`, `source_metadata.json`, `download_metadata.json`, `checksum.json` and `provenance.json`. Nothing was overwritten.
