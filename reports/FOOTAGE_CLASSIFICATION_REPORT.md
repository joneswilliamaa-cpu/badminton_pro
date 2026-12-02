# Footage classification report

For the project owner and whoever reviews data rights. Generated 2026-11-10T18:36:16+00:00 from the registry.

**No status was set from a file name alone.** A name was used only to look the file up in an evidence record. Where that lookup failed, the file is UNKNOWN_PROVENANCE. The evidence for each collection is listed in `config/asset_collections.json`.

## 1. Evidence used

| Record | What it decides |
| --- | --- |
| `dataset/BFMD_data/Badminton_video_list.csv` | BFMD: the channel of each video (all 19 'BWF TV') |
| `dataset/BFMD_data/README.md` | 'Video copyright belongs to BWF TV; do not redistribute' |
| `dataset/BFMD_data/_toplevel_download_record.json` | BFMD package file hashes |
| `reports/bfmd_rights_assessment.json` | the BFMD rights determination |
| `config/video_dedup_registry.json` | earlier SHA-256 of 74 videos (corroborates the new hashes) |
| `config/stroke_video_rights_registry.json` | operator videos: container 'BWF TV' tags, rights states |
| `validation_external/inventory.json` | uploads and validation copies, by SHA-256 |
| `reports/phase5c/video_identity.json` | FineBadminton and Fine-Badminton hashes; same-broadcast pairs |
| `config/serve_source_registry.json` | dataset-level licence statements (FineBadminton-20K, VideoBadminton) |
| `config/dataset_attributions.json` | the four Roboflow sets: licence and content status |
| `config/third_party_components.json` | licence records |
| `badminton_dataset/reports/frame_extraction_report.json` | every extracted frame comes from a BFMD video |
| `config/model_training_dependencies.json` | checkpoint to training data |

**Hashes checked against earlier records:**

- **yt-dlp downloads:** all 50 completed downloads in `data/raw/broadcast` match the `checksum.json` written at download time.
- **The unfinished download:** one `.part` file has no checksum. Its yt-dlp record names the channel 'BWF TV', so it is RESTRICTED_BROADCAST, flagged `hash_unconfirmed`.
- **BFMD:** all 19 videos match the hashes recorded earlier in `config/video_dedup_registry.json`.

## 2. Counts, sizes and aggregate hashes by category

| Category | Kind | Files | Size | Aggregate SHA-256 |
| --- | --- | ---: | ---: | --- |
| RESTRICTED_BROADCAST | video | 117 | 67.39 GB | `6a5a4e08e8b24446b1c9ec7d22fe5950afa0f1259909689658fa73bd291f0d32` |
| RESTRICTED_BROADCAST | image | 11317 | 2.28 GB | `ca3ace9771030e9371be192994b5d61e622b64a827370b27c594fb91b3b76f5e` |
| RESTRICTED_BROADCAST | archive | 1 | 6.46 GB | `6e0673cbf92f690027ea8d5e080dc36df44e26bed4b4bf03e1430ce1833a2bf0` |
| RESEARCH_ONLY | video | 1872 | 393.71 MB | `55c958d78d3b695e3ff362148fc5463cf18c202af9a4d7b6751510f045436db4` |
| RESEARCH_ONLY | archive | 12564 | 2.37 GB | `efb621bb037298bb9fba55058189ce8b6a99a6f48dbe16fdd8a25e504ea7e498` |
| RESEARCH_ONLY | checkpoint | 96 | 1.01 GB | `7e8380f260b2cc3f78d32db3e83cf218aab35408ddc1431621696f528bfd32ca` |
| RESEARCH_ONLY | feature | 131 | 1.09 GB | `842cf6e2b54f082c55e08313a25ad48935fe292bddfe75e549b7da6b338ff13a` |
| LICENSED_DATASET | image | 8314 | 460.07 MB | `32fc2f7d245161ef18503747c5ff1402ff33a9198cd88fd69c4873743f02e722` |
| UNKNOWN_PROVENANCE | video | 39 | 1.63 GB | `f2bba1a47d87baa2db73cc43baf42d99124eedcc24b54e817e053b29c78df3b3` |
| UNKNOWN_PROVENANCE | image | 2842 | 581.27 MB | `385e80710ce4b107ea8351b3626be6aa71cdd2b9c44ba4c549b22e02a8347c29` |
| UNKNOWN_PROVENANCE | archive | 57 | 15.53 MB | `b9da728b9917357344dc8e151f308e386cb57e7e2657b82c2ffa173f61fb2473` |
| UNKNOWN_PROVENANCE | feature | 187 | 25.78 MB | `19a5a81d64b1427df0ea01e9145637b7eb598513b5e35acb568adbeaf857904b` |
| NEEDS_LEGAL_REVIEW | video | 1 | 504.43 MB | `865fbc74ded6e89898414257a69f6ab945f7124f5d7506b44bd1fc1cb3715405` |
| NEEDS_LEGAL_REVIEW | image | 131702 | 4.67 GB | `34f49cd806fd05547e3227d1173f49e0aa6e05d89f835161aaa73489b90340b6` |
| NEEDS_LEGAL_REVIEW | checkpoint | 50 | 13.67 GB | `de1baac134055f3ae66bc51c25adf394912da8219bd18c6ab1ff8a453a153133` |

## 3. Restricted broadcast footage, file by file

The due-diligence audit's B-05 reported "14.94 GB of BWF broadcast video in-tree". That figure is the whole `dataset/BFMD_data` folder:

- **13.11 GB is the 19 BFMD videos** (quarantined);
- 1.83 GB is the annotations (preserved, not quarantined).

The scan found **six more restricted collections**. In total, restricted broadcast footage is **67.39 GB in 117 videos**, plus 11,317 extracted BFMD frames and the Fine-Badminton archive.

| Collection | Videos | Size | Why restricted |
| --- | ---: | ---: | --- |
| `broadcast-downloads` | 50 | 25.93 GB | yt-dlp source.info.json: channel 'BWF TV'; SHA-256 matches checksum.json |
| `finebadminton20k-videos` | 29 | 19.88 GB | dataset statement: videos 'officially released by the Badminton World Federation (BWF) on YouTube' |
| `bfmd-videos` | 19 | 13.11 GB | Badminton_video_list.csv: channel 'BWF TV' for each file; SHA-256 matches video_dedup_registry |
| `fine-badminton-zenodo` | 10 | 6.47 GB | inventory: 'video = BWF broadcast, no rights grant found' (one: 'broadcast of unknown origin') |
| `external-validation-footage` | 5 | 1.57 GB | hash-keyed records: BWF TV container tags, BFMD doubles, a TV stream |
| `dashboard-uploads` | 4 | 425.24 MB | hash-keyed records: BWF TV container tag, Olympic broadcast, TV stream, broadcast scoreboard |

### 3.1 Every restricted broadcast video

