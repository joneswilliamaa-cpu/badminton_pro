# Serve source download results (brief section 6)

Only what was actually downloaded is listed as downloaded. Hashes are of the bytes on disk.

| Source | URL | File | Bytes | SHA256 | Codec | FPS | Resolution | Duration s | Decoder | Note |
|---|---|---|---|---|---|---|---|---|---|---|
| FineBadminton-20K | https://huggingface.co/datasets/Moujuruo/Finebadminton-20K/resolve/main/videos/0068.mp4 | badminton_dataset/raw/finebadminton/videos/0068.mp4 | 551613635 | ef422ac8930d248beb8f7d5d75ae7e3540138e182039e1e05219af2d0cc3ceb6 | h264 | 30.0 | 1280x720 | 4130.0 | DECODES | publisher LFS sha256 matches: True |
| VideoBadminton | https://drive.google.com/file/d/1KW5Q8Hd8-J75FdnehMjHw1WvdXDv1UxB/view | badminton_dataset/raw/videobadminton/VideoBadminton_Dataset.zip | 1405437981 | 1adc129c688029296dba12c14d9b6adf7272faf6c02d78e405d2f80334eee645 | h264 (clips) | see clips | see clips | n/a | archive opens | 7822 clips |
| Fine-Badminton (Zenodo) | https://zenodo.org/records/20292976/files/Fine-Badminton.zip?download=1 | Fine-Badminton.zip | 6455837331 | a3518f52d66dd6c5d2b01ce1347de8e589516ccc24a72aae818fea64e0b04439 | h264 (videos) | see videos | see videos | see videos | archive opens | md5 matches record: True |

## VideoBadminton serve clips

| Class | In archive | Decodable | Empty (262-byte) | FPS | Resolution | Frames | >=31 frames |
|---|---|---|---|---|---|---|---|
| Short Serve | 881 | 880 | 1 | {'30.0': 860, '23.0': 20} | {'1280x720': 880} | {'n': 880, 'p10': 20, 'p25': 22, 'median': 24.5, 'p75': 27, 'p90': 34} | 128 |
| Long Serve | 991 | 990 | 1 | {'30.0': 965, '23.0': 25} | {'1280x720': 990} | {'n': 990, 'p10': 41, 'p25': 47, 'median': 53.0, 'p75': 57, 'p90': 61} | 962 |

The paper states capture at 60 fps and 1280x960; the released clips measure the fps and resolution above.

## Fine-Badminton (Zenodo) videos

| File | Bytes | SHA256 | Codec | FPS | Resolution | Frames | Duration s | Decoder |
|---|---|---|---|---|---|---|---|---|
| 2011 OSIM BWF World Superseries Finals-MS-MS - Group A-Chong Wei Lee vs. Peter Hoeg Gade.mp4 | 502723575 | 2b8095bfdc3d9e7b89242667badc21e38abe4ca0a98cd014b0540364a1d5c6ff | h264 | 25.0 | 1280x720 | 62401 | 2496.04 | DECODES |
| 2011 OSIM BWF World Superseries Finals-MS-MS - Group B-Dan Lin vs. Kenichi Tago.mp4 | 658134893 | 8ac4dfb7b7cb045bb975c05827033588766e491b26402a5388a9b4507d5f0d81 | h264 | 25.0 | 1280x720 | 73262 | 2930.48 | DECODES |
| 2014 THE STAR AUSTRALIAN BADMINTON OPEN-F-MS-Lin Dan (CHN) VS Simon Santoso (INA).mp4 | 740263668 | 8b9cac6f911b60cf3240f8426c96d55d4af931017af0c665e59002a4e54a15ed | h264 | 25.0 | 1280x720 | 142222 | 5688.88 | DECODES |
| SF - 2014 China Open -  Lin Dan vs Chou Tien Chen.mp4 | 394242706 | 33a3ba4819650ec444ea3b562580323dbe621727a059281c31929752f4a8f211 | h264 | 25.0 | 1280x720 | 79469 | 3178.76 | DECODES |
| TOTAL BWF World Championships 2017 _ Badminton F M3-MS _ Lin Dan vs Viktor Axelsen.mp4 | 1055036097 | 80d9c5be022baef9ce57773cbadfb28647d8e11c651fc4528eec5d8e7b32c4b7 | h264 | 25.033 | 1280x720 | 120015 | 4794.28 | DECODES |
| [1080P] Lee Chong Wei vs Kento Momota - 2018 Badminton Asian Championship Semi Final.mp4 | 549902021 | d3b2f63cc237ebb3f22944e12f95f8776e5a2a1031a1568f4a784e583c3e6d69 | h264 | 29.97 | 1280x720 | 94861 | 3165.2 | DECODES |
| [4K50FPS] BEST MS MATCH！Lin Dan vs Lee Chong Wei _ 2011 World Championships.mp4 | 231500744 | b210dc39a219d5ec5bb87ef980f5bce0d3ed1ebf1234d21d5342b24273a1f913 | h264 | 25.0 | 1280x720 | 32651 | 1306.04 | DECODES |
| [Full] Badminton Lin Dan vs Lee Chong Wei 2010 Asian Games MS Final.mp4 | 949085147 | 3857ef3cdd5e52b2badb5c0fc1432cc5359ed9a3df8e08036988be59baf9d5a2 | h264 | 25.0 | 1280x720 | 130420 | 5216.8 | DECODES |
| [HD] SF - 2014 Asian Games - MS - LIN Dan vs LEE Chong Wei (1).mp4 | 1005565902 | a70c12f0c1ecbc21ff27ad212bbe6a87c6cff76b0a4874c7cf735158acac4aa1 | h264 | 25.0 | 1280x720 | 118201 | 4728.04 | DECODES |
| videoplayback (1) copy.mp4 | 380505329 | e3209edc70f0ede17378609a5d7d254e5f17636d0aea7e13ff23300d27c4c17f | h264 | 25.0 | 636x360 | 127201 | 5088.04 | DECODES |

## Not downloaded, and why

- VideoBadminton: only the two serve classes were extracted from the archive; the other 16 classes were counted from the archive listing.
- FineBadminton-20K: 69 further full-match videos (43.4 GB) - the mechanism is proven by the sample; bulk download is not needed for this audit.
- ShuttleSet22, S2: no video is published.
- TemPose, Badminton-hit-detection: no data is released.
- BAR: IEEE DataPort files require a login this audit does not have.
