# External validation provenance

Generated 2026-10-03T13:48 from `outputs/external_validation/`, `validation_external/` and `models/frozen_external_validation/`. Label: **EXPERIMENTAL_EXTERNAL_VALIDATION** - not production validation; production readiness stays with the production gates.

One row per candidate video (`EXTERNAL_VALIDATION_PROVENANCE.csv` has every field). Rights are recorded as found: **no candidate has a verified rights grant or a participant-consent declaration, so none is claimed production-safe.** This validation is model evaluation, not admission to a training corpus.

| id | group | source | file | sha256 | duration | fps | resolution | rights | seen before | leakage |
|---|---|---|---|---|---|---|---|---|---|---|
| EV-A01 | A | Fine-Badminton (Zenodo) | 2011 OSIM BWF World Superseries Finals-MS-MS - G | 2b8095bfdc3d | 2496 s | 25.0 | 1280x720 | annotations CC BY-NC 4.0 (dataset LICENSE); video = BWF broa | referenced in 2 outputs/ file(s) | ACCEPTED |
| EV-A02 | A | Fine-Badminton (Zenodo) | 2011 OSIM BWF World Superseries Finals-MS-MS - G | 8ac4dfb7b7cb | 2930 s | 25.0 | 1280x720 | annotations CC BY-NC 4.0; video = BWF broadcast, no rights g | referenced in 2 outputs/ file(s) | ACCEPTED |
| EV-A03 | A | Fine-Badminton (Zenodo) | 2014 THE STAR AUSTRALIAN BADMINTON OPEN-F-MS-Lin | 8b9cac6f911b | 5689 s | 25.0 | 1280x720 | annotations CC BY-NC 4.0; video = BWF broadcast, no rights g | referenced in 2 outputs/ file(s) | ACCEPTED |
| EV-A04 | A | Fine-Badminton (Zenodo) | SF - 2014 China Open -  Lin Dan vs Chou Tien Che | 33a3ba481965 | 3179 s | 25.0 | 1280x720 | annotations CC BY-NC 4.0; video = BWF broadcast, no rights g | referenced in 2 outputs/ file(s) | ACCEPTED |
| EV-A05 | A | Fine-Badminton (Zenodo) | TOTAL BWF World Championships 2017 _ Badminton F | 80d9c5be022b | 4794 s | 25.033 | 1280x720 | annotations CC BY-NC 4.0; video = BWF broadcast, no rights g | referenced in 2 outputs/ file(s) | ACCEPTED |
| EV-A06 | A | Fine-Badminton (Zenodo) | [1080P] Lee Chong Wei vs Kento Momota - 2018 Bad | d3b2f63cc237 | 3165 s | 29.97 | 1280x720 | annotations CC BY-NC 4.0; video = BWF broadcast, no rights g | referenced in 2 outputs/ file(s) | ACCEPTED |
| EV-A07 | A | Fine-Badminton (Zenodo) | [4K50FPS] BEST MS MATCH！Lin Dan vs Lee Chong Wei | b210dc39a219 | 1306 s | 25.0 | 1280x720 | annotations CC BY-NC 4.0; video = BWF broadcast, no rights g | referenced in 2 outputs/ file(s) | ACCEPTED |
| EV-A08 | A | Fine-Badminton (Zenodo) | [Full] Badminton Lin Dan vs Lee Chong Wei 2010 A | 3857ef3cdd5e | 5217 s | 25.0 | 1280x720 | annotations CC BY-NC 4.0; video = BWF broadcast, no rights g | no | ACCEPTED |
| EV-A09 | A | Fine-Badminton (Zenodo) | [HD] SF - 2014 Asian Games - MS - LIN Dan vs LEE | a70c12f0c1ec | 4728 s | 25.0 | 1280x720 | annotations CC BY-NC 4.0; video = BWF broadcast, no rights g | referenced in 2 outputs/ file(s) | ACCEPTED |
| EV-A10 | A | Fine-Badminton (Zenodo) | videoplayback (1) copy.mp4 | e3209edc70f0 | 5088 s | 25.0 | 636x360 | annotations CC BY-NC 4.0; video = broadcast of unknown origi | referenced in 2 outputs/ file(s) | ACCEPTED |
| EV-A11 | A | YouTube highlight compilation (user download) | Lin Dan Vs. Lee Chong Wei - best rallies and hig | 6cf5c762e49f | 877 s | 29.97 | 1280x720 | unknown - downloaded by the user; no licence or rights recor | referenced in 12 outputs/ file(s) | ACCEPTED |
| EV-A12 | A | dashboard upload (Tokyo 2020 Olympics clip) | a7fda09d8f8d02b9a6f1b23f9626a12e.mp4 | a7fda09d8f8d | 16 s | 30.0 | 720x1280 | unknown - user upload; Olympic broadcast footage | referenced in 3 outputs/ file(s) | ACCEPTED |
| EV-B01 | B | BWF TV (user download) | KFF Singapore Badminton Open 2026  Rankireddy_Sh | c3b748e38dc3 | 1313 s | 30.001 | 1920x1080 | unknown - BWF broadcast downloaded by the user; no rights gr | referenced in 20 outputs/ file(s) | ACCEPTED |
| EV-B02 | B | BWF broadcast (user download, match not identified) | video - Trim.mp4 | ca977719a32e | 1300 s | 30.0 | 1920x1080 | unknown - no licence or rights record | no | ACCEPTED |
| EV-B03 | B | broadcast (user download, match not identified) | videoplayback (1).mp4 | 5232bc4eab7a | 2833 s | 30.0 | 1920x1080 | unknown - no licence or rights record | referenced in 2 outputs/ file(s) | ACCEPTED |
| EV-B04 | B | dashboard upload (HSBC broadcast) | c3b748e38dc38936826b72f159feb1db.mp4 | c3b748e38dc3 | 1313 s | 30.001 | 1920x1080 | unknown - user upload | referenced in 3 outputs/ file(s) | REJECTED |
| EV-B05 | B | dashboard upload (broadcast, LEE vs LIN scoreboard) | 6cf5c762e49fe077cf50def1b2784fe6.mp4 | 6cf5c762e49f | 877 s | 29.97 | 1280x720 | unknown - user upload | referenced in 2 outputs/ file(s) | REJECTED |
| EV-B06-1 | B | BFMD doubles (not in the singles training corpus) | PETRONAS-Malaysia-Open-2023-Rankireddy-Shetty-IN | 0d735c13743a | 4793 s | 30.0 | 1280x720 | BFMD - LICENSE_BLOCKED (see BFMD rights determination) | no | ACCEPTED |
| EV-B06-2 | B | BFMD doubles (not in the singles training corpus) | PETRONAS-Malaysia-Open-2024-Liang-Wang -CHN-1-vs | f783eb5ebf6f | 4465 s | 30.0 | 1280x720 | BFMD - LICENSE_BLOCKED (see BFMD rights determination) | no | ACCEPTED |
| EV-B06-3 | B | BFMD doubles (not in the singles training corpus) | VICTOR-China-Open-2024-Fikri-Marthin-INA-vs.-Goh | e4e0e7e43f68 | 3160 s | 30.0 | 1280x720 | BFMD - LICENSE_BLOCKED (see BFMD rights determination) | no | ACCEPTED |
| EV-B06-4 | B | BFMD doubles (not in the singles training corpus) | VICTOR-China-Open-2024-Fikri-Marthin-INA-vs.-Kj- | 06379866ccbd | 3140 s | 30.0 | 1280x720 | BFMD - LICENSE_BLOCKED (see BFMD rights determination) | no | ACCEPTED |
| EV-B06-5 | B | BFMD doubles (not in the singles training corpus) | VICTOR-China-Open-2024-Goh-Izzuddin-MAS-7-vs.-He | 29b2e50ed854 | 4635 s | 30.0 | 1280x720 | BFMD - LICENSE_BLOCKED (see BFMD rights determination) | no | ACCEPTED |
| EV-B06-6 | B | BFMD doubles (not in the singles training corpus) | VICTOR-China-Open-2024-Ong-Teo-MAS-vs.-Alfian-Ar | 27b9a33503d6 | 4050 s | 30.0 | 1280x720 | BFMD - LICENSE_BLOCKED (see BFMD rights determination) | no | ACCEPTED |
| EV-B06-7 | B | BFMD doubles (not in the singles training corpus) | VICTOR-China-Open-2024-Ong-Teo-MAS-vs.-He-Ren-CH | 201a44e91850 | 3205 s | 30.0 | 1280x720 | BFMD - LICENSE_BLOCKED (see BFMD rights determination) | no | ACCEPTED |
| EV-C01 | C | Indian domestic tournament stream (zeetius TV) | s Ashith & Amrutha - ALL INDIA SENIOR RANKING TO | ace52375cd24 | 1331 s | 30.0 | 1280x720 | unknown - downloaded by the user; no rights or participant-c | referenced in 20 outputs/ file(s) | ACCEPTED |
| EV-C02 | C | phone recording (Pixel 6 night test) | Pixel 6 Night video test Badminton Gameplay.mp4 | 7dde9c2032fc | 11 s | 30.0 | 720x1280 | unknown - no rights or participant-consent record | referenced in 20 outputs/ file(s) | ACCEPTED |
| EV-C03 | C | dashboard upload (vertical phone recording) | 8a92b8d4b56845d4c996317c43d102ae.mp4 | 8a92b8d4b568 | 43 s | 30.0 | 720x1280 | unknown - user upload; no participant-consent record | referenced in 4 outputs/ file(s) | ACCEPTED |
| EV-C04 | C | dashboard upload (zeetius stream clip) | 3df0dca45e088917c14eee13c5647239.mp4 | 3df0dca45e08 | 59 s | 30.034 | 1280x720 | unknown - user upload | referenced in 2 outputs/ file(s) | REJECTED |
| EV-C05 | C | dashboard upload (LEE vs LIN clip) | ea675ebaca6c1b955b6d18eb74f7d5ca.mp4 | ea675ebaca6c | 26 s | 30.001 | 1280x720 | unknown - user upload | referenced in 3 outputs/ file(s) | REJECTED |