| Asset | Path | Size | SHA-256 | Source URL |
| --- | --- | ---: | --- | --- |
| `asset_3286ab154cfcb045` | `badminton_dataset/raw/fine_badminton_zenodo/extract/videos/2011 OSIM BWF World Superseries Finals-MS-MS - Group A-Chong Wei Lee vs. Peter Hoeg Gade.mp4` | 502.72 MB | `2b8095bfdc3d9e7b89242667badc21e38abe4ca0a98cd014b0540364a1d5c6ff` | - |
| `asset_66de922977a0fd82` | `badminton_dataset/raw/fine_badminton_zenodo/extract/videos/2011 OSIM BWF World Superseries Finals-MS-MS - Group B-Dan Lin vs. Kenichi Tago.mp4` | 658.13 MB | `8ac4dfb7b7cb045bb975c05827033588766e491b26402a5388a9b4507d5f0d81` | - |
| `asset_e2ddacc65ffc46c2` | `badminton_dataset/raw/fine_badminton_zenodo/extract/videos/2014 THE STAR AUSTRALIAN BADMINTON OPEN-F-MS-Lin Dan (CHN) VS Simon Santoso (INA).mp4` | 740.26 MB | `8b9cac6f911b60cf3240f8426c96d55d4af931017af0c665e59002a4e54a15ed` | - |
| `asset_341ec24c400bc437` | `badminton_dataset/raw/fine_badminton_zenodo/extract/videos/SF - 2014 China Open -  Lin Dan vs Chou Tien Chen.mp4` | 394.24 MB | `33a3ba4819650ec444ea3b562580323dbe621727a059281c31929752f4a8f211` | - |
| `asset_1e0f8c448d4859eb` | `badminton_dataset/raw/fine_badminton_zenodo/extract/videos/TOTAL BWF World Championships 2017 _ Badminton F M3-MS _ Lin Dan vs Viktor Axelsen.mp4` | 1.06 GB | `80d9c5be022baef9ce57773cbadfb28647d8e11c651fc4528eec5d8e7b32c4b7` | - |
| `asset_f6ab058af381cacb` | `badminton_dataset/raw/fine_badminton_zenodo/extract/videos/[1080P] Lee Chong Wei vs Kento Momota - 2018 Badminton Asian Championship Semi Final.mp4` | 549.90 MB | `d3b2f63cc237ebb3f22944e12f95f8776e5a2a1031a1568f4a784e583c3e6d69` | - |
| `asset_07b2e154388949f0` | `badminton_dataset/raw/fine_badminton_zenodo/extract/videos/[4K50FPS] BEST MS MATCH！Lin Dan vs Lee Chong Wei _ 2011 World Championships.mp4` | 231.50 MB | `b210dc39a219d5ec5bb87ef980f5bce0d3ed1ebf1234d21d5342b24273a1f913` | - |
| `asset_d82160d5d97b2ac2` | `badminton_dataset/raw/fine_badminton_zenodo/extract/videos/[Full] Badminton Lin Dan vs Lee Chong Wei 2010 Asian Games MS Final.mp4` | 949.09 MB | `3857ef3cdd5e52b2badb5c0fc1432cc5359ed9a3df8e08036988be59baf9d5a2` | - |
| `asset_263880b3d52eaf6a` | `badminton_dataset/raw/fine_badminton_zenodo/extract/videos/[HD] SF - 2014 Asian Games - MS - LIN Dan vs LEE Chong Wei (1).mp4` | 1.01 GB | `a70c12f0c1ecbc21ff27ad212bbe6a87c6cff76b0a4874c7cf735158acac4aa1` | - |
| `asset_fdc6540c21eed813` | `badminton_dataset/raw/fine_badminton_zenodo/extract/videos/videoplayback (1) copy.mp4` | 380.51 MB | `e3209edc70f0ede17378609a5d7d254e5f17636d0aea7e13ff23300d27c4c17f` | - |
| `asset_b32e4d128e822896` | `badminton_dataset/raw/finebadminton/videos/0001.mp4` | 653.91 MB | `3ff3e2e41a37ffb2533b55df15cdf62157c96e8c9aa2e44f5b95b5394e4a5be7` | - |
| `asset_9bb29d8a16f299df` | `badminton_dataset/raw/finebadminton/videos/0003.mp4` | 887.53 MB | `caf1434a2fe82b563b2c82cff2128620b8c075fdba5323c488d3a16c8821d337` | - |
| `asset_a9d7af6553e09e6e` | `badminton_dataset/raw/finebadminton/videos/0005.mp4` | 716.65 MB | `84a18b373a516f4ded28d5f902d318a627b7066445393606c9e5bf47fe314f92` | - |
| `asset_75c3b6308420167d` | `badminton_dataset/raw/finebadminton/videos/0012.mp4` | 575.78 MB | `13f1f96c80e3ee222b6e2225768a9fddebbe21dedf0ebf1b94825b9fb9dc2549` | - |
| `asset_7f095b8e25e8cd21` | `badminton_dataset/raw/finebadminton/videos/0017.mp4` | 826.61 MB | `a0528e64a80e82f3d724235cdbd6b8e83bba29614ec7c6050da622efb040e096` | - |
| `asset_c84a7b0251bc689a` | `badminton_dataset/raw/finebadminton/videos/0022.mp4` | 429.41 MB | `05a6eaa965acaecf42f4dea53597e9bb3b287b18e13a39fc2f0c940b42306e2c` | - |
| `asset_5275e200126ff556` | `badminton_dataset/raw/finebadminton/videos/0025.mp4` | 338.86 MB | `b1ee3f15353a75f2ea60cd9b92e54c6c7c9a90b881c8bdb3bc64c3d80c4c0cf7` | - |
| `asset_1c3f476f083a7aec` | `badminton_dataset/raw/finebadminton/videos/0028.mp4` | 375.81 MB | `90b7d451249e52c70f08216b9c2189bf01060ef71f5dccf07a94bbf47d9baf45` | - |
| `asset_13432b464b6878ca` | `badminton_dataset/raw/finebadminton/videos/0033.mp4` | 646.89 MB | `65c73bbfe53f610240d06f397aaa15d65cba93421d0bc202fcef701ee12216f3` | - |
| `asset_25d6d0a8863855ea` | `badminton_dataset/raw/finebadminton/videos/0034.mp4` | 1.16 GB | `4bed7c364181057e9ee8b91faa4282b966197b62053883bf1cc99038e81f470b` | - |
| `asset_08c8357940067a92` | `badminton_dataset/raw/finebadminton/videos/0036.mp4` | 615.96 MB | `5562eb695d217d2b2beb316cd7de690b2f47c2a881faa11b96061d894b69f63c` | - |
| `asset_ab7eb42e9f3f1e55` | `badminton_dataset/raw/finebadminton/videos/0038.mp4` | 607.37 MB | `ab5603cfd1a150d7c3c3d9d937ddb051ccabc6c3476879abbc79f7c0216a2fce` | - |
| `asset_6a14b25eba23592f` | `badminton_dataset/raw/finebadminton/videos/0039.mp4` | 547.73 MB | `e6ed08d54ee822232a130cdc5853995e59879e32e757cf72928e198760d532c0` | - |
| `asset_6355093a889ecb92` | `badminton_dataset/raw/finebadminton/videos/0042.mp4` | 1.14 GB | `295bf958f2d044db727cd3a03cf2a01896d51cd9f9db1693025029d66eb47872` | - |
| `asset_2fb061ff1ea5fb7a` | `badminton_dataset/raw/finebadminton/videos/0043.mp4` | 654.28 MB | `1737f2229a760efcf55a99d1ea73633b5425a0619abef4406bd0ddeddb7ca1ee` | - |
| `asset_5c59664e254e0984` | `badminton_dataset/raw/finebadminton/videos/0049.mp4` | 552.56 MB | `faca22d830718e969799ea8152bd6382ceae61d6a3cefb2ecc9b2a7cbee7edf5` | - |
| `asset_e62d301911f0f907` | `badminton_dataset/raw/finebadminton/videos/0050.mp4` | 733.21 MB | `ccb93fdcc8833b35031fc677eab6e18fa53defd19b50cafc408e41db4efd7720` | - |
| `asset_1dd10a0e2c96fc87` | `badminton_dataset/raw/finebadminton/videos/0052.mp4` | 647.18 MB | `63bdc971e6fc15a776808b3db23d00b29ead6f8b609c11094a43f7597be083c5` | - |
| `asset_caf9d362168901b9` | `badminton_dataset/raw/finebadminton/videos/0053.mp4` | 690.89 MB | `ab115752e0f56d1232b36395ef011b024eb16c81f196f110bfcc07ba30fffdc5` | - |
| `asset_efcb7fa464a418c3` | `badminton_dataset/raw/finebadminton/videos/0054.mp4` | 834.41 MB | `30328e2cf0639c744c9ede5da80e550fbb32b7a79ee09e1e75020942f915e762` | - |
| `asset_334f4efb617fcd77` | `badminton_dataset/raw/finebadminton/videos/0055.mp4` | 748.04 MB | `f10bf49908a9706365cadca85b2ee2ab0aa877c618a1fb58331ef961e439ffc0` | - |
| `asset_9102e91940430b8d` | `badminton_dataset/raw/finebadminton/videos/0057.mp4` | 958.38 MB | `fd0223011801d6f0f23513d1b900c41458988cea8ee7d476a91407cb6a375794` | - |
| `asset_f0b65b77096dfc5d` | `badminton_dataset/raw/finebadminton/videos/0059.mp4` | 674.32 MB | `37da6616bdedab1a0874b78096cad569fd64eb18e3f66d6ad8d08a812c260235` | - |
| `asset_9383169bd6dca38e` | `badminton_dataset/raw/finebadminton/videos/0062.mp4` | 652.04 MB | `4adea9c472d77ec23a38a712e1e4703ba7abc2efc3f40c81a2420a341c81d658` | - |
| `asset_a6fc082b2a0e0a20` | `badminton_dataset/raw/finebadminton/videos/0063.mp4` | 708.76 MB | `27c86695894940bf7a8a692a402524a078f506476e7b13d9938637ce13e27aee` | - |
| `asset_6cd6566aaa696b81` | `badminton_dataset/raw/finebadminton/videos/0064.mp4` | 748.71 MB | `3352f96f16b84f4a7963bf85c2e48bf49155d3d34be42013f0f4816a4987c4e4` | - |
| `asset_2ec3b82fa38f4382` | `badminton_dataset/raw/finebadminton/videos/0065.mp4` | 724.38 MB | `2df7a5bf8fd52f9add4dabc13fcf0b614efe1428bc44b45501fa071ea660d90b` | - |
| `asset_fd429b760d2484ff` | `badminton_dataset/raw/finebadminton/videos/0068.mp4` | 551.61 MB | `ef422ac8930d248beb8f7d5d75ae7e3540138e182039e1e05219af2d0cc3ceb6` | - |
| `asset_bae592fae9f54925` | `badminton_dataset/raw/finebadminton/videos/0069.mp4` | 477.89 MB | `ff31d10c185a5d58f320be656e89e8eb9da5ff53e5e4e5b3cfc68bf73bee702c` | - |
| `asset_499827f95bc65f7f` | `data/raw/broadcast/BadmintonDB/yt_-vBEdAfSX4w/source.mp4` | 452.16 MB | `92ab3cad9457b28ff6697cb1240042d7fd1e7d15ebb4501ab035971e0fbc800c` | https://www.youtube.com/watch?v=-vBEdAfSX4w |
| `asset_ac5c2c6b68366601` | `data/raw/broadcast/BadmintonDB/yt_1kZwH8SU4BQ/source.mp4` | 378.89 MB | `6b190594a84c73257f33bad9aca2092f703e2f3f3485d011d87624766d672fe7` | https://youtu.be/1kZwH8SU4BQ |
| `asset_79dc6af420b790bc` | `data/raw/broadcast/BadmintonDB/yt_3mMzr0Rc94c/source.mp4` | 330.95 MB | `78de04625ec10ec6d7adaf27bea878ba8bc047b70145915178481a6ad056fc58` | https://www.youtube.com/watch?v=3mMzr0Rc94c |
| `asset_25c391d686aeb3d6` | `data/raw/broadcast/BadmintonDB/yt_KDRdcHx3dmI/source.mp4` | 301.06 MB | `45c8aec3050bd86b23e95d1c2f5ee7eb64b883c363de8801d755360509314a50` | https://www.youtube.com/watch?v=KDRdcHx3dmI |
| `asset_ae12677886c1af5d` | `data/raw/broadcast/BadmintonDB/yt_KkwNopIQkP4/source.mp4` | 553.57 MB | `458fbd6410c899ae032ae2e622e56a15d6837f782b7d0380cd6dae72b6843918` | https://youtu.be/KkwNopIQkP4 |
| `asset_c22ff08defc80b7a` | `data/raw/broadcast/BadmintonDB/yt_YKjJVB3d860/source.mp4` | 336.94 MB | `7390568c85d4447db89491f1865f0a5fb9fee815f4fc9bbd3ccfb0583657c7c8` | https://www.youtube.com/watch?v=YKjJVB3d860 |
| `asset_abfc4e7d5e7f7cf3` | `data/raw/broadcast/BadmintonDB/yt_YfyTSydRknQ/source.mp4` | 529.22 MB | `4b656d5e4e1d16a6294b23efc3b985a5cdfde381d5e3b59f063884a2f8fac809` | https://youtu.be/YfyTSydRknQ |
| `asset_474f87b751dea93b` | `data/raw/broadcast/BadmintonDB/yt_zPAuJIkpR3k/source.mp4` | 467.67 MB | `92090605dab221e3f14af16c1976fa43b9725a9bb9157dfb4d8dc1d388f5bd17` | https://youtu.be/zPAuJIkpR3k |
| `asset_d6a6f7f563921cf2` | `data/raw/broadcast/ShuttleSet/yt_-aOI9_JxoWc/source.mp4` | 334.50 MB | `8ce64390a71c1561599d098157b17ed57c26fcefd1a2a0831684b2818f25b1d1` | https://www.youtube.com/watch?v=-aOI9_JxoWc |
| `asset_e4fd5a8ba2c06c8f` | `data/raw/broadcast/ShuttleSet/yt_32j2Tg64Zbg/source.mp4` | 174.02 MB | `2f81119f059a8dff6deb2ce30ebe9fba559b3c48911406919b3f5db34abda846` | https://www.youtube.com/watch?v=32j2Tg64Zbg |
| `asset_27dd6fc95bec32f1` | `data/raw/broadcast/ShuttleSet/yt_4e3JJ4rvT3Q/source.mp4` | 198.20 MB | `bf8df23b301f2ac8c5a7ff4d2ee69c346cf4fa7d59e5a75d96c3be6746cc89a0` | https://www.youtube.com/watch?v=4e3JJ4rvT3Q |
| `asset_aaefcd7aaf8d6a9e` | `data/raw/broadcast/ShuttleSet/yt_4rQUHv9oGpI/source.mp4` | 585.95 MB | `59411446be1030d3d8cb429e8970cd2bfe2d8ea89a82f0883b2b1150bb253033` | https://www.youtube.com/watch?v=4rQUHv9oGpI |
| `asset_9f328e171c63cf59` | `data/raw/broadcast/ShuttleSet/yt_5W6txLGZ1Rs/source.mp4` | 352.09 MB | `8719b0df25a5578d77a760176248bbe14bf664f9932187bf2b85bd0f326c0947` | https://www.youtube.com/watch?v=5W6txLGZ1Rs |
| `asset_60966fc5992ace87` | `data/raw/broadcast/ShuttleSet/yt_5kS_a7vS5xI/source.mp4` | 301.33 MB | `2ef7e7e071f192df2ba25ff532f01e0258019ed9f74efb524c153ff1f7a064b7` | https://www.youtube.com/watch?v=5kS_a7vS5xI |
| `asset_7427bd898933b767` | `data/raw/broadcast/ShuttleSet/yt_8E98Gpk-fOM/source.mp4` | 522.98 MB | `08f910dcf1bde070ef7cf59187905d91b110209202984cf7209c68f2e1a0f4f3` | https://www.youtube.com/watch?v=8E98Gpk-fOM |
| `asset_7e5fd07b315e717c` | `data/raw/broadcast/ShuttleSet/yt_8lHAsyRhYYQ/source.mp4` | 601.47 MB | `3fb5811c70da0e1ad50893a7d140911e70c2658cf24539950367b05421b2caab` | https://www.youtube.com/watch?v=8lHAsyRhYYQ |
| `asset_dadc3b7de4ea2c84` | `data/raw/broadcast/ShuttleSet/yt_8u_UHCnYSkk/source.mp4` | 551.65 MB | `8c1e9bba83e5df805f7d54c280549c5a4f8e7d7ec2984a4a0069a326d9cac804` | https://www.youtube.com/watch?v=8u_UHCnYSkk |
| `asset_b329d0ac54a94ae2` | `data/raw/broadcast/ShuttleSet/yt_D27aAZvuRTw/source.mp4` | 655.10 MB | `26857e92bb837fca6e98dc3c54e6dbd9450648b991c890002a68849176ab3755` | https://www.youtube.com/watch?v=D27aAZvuRTw |
| `asset_665e343ecf2ecf96` | `data/raw/broadcast/ShuttleSet/yt_FZPrpoGdyHI/source.mp4` | 495.58 MB | `f20dee8c3438d0a2ff5ac70a6dc52ab5d0f12374a72913d09289226ad60142aa` | https://www.youtube.com/watch?v=FZPrpoGdyHI |
| `asset_e3a20081bc993136` | `data/raw/broadcast/ShuttleSet/yt_G9r400zkkz8/source.mp4` | 411.72 MB | `694c729153ef51eb0f3e35265c6393c07257c117ed79eb97354ec4ea41dc7d00` | https://www.youtube.com/watch?v=G9r400zkkz8 |
| `asset_5c0da78a36e52d48` | `data/raw/broadcast/ShuttleSet/yt_IDSr0z5f52k/source.mp4` | 400.85 MB | `987409c5ee3dcd2b9c9cef435a8acc9b5b616dde37f3607da8f921b886103406` | https://www.youtube.com/watch?v=IDSr0z5f52k |
| `asset_94aca9da932c287c` | `data/raw/broadcast/ShuttleSet/yt_IuXmsimDOW8/source.mp4` | 611.30 MB | `674c2bd424758404a8afa9d83ac25efaedbbfafd5e3d5a05bfcc1649a0aa6cca` | https://www.youtube.com/watch?v=IuXmsimDOW8 |
| `asset_36c392ad3f96c1d3` | `data/raw/broadcast/ShuttleSet/yt_Mawo3l3Hb9E/source.mp4` | 609.14 MB | `52fc13227bcba52d357eb6b0b68fa99c54af45d785b5c2928a358d7a2be48f40` | https://www.youtube.com/watch?v=Mawo3l3Hb9E |
| `asset_46ec6f4d9b74155b` | `data/raw/broadcast/ShuttleSet/yt_NlDrJyQUTSI/source.mp4` | 774.73 MB | `a9cc7fbb2571d52b1a33b95cbe8261efcee1834badf30dabeb4182d684537763` | https://www.youtube.com/watch?v=NlDrJyQUTSI |
| `asset_e5ba62eafbfab578` | `data/raw/broadcast/ShuttleSet/yt_O669aZhH0LI/source.mp4` | 312.32 MB | `8d5bbc888e370491fa1349fc7f07cbe948fe5938af0399e0a5bd810d6fb5f6b1` | https://www.youtube.com/watch?v=O669aZhH0LI |
| `asset_610f8dae5aaf42dc` | `data/raw/broadcast/ShuttleSet/yt_OH6dnTXhZy4/source.mp4` | 635.47 MB | `872d483e4fa2f2f6ce86526dd30a926df2dea723fecea6e9594e4677dd4b0c5e` | https://www.youtube.com/watch?v=OH6dnTXhZy4 |
| `asset_bb76fcafe1db3f15` | `data/raw/broadcast/ShuttleSet/yt_OzRtd3D0hEo/source.mp4` | 593.46 MB | `57d215398175c9b6086661e7fa40d504701c1e9809d6b494bb12f6229cde95cb` | https://www.youtube.com/watch?v=OzRtd3D0hEo |
| `asset_20dab112afecec86` | `data/raw/broadcast/ShuttleSet/yt_ROAnTfC_8zA/source.mp4.part` | 109.05 MB | `c4583f0e277f58984f12fffc16c1a8223f226ff1bc437275dcf705edfe4530ed` | https://www.youtube.com/watch?v=ROAnTfC_8zA |
| `asset_3107f9b554fda2a9` | `data/raw/broadcast/ShuttleSet/yt_RRI_k2KZgOM/source.mp4` | 517.58 MB | `d003144c5bf1dfaaffb1c261c055e9fb9e2f643f2f156f018ca0e6ea449c5dfa` | https://www.youtube.com/watch?v=RRI_k2KZgOM |
| `asset_88cb01ae62d82c0b` | `data/raw/broadcast/ShuttleSet/yt_SYyvDrUgClc/source.mp4` | 1.18 GB | `40be42f792f007a25e4df07bc4c5c385feb896a65876993d02d8cab05e162ca0` | https://www.youtube.com/watch?v=SYyvDrUgClc |
| `asset_0a47235a7f5468f7` | `data/raw/broadcast/ShuttleSet/yt_TXT-qlniM90/source.mp4` | 593.03 MB | `585c3558de66715b4c6528dc383947cd1926b022d8b8a3b9c2ba4957e75b1e2e` | https://www.youtube.com/watch?v=TXT-qlniM90 |
| `asset_b095f9920c897613` | `data/raw/broadcast/ShuttleSet/yt_XYY6YXv6Nss/source.mp4` | 567.86 MB | `25f516fd11bf591b20b6f1861a42a7d77d75521efa1415a855282d0178f4c5fe` | https://www.youtube.com/watch?v=XYY6YXv6Nss |
| `asset_2294ce835ebccfe3` | `data/raw/broadcast/ShuttleSet/yt_XmJ-OdVFQtk/source.mp4` | 702.83 MB | `cac5d0c3ac8339f5b6c2b9f4705f43dbea3de07dbcdf37d0121f681ecfcf97a0` | https://www.youtube.com/watch?v=XmJ-OdVFQtk |
| `asset_9bf760a0c951eb93` | `data/raw/broadcast/ShuttleSet/yt_Y0tCJ6DWXKM/source.mp4` | 388.62 MB | `192671838513603cdf01c4c8d5eb130e42f770225f864350d185da34d4c6bd36` | https://www.youtube.com/watch?v=Y0tCJ6DWXKM |
| `asset_951f02e844b387ee` | `data/raw/broadcast/ShuttleSet/yt_YP8YlZkrQq8/source.mp4` | 1.07 GB | `0a1ccbf2a3af436eb12b6e84b556e745906e8858139afcdc2d1c65792708722e` | https://www.youtube.com/watch?v=YP8YlZkrQq8 |
| `asset_dbcdfe138411d10c` | `data/raw/broadcast/ShuttleSet/yt_YmW83aQFADg/source.mp4` | 415.29 MB | `e01ef97c7dcad8b1b068e93efa687077ca4108b4e40038b0ee00cf586f7ccb9e` | https://www.youtube.com/watch?v=YmW83aQFADg |
| `asset_d2c3ea53eb52f97a` | `data/raw/broadcast/ShuttleSet/yt_boQC4J4E1ZQ/source.mp4` | 283.74 MB | `fb29d856fe7daa03587dc7cf5d14103f74727da9c8857222e733b0efec5615d5` | https://www.youtube.com/watch?v=boQC4J4E1ZQ |
| `asset_46aea1658bb0ae38` | `data/raw/broadcast/ShuttleSet/yt_eugfCRwSBJo/source.mp4` | 314.55 MB | `3cb10ad9b37b0b057cf4429dd50038b1112401e001669ade85559548df195e41` | https://www.youtube.com/watch?v=eugfCRwSBJo |
| `asset_619c3c317b7b33a8` | `data/raw/broadcast/ShuttleSet/yt_gJ_KHu0EC6I/source.mp4` | 499.02 MB | `c26e0cb2e9d8fb275328710dfe7ab23236af5a38eb4649fcb0ada7dd6e74dffc` | https://www.youtube.com/watch?v=gJ_KHu0EC6I |
| `asset_3dbafcdecc65b23b` | `data/raw/broadcast/ShuttleSet/yt_gloiZ_gTJaE/source.mp4` | 541.70 MB | `407be20d3a3f4b04df2574b540aa68fd3fe7befca0d658fd18edf77e3d559dcb` | https://www.youtube.com/watch?v=gloiZ_gTJaE |
| `asset_04a14e8484fa0c28` | `data/raw/broadcast/ShuttleSet/yt_j7_cjmJDYNU/source.mp4` | 973.05 MB | `6c6659cc624e0914178b0465f74d72b4050a57527c57023e911c8f10bded22e2` | https://www.youtube.com/watch?v=j7_cjmJDYNU |
| `asset_72f7209ce0710afc` | `data/raw/broadcast/ShuttleSet/yt_li1sbr6S34g/source.mp4` | 249.25 MB | `97ad8b781d6b7d3679b9868722cd9fc60433459ac697c79fb2e34dfb2fe69ea6` | https://www.youtube.com/watch?v=li1sbr6S34g |
| `asset_e29dce0950973c7c` | `data/raw/broadcast/ShuttleSet/yt_o51ingUOU20/source.mp4` | 539.36 MB | `d0b018b225c02cd18949f9f6cb70d5752e783e11770a032d882b7ab03c2bbb49` | https://www.youtube.com/watch?v=o51ingUOU20 |
| `asset_415932c4cb34d9e6` | `data/raw/broadcast/ShuttleSet/yt_rSK9Qx8LapE/source.mp4` | 592.04 MB | `4103979529a2ad187b0494b8e599d14c5cc2335a7153082ac994edabb5f02cea` | https://www.youtube.com/watch?v=rSK9Qx8LapE |
| `asset_324c00f16b5386f8` | `data/raw/broadcast/ShuttleSet/yt_vfzkc3lFTdM/source.mp4` | 638.54 MB | `95a54e5d917216ddf77b282e89feb2735d7518a203ef0eebe4e7a1b4b9b21ee6` | https://www.youtube.com/watch?v=vfzkc3lFTdM |
| `asset_7dcbec8862e1ead9` | `data/raw/broadcast/ShuttleSet/yt_xhUi2KpmVkI/source.mp4` | 266.75 MB | `4bbc6213663fb1d7173ecb7002c037d76630824333de8017d91f9ca08e09df9f` | https://www.youtube.com/watch?v=xhUi2KpmVkI |
| `asset_8b8479e017be05bf` | `data/raw/broadcast/ShuttleSet/yt_y6QbtrTV-K0/source.mp4` | 216.86 MB | `6586c56e74a7a297bc1a119b052ed384e8ce8805e214d0d8580b2dfdd94e6512` | https://www.youtube.com/watch?v=y6QbtrTV-K0 |
| `asset_e6dd716b6eb740a3` | `data/raw/broadcast/ShuttleSet/yt_yD6WKVqsAKc/source.mp4` | 990.74 MB | `80c20028bb085875e1f134bf25fe58e8f2835d6770003a94233e097937dadcd7` | https://www.youtube.com/watch?v=yD6WKVqsAKc |
| `asset_991cf54b66e8f276` | `data/raw/broadcast/ShuttleSet/yt_yr2JQTdzNjY/source.mp4` | 723.06 MB | `3a2667b9c3412999193a58ebcb0a9ab4556a85d25094b1bcf87c71b1ce103178` | https://www.youtube.com/watch?v=yr2JQTdzNjY |
| `asset_c9e3e6a928737de0` | `data/raw/broadcast/ShuttleSet/yt_yu9oyMXRGHY/source.mp4` | 1.09 GB | `0fc33a1d91c67919a5b013576cb76af56e831c66160e790c8641475e3c8298e5` | https://www.youtube.com/watch?v=yu9oyMXRGHY |
| `asset_6519994a357505e5` | `dataset/BFMD_data/videos/KAPAL-API-Indonesia-Open-2025-Anders-Antonsen-DEN-3-vs.-Chou-Tien-Chen-TPE-6-F.mp4` | 951.11 MB | `bacad333eac979ca3fec0afa8515b2e99dc95dde2393dc3e3cc04856f52b5132` | https://www.youtube.com/watch?v=PSEgVtdtLJ0 |
| `asset_7b67374e4b82cb08` | `dataset/BFMD_data/videos/KAPAL-API-Indonesia-Open-2025-Chou-Tien-Chen-TPE-6-vs.-Kunlavut-Vitidsarn-THA-2-SF.mp4` | 873.69 MB | `27e848072e9bbf2acea81a99bbdc529a5c764fe08c7e71f1ece6f2650bac853a` | https://www.youtube.com/watch?v=ISFs9Gku1LA |
| `asset_fb736f7e167121a3` | `dataset/BFMD_data/videos/KAPAL-API-Indonesia-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Anders-Antonsen-DEN-3-SF.mp4` | 1.01 GB | `a6215524493bc9bb2730d0cd31b5fec44dcfa5f4a442339d2dcb207e1a9fb6c9` | https://www.youtube.com/watch?v=67HGajaYmUM |
| `asset_1f69e0bfd63a3aa6` | `dataset/BFMD_data/videos/PETRONAS-Malaysia-Open-2025-Kodai-Naraok-JPN-8-vs.-Anders-Antonsen-DEN-2-SF.mp4` | 687.41 MB | `9cec8cc5432e2f3095fa8d37262677c7117b4abde8d37cf8d6a418dec03fd7b3` | https://www.youtube.com/watch?v=Bxhh21Rsk0E |
| `asset_9e0065bc04e50847` | `dataset/BFMD_data/videos/PETRONAS-Malaysia-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Anders-Antonsen-DEN-2-F.mp4` | 594.75 MB | `251a7b61db3eff992aff7fb4f9a04149fae9eb135512db21894efb46a7eb34ba` | https://www.youtube.com/watch?v=eKPtHLGFxLE |
| `asset_54bac0783e60b659` | `dataset/BFMD_data/videos/PETRONAS-Malaysia-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Li-Shi-Feng-CHN-7-SF.mp4` | 786.56 MB | `c328441670a207c190fd13b55765c38fda2bb71ff1a789c4f211727d022b5098` | https://www.youtube.com/watch?v=TDn26B6iAjg |
| `asset_851e28cec73373f9` | `dataset/BFMD_data/videos/VICTOR-China-Open-2025-Chou-Tien-Chen-TPE-6-vs.-Shi-Yu-Qi-CHN-3-SF.mp4` | 366.97 MB | `85301b979d0e97c080ba150124ff8c897b3923c8081103b7b2bce1076470919c` | https://www.youtube.com/watch?v=_lcVkJifJnA |
| `asset_f52ec465352180c3` | `dataset/BFMD_data/videos/VICTOR-China-Open-2025-Shi-Yu-Qi-CHN-3-vs.-Wang-Zheng-Xing-CHN-F.mp4` | 547.40 MB | `40fe3ba967842e0b43bdafb3c4e2f5653a5d9b5fb4b921a45ed90b3717281e22` | https://www.youtube.com/watch?v=voPcKnC2KgY |
| `asset_711d36ae5bc356a1` | `dataset/BFMD_data/videos/VICTOR-China-Open-2025-Wang-Zheng-Xing-CHN-vs.-Anders-Antonsen-DEN-2-SF.mp4` | 381.54 MB | `131a35fbee8595619398d55aa5a300c2747efc87d74e453e4657ab95b38be05d` | https://www.youtube.com/watch?v=y-YPKEW5VUs |
| `asset_2d53e32cc180ddac` | `dataset/BFMD_data/videos/YONEX-All-England-Open-2025-Lee-Chia-Hao-TPE-vs.-Alex-Lanier-FRA-SF.mp4` | 919.90 MB | `e9d6ba28d2c347fd903a7b3a8fc1026d98911f43f3b6721592f56e197c99e402` | https://www.youtube.com/watch?v=L7fSFiWnwRk |
| `asset_a29ff503d86a728b` | `dataset/BFMD_data/videos/YONEX-All-England-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Lee-Chia-Hao-TPE-F.mp4` | 496.91 MB | `4dc9559bc6aa44eae6e9825807d204cc7ed365a4052e1cb291ca5a43def60bf0` | https://www.youtube.com/watch?v=rie6e0WhOB8 |
| `asset_52602e52eba77bcc` | `dataset/BFMD_data/videos/YONEX-All-England-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Li-Shi-Feng-CHN-6-SF.mp4` | 1.08 GB | `a77307da9649498688365352a65d0a745d297d9f30c028e4b9543646cb03a443` | https://www.youtube.com/watch?v=wNAPckJigDo |
| `asset_3da2a8231eab0829` | `dataset/BFMD_data/videos_doubles/PETRONAS-Malaysia-Open-2023-Rankireddy-Shetty-IND-7-vs.-Liu-Ou-CHN-QF.mp4` | 890.89 MB | `0d735c13743a97072b7faec43a4d784e9761bfb640847b629e5d29cd7f7e5887` | https://www.youtube.com/watch?v=UCQcM2EuI24 |
| `asset_8e4529c41a97a83b` | `dataset/BFMD_data/videos_doubles/PETRONAS-Malaysia-Open-2024-Liang-Wang -CHN-1-vs.-Rankireddy-Shetty-IND-2-F.mp4` | 572.53 MB | `f783eb5ebf6fff6f4e2fd13e1065eb5158bd7e6609880f9dee3187465863e804` | https://www.youtube.com/watch?v=Bdh0AIT4z-A |
| `asset_4da44472227037d5` | `dataset/BFMD_data/videos_doubles/VICTOR-China-Open-2024-Fikri-Marthin-INA-vs.-Goh-Izzuddin-MAS-7-SF.mp4` | 398.87 MB | `e4e0e7e43f6842019b6339fb342dfa8ac9b1a6caff3cb12d5eb7c828466f6f9c` | https://www.youtube.com/watch?v=Odghx3xGeVs |
| `asset_5782ed851621199b` | `dataset/BFMD_data/videos_doubles/VICTOR-China-Open-2024-Fikri-Marthin-INA-vs.-Kj-r-S-gaard-DEN-8-QF.mp4` | 391.37 MB | `06379866ccbde0fb41ddec77f4caf8162e33076a6a586aa2636b909187e9cae8` | https://www.youtube.com/watch?v=AiJnjYTkl4g |
| `asset_826fae4f63941ce3` | `dataset/BFMD_data/videos_doubles/VICTOR-China-Open-2024-Goh-Izzuddin-MAS-7-vs.-He-Ren-CHN-5-F.mp4` | 569.72 MB | `29b2e50ed85409a2aff5a9577548efebf63bb16675e8015175598cfe5229331e` | https://www.youtube.com/watch?v=J454MmiVIYQ |
| `asset_2575a6b0d3af469d` | `dataset/BFMD_data/videos_doubles/VICTOR-China-Open-2024-Ong-Teo-MAS-vs.-Alfian-Ardianto-INA-4-QF.mp4` | 850.48 MB | `27b9a33503d611c1fa9d36fecaf3bad74d74ce86e7e8c8970a2e4dd0c60719dc` | https://www.youtube.com/watch?v=LBQU9jAN6VU |
| `asset_ab980761799c2b19` | `dataset/BFMD_data/videos_doubles/VICTOR-China-Open-2024-Ong-Teo-MAS-vs.-He-Ren-CHN-5-SF.mp4` | 734.86 MB | `201a44e91850e5d50ba96d305524214b7baca8db87cd2ff843bfa4223e89622c` | https://www.youtube.com/watch?v=PWdChA2gPpc |
| `asset_94d50cc72005f6a1` | `outputs/uploads/3df0dca45e088917c14eee13c5647239.mp4` | 15.01 MB | `3df0dca45e088917c14eee13c56472394d13750e3860ff10447f7bd5d10da0fa` | - |
| `asset_e3f38e96cbd61bac` | `outputs/uploads/6cf5c762e49fe077cf50def1b2784fe6.mp4` | 79.21 MB | `6cf5c762e49fe077cf50def1b2784fe6319c1a1576d13da85a8b437f4738bfb7` | - |
| `asset_196bdd74fd6c8a3f` | `outputs/uploads/a7fda09d8f8d02b9a6f1b23f9626a12e.mp4` | 2.25 MB | `a7fda09d8f8d02b9a6f1b23f9626a12e60b7ca32cee7a4d3afbc0086e97e9620` | - |
| `asset_552fc07436a2d0a3` | `outputs/uploads/c3b748e38dc38936826b72f159feb1db.mp4` | 328.77 MB | `c3b748e38dc38936826b72f159feb1db303f90b6ea4343181014076657923c43` | - |
| `asset_907423c0c6dc580c` | `validation_external/raw/EV-A11.mp4` | 79.21 MB | `6cf5c762e49fe077cf50def1b2784fe6319c1a1576d13da85a8b437f4738bfb7` | - |
| `asset_7568186049339063` | `validation_external/raw/EV-B01.mp4` | 328.77 MB | `c3b748e38dc38936826b72f159feb1db303f90b6ea4343181014076657923c43` | - |
| `asset_dc01229b63dcfb1e` | `validation_external/raw/EV-B02.mp4` | 324.12 MB | `ca977719a32e772c614db60437a626deb902a1b9a5cda198572b5a1f01128675` | - |
| `asset_ed4c63f68cce6e57` | `validation_external/raw/EV-B03.mp4` | 652.69 MB | `5232bc4eab7a7d093261f24cb90501147e402a8c77bbed6f68ea7514255b32e7` | - |
| `asset_686cd4d8c9122cd9` | `validation_external/raw/EV-C01.mp4` | 188.87 MB | `ace52375cd244908bf58dbaf0d7ab82a3b2b361c9afc6e03588f8234107472ef` | - |

