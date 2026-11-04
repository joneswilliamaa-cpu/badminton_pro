# FineBadminton-20K - licence and provenance

Audited 2026-10-02T19:55:12.214469+00:00 against the live release. Technical usability and licence clearance are different questions; this file answers only the second.

|  | Finding |
|---|---|
| A. Dataset/code licence | GitHub iLearn-Lab/MM25-FineBadminton @ d3fd88b6 carries an Apache-2.0 LICENSE file (README: 'This repository is released under the Apache-2.0 License'). The HF dataset iLearn-Lab/Finebadminton-20K @ 72cae601 declares `license: apache-2.0` ONLY in its card metadata; the dataset repository has no LICENSE or NOTICE file (143 files checked). |
| B. Annotation licence | No separate statement. The card's apache-2.0 metadata is the only statement that could cover the 70 annotation JSONs. The card lists annotations_creators ['expert-generated', 'machine-generated']; the paper describes MLLM-generated proposals refined by people. |
| C. Video/media rights | The release ships 70 full-match videos (README: 'the 70 full-length source videos included in this release'). Recorded first-party statement (serve source registry, verbatim): Dataset card: 'license: apache-2.0'. GitHub repository licence label: Apache-2.0. Paper: 'FineBadminton is curated from publicly accessible professional badminton match videos, officially released by the Badminton World Federation (BWF) on YouTube'. The Apache-2.0 grant is the depositors'; the footage is BWF's.. No statement grants rights to the videos; the broadcaster (BWF) is not a party to the licence. |
| D. Third-party statements | None in the README, card or code repository; no NOTICE file. |
| E. Attribution | Citation requested (ACM MM 2025, arXiv 2508.07554). Apache-2.0 requires keeping the licence and notices when redistributing the licensed work. |
| F. Commercial use | Apache-2.0 permits commercial use of what its licensors own. It cannot license BWF broadcast footage the authors do not own, so commercial use of the videos - and of features derived from them - is NOT cleared. Project status: LICENSE_BLOCKED (as every source; participant consent also unresolved). |
| G. Ambiguity | (1) a code licence declared over a repository that redistributes third-party broadcasts; (2) no LICENSE file in the dataset repository itself; (3) the repository Phase 5A/5C downloaded from (Moujuruo/Finebadminton-20K) no longer resolves - its LFS objects are identical to the current release, so provenance moved but the bytes did not. |

Nothing in this audit changes licence metadata or marks the source production-cleared.
