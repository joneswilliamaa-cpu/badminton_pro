# Licensing model: proprietary or open-core

For the project owner's decision. **Nothing here has been chosen.** `LICENSE` is a draft of
option A, marked NOT APPROVED, because the brief asked for the proprietary direction to be
evaluated. It can be replaced if the owner picks option B. Evidence is in
`reports/LICENSING_AUDIT.md`. Date: 2026-11-10.

## 1. The two options

**A. Proprietary.** A closed-source commercial application with controlled distribution, paid
club subscriptions, and private model and analytics services.

**B. Open-core.** Public core functionality, with commercial advanced analytics, a paid hosted
platform, and premium modules under a separate licence.

## 2. Comparison

| Factor | A. Proprietary | B. Open-core |
| --- | --- | --- |
| **IP ownership** (unverified today) | Needs a clear owner of all original code, because the owner is the only licensor | Needs the same, **plus** a clean public/private split. Every public file must be ownable and publishable |
| **Third-party software licences** | Compatible. All product-path dependencies are permissive (Apache-2.0, MIT, BSD). Keeping their notices is enough | Compatible. Same dependencies; a public repository must also carry NOTICE and the adapted MIT notices |
| **Adapted code** (COURTSIDE, BST: MIT) | Allowed in closed source, with notices kept | Allowed, with notices kept |
| **Copyleft exposure** | Low. LGPL/MPL libraries are only linked, not modified. FFmpeg builds inside the wheels are unverified, which matters only if the product is shipped as installable software | Same |
| **Commercial restrictions** | The BFMD-trained contact and stroke models are BLOCKED for any commercial use. Fine-Badminton is non-commercial | Same models, same block. Publishing them is worse than shipping them privately, because publication is redistribution |
| **Model redistribution** | Weights can stay server-side. A hosted service does not redistribute them, which reduces (does not remove) CC BY and Apache distribution duties | Public weights would be redistributed: CC BY attribution and Apache notices apply in full, and the BLOCKED models cannot be published at all |
| **Dataset restrictions** | Broadcast-frame content (court set) is a rights question either way | Same, and a public core makes the question visible to rights holders |
| **Contribution management** | Few contributors, each under an assignment or employment terms | Needs a contributor licence agreement (template: `docs/legal/CONTRIBUTOR_CONSENT_TEMPLATE.md`) before taking outside contributions, or premium relicensing becomes impossible |
| **Future SaaS** | Natural fit: subscriptions and private services | Fits too (hosted platform). The core licence choice matters: MIT/Apache let a competitor host the core; AGPL or a source-available licence (BSL/ELv2) prevents that but deters some users |
| **Effort before launch** | Resolve ownership; replace or license the BFMD-trained models; decide on the court data | All of A, plus: decide the module split, choose the core licence, publish only cleared code and models, and set up a CLA |

## 3. What is the same either way

These do not depend on the choice, and both options are blocked until they are resolved:

1. Ownership of the original code must be verified. That includes C1's status, any claim by
   `captainx.ai`, and C2's branch.
2. The contact detector and stroke classifier cannot be used commercially while they rest on
   BFMD.
3. The court model's training frames include BWF TV broadcast footage.
4. Every surface that ships must carry the dataset and third-party attributions. The About
   page, the PDFs and NOTICE already do.

## 4. Recommendation

**Option A, proprietary, delivered as a hosted service.** This recommendation is for the owner
to accept or reject.

- **Weights stay private.** The product depends on model weights whose training data is
  partly unresolved. A hosted proprietary service keeps those weights private while the
  questions are settled.
- **An open core cannot be undone.** It would publish code and possibly models before
  ownership is verified, and a publication cannot be withdrawn.
- **Paid club subscriptions** and private analytics are the stated commercial direction, and
  option A fits them without a module split.
- **Open-core is still possible later.** It can be added once ownership is clean, by
  publishing a cleared subset. Going the other way, re-closing a published core, does not work.

This recommendation does not clear the project for commercial use. Section 3 still applies.

## 5. What the owner needs to decide

| # | Decision | Options |
| --- | --- | --- |
| 1 | Licence model | A / B / defer |
| 2 | Copyright holder of the original code | a person's legal name or an entity |
| 3 | Governing law for LICENSE | jurisdiction |
| 4 | Legal contact for the About page | name or address, or none |
| 5 | `sooraj-pipeline` branch | merge after an assignment / leave unmerged / delete |
| 6 | BFMD-trained models | seek a licence / retrain on cleared data / withdraw from the product |

## 6. How to record the decision (nothing here is done automatically)

1. The owner states the decision in writing, outside this repository's generated records.
2. Complete the LICENSE draft. Fill the bracketed fields, have a lawyer review it, and remove
   the DRAFT header only after approval.
3. In `config/project_licensing.json`:
   - set `licence.model`;
   - set `licence.license_file_status` to `APPROVED`, with `approved_by` and `approved_on`;
   - set `ownership.copyright_holder` and `ownership.status: VERIFIED`, with the evidence;
   - set `legal_contact` if one is provided.
4. Run `scripts/validate_licensing.py --write-notice --write-report` and the tests. The About
   page and the PDFs then show the approved owner and licence automatically.

`scripts/validate_licensing.py` refuses an approval with no approver or date, and an owner
named without verification.