## 4. Other video categories

### NEEDS_LEGAL_REVIEW: 1 videos, 504.43 MB

| Asset | Path | Size | SHA-256 | Why |
| --- | --- | ---: | --- | --- |
| `asset_caefc6c60ca7d22d` | `data/raw/broadcast/BadmintonDB/yt_MkBe-khRTNs/source.mp4` | 504.43 MB | `2c64ac73bb4931b109990a330a44485056bbea4a6b986012041290b203424765` | yt-dlp source.info.json: channel='Sudhir Maharaj' uploader='Sudhir Maharaj' |

### UNKNOWN_PROVENANCE: 39 videos, 1.63 GB

| Asset | Path | Size | SHA-256 | Why |
| --- | --- | ---: | --- | --- |
| `asset_05b725296766ed18` | `benchmark/unseen_video/tournament_annotated.mp4` | 22.42 MB | `f985d0b8200e2ab4f8d029c3837614780a2c762ff075df376da01781fce1fe8f` | collection default (unclassified) |
| `asset_566aaa2b30e0806a` | `outputs/_p5b_1uab8w5b/cut.mp4` | 3.32 KB | `c2b0c95eb3e939cfe1b0bc580a95b8a74e73e2fa1036749b58e36aad6c217021` | collection default (unclassified) |
| `asset_32d4ed0335bfcab8` | `outputs/_p5b_tcsc2zwf/cut.mp4` | 3.32 KB | `c2b0c95eb3e939cfe1b0bc580a95b8a74e73e2fa1036749b58e36aad6c217021` | collection default (unclassified) |
| `asset_59cbf0467499f058` | `outputs/annotated/09675ecf84361f561c80f615f2b943b4_375e91bed41b69a0.mp4` | 11.61 MB | `2465109dd91032ee0a1ba1ace96aab8f4baf47372ed8adbe060be362593075ed` | collection default (unclassified) |
| `asset_ff499f74b7df7c5b` | `outputs/annotated/09675ecf84361f561c80f615f2b943b4_fb2e09f0a1cc95c9.mp4` | 6.60 MB | `fadb11dbce75abd3de1e5a13ab7dd35a20219b8a9d8866c67d9a6b140b037f02` | collection default (unclassified) |
| `asset_862a14803b12d59b` | `outputs/annotated/3df0dca45e088917c14eee13c5647239_3c81a75f1b5616f6.mp4` | 8.63 MB | `9527b3b8e38eff2615280d70c57402565d60bee2e0fdfaf272ec568c8b7a587a` | collection default (unclassified) |
| `asset_de74a7182f2bd99e` | `outputs/annotated/6cf5c762e49fe077cf50def1b2784fe6_007d07ebf73076f7.mp4` | 7.26 MB | `93880aa691e4d9b045e76ce7ee070ecb32549e76ac0e92aeb454cd6e4424bb97` | collection default (unclassified) |
| `asset_d1a9245672b78d66` | `outputs/annotated/8a92b8d4b56845d4c996317c43d102ae_a0d289539b7a70e2.mp4` | 12.63 MB | `e512473fcd6338315b48faede4e38587627c8cd99cab4eeabd6b36f85959d4a5` | collection default (unclassified) |
| `asset_8987fc1a0e8c097e` | `outputs/annotated/90b7d451249e52c70f08216b9c2189bf_73f107da1e158823.mp4` | 120.64 MB | `401a8bdf80ac5d638081c82f73809a43f00a19b3bd36c66fa6ba69330a823ebc` | collection default (unclassified) |
| `asset_bc621a79930ef150` | `outputs/annotated/ca977719a32e772c614db60437a626de_e4dc2fd639337ec5.mp4` | 7.70 MB | `381f6497b6f15d12f74e173a1ada98674e3a1055421b8f8b80c34c01cf7dcac5` | collection default (unclassified) |
| `asset_04a0f54fbd664e19` | `outputs/annotated/events_c3b748e38dc38936826b72f159feb1db.mp4` | 55.52 MB | `d0772015a927981d1a955e310059a8c0338f494f7060b444cfe17852787edfb8` | collection default (unclassified) |
| `asset_f44e98e9cdefac65` | `outputs/annotated/test_annot.mp4` | 3.52 MB | `bcd3d57e0941ba090891b1c3df815e5ff4c3e964194035baae90862bcd4c576e` | collection default (unclassified) |
| `asset_c3552a7c761d85a2` | `outputs/court_production_validation/video_tests/Lin_Dan_Vs._Lee_Chong_Wei_-_best_rallies_and_highlights_from/annotated.mp4` | 16.26 MB | `ef6c2e781c79e9d414021c9c56b93a8da094561cf49a7b1c08d9f00858603697` | collection default (unclassified) |
| `asset_63f963a8df75cf67` | `outputs/court_production_validation/video_tests/Pixel_6_Night_video_test_Badminton_Gameplay/annotated.mp4` | 14.00 MB | `9a270f65e52d01a9db6cfd46fea56da832673b25978eaddd67c6f3862ec01f5e` | collection default (unclassified) |
| `asset_63fa72da39918218` | `outputs/court_production_validation/video_tests/s_Ashith_&_Amrutha_-_ALL_INDIA_SENIOR_RANKING_TOURNAMENT_-_T/annotated.mp4` | 38.65 MB | `a9f770226a09d64865ce1d20650d68cba14342f84049a09099473d9df23f487b` | collection default (unclassified) |
| `asset_792145603afb136d` | `outputs/court_video_full/EDWIN JOY _ KERALA STATE SENIOR RANKING BADMINTO_court.mp4` | 46.92 MB | `774e4f5ae80e96da58a63c8443d091bf9d7f6b9118b217b518c6f183bc83e326` | collection default (unclassified) |
| `asset_456721f486547b83` | `outputs/detection_recovery/annotated/baseline_detector.mp4` | 105.95 MB | `dad0ead97f80799b12d379cc0c453c56f2cbb4c08487a7ef9cfe8d23e3930668` | collection default (unclassified) |
| `asset_5ecd5c1c9c9064b4` | `outputs/detection_recovery/annotated/baseline_tracking.mp4` | 125.44 MB | `025c5d4e2c4e0c7cc57c76c176d4b614b729cac61e65ab6faf1f1fe58ccfba32` | collection default (unclassified) |
| `asset_58bcc2abcf7da4e3` | `outputs/detection_recovery/annotated/recovered_tracking.mp4` | 125.33 MB | `7a2c31aaef1c49e32fda58924398a4292b6d6b7a9d02ee16cde15337aa0ba46a` | collection default (unclassified) |
| `asset_d77646dac67e6f13` | `outputs/diagnostics/edwin_720p.mp4` | 25.65 MB | `29aceeb2f100e50e8e9957ad9664bbafa9d47e55a371022cfa7ab16470821875` | collection default (unclassified) |
| `asset_6bc3bc2af9259182` | `outputs/diagnostics/unseen_21_video.mp4` | 12.51 MB | `d41edc4ad84420166206a90e1c76bcf5173450be5033164256ed308522f4055a` | collection default (unclassified) |
| `asset_2e38b0172221cd48` | `outputs/diagnostics/unseen_pixel6.mp4` | 8.54 MB | `fdb75dc6d306e0474e8eb4d3c667829a3abaea80e559552527a7e9d152733588` | collection default (unclassified) |
| `asset_598405a4eb967a3b` | `outputs/edwin_test.mp4` | 44.53 MB | `6a694822bc89ce74ed08c338dea36a2773a5ddc2bb50a8556c521dc0886fb55c` | collection default (unclassified) |
| `asset_a0e0fdff4b460802` | `outputs/integration/YONEX-All-England-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Li-Shi-Feng-CHN-6-SF_endtoend_learned_contacts.mp4` | 88.85 MB | `16a6807000a8285dbd8cb76253517ad5f329f489926afd31221deeaac8b40ed8` | collection default (unclassified) |
| `asset_f1d4eb7e3516c56c` | `outputs/integration/YONEX-All-England-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Li-Shi-Feng-CHN-6-SF_endtoend_rulebased_contacts.mp4` | 87.79 MB | `2122ce0808d9ac3d76429fa2c582495e2dff616fdeee3e61eaa3707997f70991` | collection default (unclassified) |
| `asset_afdef248158dccf6` | `outputs/integration/YONEX-All-England-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Li-Shi-Feng-CHN-6-SF_gtcontacts_components_only.mp4` | 88.95 MB | `38bf9ec6dfdb6e0a0ff90828fd3e195f384e8e4eb9cbf6597cba407957e5d0bc` | collection default (unclassified) |
| `asset_15f4951f4d8d0e95` | `outputs/lindan_all.mp4` | 26.07 MB | `ab83e9799560d0d0c39070f3535aec57611f9a7b038848dc1b477000f2db4571` | collection default (unclassified) |
| `asset_96467ee624208a3b` | `outputs/player_tracking/annotated_video.mp4` | 125.26 MB | `1504a391e5b20eb11707d74b618eb4ed7f64cd0f786e84407deac5444b176f60` | collection default (unclassified) |
| `asset_439557f03d27a31a` | `outputs/uploads/8a92b8d4b56845d4c996317c43d102ae.mp4` | 7.07 MB | `8a92b8d4b56845d4c996317c43d102aee2076b47162b53cd7a223bd09489965a` | validation_external/inventory.json [EV-C03]: unknown - user upload; no participant-consent record |
| `asset_21559ca59f8b66de` | `outputs/uploads/ea675ebaca6c1b955b6d18eb74f7d5ca.mp4` | 6.44 MB | `ea675ebaca6c1b955b6d18eb74f7d5ca0fe833207800bd669074e65ef427578a` | validation_external/inventory.json [EV-C05]: unknown - user upload |
| `asset_155da1b5ce0ce51e` | `outputs/uploads/f274affa4d4f35b1f88e3d781189aefc.mp4` | 271.39 MB | `f274affa4d4f35b1f88e3d781189aefc0c5dbba6f0500656a21f608de6cd4f2d` | config/stroke_video_rights_registry.json [video_4_akshan_shetty]: NONE. Empty 'mdirappl' handler, no title, artist or channel. |
| `asset_3c756ace6b4032d9` | `runs/final.mp4` | 25.93 MB | `1205b787d2b798ebbe096a3dcbfc03f4687a7610e54390eb48122a90130a98ab` | collection default (unclassified) |
| `asset_ea19e048ad30bf4f` | `runs/full.mp4` | 22.46 MB | `3c48b07ead015d73752e3eb6db57af5c59b340bf4c522944a9ef39bbc6df2518` | collection default (unclassified) |
| `asset_927127d56e4e5828` | `runs/night.mp4` | 8.28 MB | `f3d6b3875acdc40b5cb70c79f9653c6e545ba283584712c452ff4e450f24ffd5` | collection default (unclassified) |
| `asset_112ad3d2c7e3719e` | `runs/smoke.mp4` | 2.43 MB | `90e6fb33b56001cd29b82caef693b222534060755a534cff472dbf473fd0bc60` | collection default (unclassified) |
| `asset_dd7eab03d0bb6411` | `runs/tournament.mp4` | 22.67 MB | `7d5edfca21462d0510edaf9188750de65dfc6dac310b6f6529397b477c0b6270` | collection default (unclassified) |
| `asset_fd1325bac81113a9` | `runs/tournament_fixed.mp4` | 13.62 MB | `4164b4ffa0abd8a5eeb7281383b47e3dbe7314be9dfa192cc7113a0a2597e99f` | collection default (unclassified) |
| `asset_1933bb087664aada` | `runs/tournament_masked.mp4` | 13.68 MB | `285404f86204a8822c9fd1b47555e0621a05eeb95cde37447012638091453d5a` | collection default (unclassified) |
| `asset_129e98f7bad223f7` | `validation_external/raw/EV-C02.mp4` | 2.93 MB | `7dde9c2032fcfdcdbcecd74d1f7e1a95210c4482718f0d93dfaf1e11a11d651e` | validation_external/inventory.json [EV-C02]: unknown - no rights or participant-consent record |