Excluded during content triage (not badminton, rendered overlays, sub-clips, or structurally unusable):

- `C:/Users/Welcome/Downloads/21_ Video.mp4` - screen recording of a football application - not badminton
- `C:/Users/Welcome/Downloads/analysis_video.mp4` - football analysis overlay - not badminton
- `C:/Users/Welcome/Downloads/WhatsApp Video 2026-07-20 at 3.57.48 PM.mp4` - football drill - not badminton
- `C:/Users/Welcome/Downloads/WhatsApp Video 2026-07-25 at 2.12.21 PM.mp4` - football drill - not badminton
- `C:/Users/Welcome/Downloads/WhatsApp Video 2026-07-25 at 2.12.25 PM.mp4` - football drill - not badminton
- `C:/Users/Welcome/Downloads/1. Ardor 04-07-2026 - Trim.mp4` - football pitch recording - not badminton
- `C:/Users/Welcome/Downloads/1. Ardor 04-07-2027- Trim.mp4` - football pitch recording - not badminton
- `C:/Users/Welcome/Downloads/Highlights  Colombia 0-0 Portugal  FIFA World Cup 2026™ - FIFA (1080p, h264).mp4` - football - not badminton
- `*_detected*.mp4 / *_tiled*.mp4 / outputs/**/annotated.mp4` - rendered overlays, not raw footage
- `C:/Users/Welcome/Downloads/* - Trim - Trim.mp4 and * - Trim.mp4 of a listed full video` - sub-clips of a listed candidate
- `badminton_dataset/raw/videobadminton/**` - serve clips start at contact: no pre-contact frames for a 31-frame window (Phase 5 serve-source audit)
- `badminton_dataset/raw/finebadminton/videos/**` - FineBadminton-20K: 9 broadcast twins of training videos, 3 High Serves in the training corpus, and its 5 human-confirmed High Serve contacts were collected for TRAINING - kept out so validation can never consume training material

Files outside the repository were copied into `validation_external/raw/` (byte-identical, verified by sha256); in-repository datasets are referenced in place and are never deleted by cleanup.