### RESEARCH_ONLY: 1872 videos, 393.71 MB

All are VideoBadminton clips (`badminton_dataset/raw/videobadminton/extract`), plus their zip.

- **Licence:** none stated for the data; the paper says it is available "for research purposes".
- **Source of the footage:** not recorded.
- **Not quarantined:** no record says it is broadcast footage. It is still barred from every package.
- **Hashes:** aggregate SHA-256 `55c958d78d3b695e3ff362148fc5463cf18c202af9a4d7b6751510f045436db4`; per-file hashes in `outputs/provenance/hashes/videobadminton.sha256`.

## 5. Images and datasets

| Status | Images | Size | Where |
| --- | ---: | ---: | --- |
| RESTRICTED_BROADCAST | 11317 | 2.28 GB | `bfmd-extracted-frames` 11317 |
| LICENSED_DATASET | 8314 | 460.07 MB | `clean-pose` 4157, `roboflow-pose` 4157 |
| UNKNOWN_PROVENANCE | 2842 | 581.27 MB | `unclassified` 2148, `clean-court-corner` 694 |
| NEEDS_LEGAL_REVIEW | 131702 | 4.67 GB | `rfdetr-shuttle` 74791, `rfdetr-person-only` 23997, `roboflow-shuttle-4sodm` 10750, `clean-badminton-crsqf` 9900, `roboflow-badminton-crsqf` 9900, `roboflow-shuttle-a3n01` 2362, `badminton-dataset-workspace` 1, `external-s2-doubles` 1 |

**The four Roboflow sets** all carry a CC BY 4.0 label. A label is not a clearance:

- **LICENSED_DATASET:** only the pose set, because only its licence was confirmed online. Its third-party content is still NEEDS_REVIEW.
- **NEEDS_LEGAL_REVIEW:** the other three, whose licences were not found online.
- **shuttle.v1i:** its third-party content is BLOCKED (broadcast frames). That is recorded on the collection (`content_rights_status`) and makes the court model a restricted dependency.

**None of the four is quarantined**, because the brief requires them preserved. All are barred from packaging.

## 6. What is quarantined

RESTRICTED_BROADCAST and UNKNOWN_PROVENANCE **media**: video, images and zip archives. Compressed JSON caches (`.jsonl.gz`) are records, not footage; they stay in place, barred from packaging. See `reports/DATASET_CLEANUP_REPORT.md` section 4.

