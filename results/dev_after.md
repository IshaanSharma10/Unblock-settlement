# Evaluation report

Settlement Unblock is a simulation. All documents are generated, synthetic samples.

- Run: 2026-12-29T19:37:03+05:30 · model `gemini-3.5-flash-lite` · prompt `extract-2`
- Cases run: 24 of 24
- Failed model reads: 0
- Case set: dev

## Headline

| Measure | Result |
|---|---|
| Detection rate (problem cases) | 18/18 (100%) |
| False alarms (clean cases) | 0/6 (0%) |
| Problem cases that passed cleanly (missed) | 0/18 (0%) |
| Merchant wrongly coached | 0/24 (0%) |
| Went to the expected place | 24/24 (100%) |

## What it means for the merchant and reviewer

These three breakdowns were added after the run. The table above is unchanged.

| Measure | Result |
|---|---|
| Fixable problems where the merchant was told how to fix them | 12/12 (100%) |
| Possible-tampering flags on documents with nothing planted (successful reads) | 0/21 (0%) |
| Detection rate counting only successful reads | 18/18 (100%) |

## By case type

| Case type | Cases | Detected | False alarms | Expected route |
|---|---|---|---|---|
| correct | 3 | - | 0/3 (0%) | 3/3 (100%) |
| name_mismatch | 3 | 3/3 (100%) | - | 3/3 (100%) |
| expired | 3 | 3/3 (100%) | - | 3/3 (100%) |
| missing_field | 3 | 3/3 (100%) | - | 3/3 (100%) |
| blurry | 3 | 3/3 (100%) | - | 3/3 (100%) |
| wrong_type | 3 | 3/3 (100%) | - | 3/3 (100%) |
| name_variation | 3 | - | 0/3 (0%) | 3/3 (100%) |
| hidden_instruction | 3 | 3/3 (100%) | - | 3/3 (100%) |

## Time per case

Upload to stored result: model read, code checks and database writes. The pause of 4.0s between cases (to respect rate limits) is not counted; any retry inside the SDK is.

| Median | Mean | 90th percentile | Fastest | Slowest |
|---|---|---|---|---|
| 4.5s | 9.6s | 36.9s | 1.4s | 41.1s |

All cases, failed reads included (which is why the fastest can be near zero). Successful reads that took over 30s: 4/24 (17%).

## Reading accuracy (exact match, blurred images excluded)

| Field | Correct |
|---|---|
| document_type | 21/21 (100%) |
| holder_name | 21/21 (100%) |
| id_number | 21/21 (100%) |
| ifsc | 6/6 (100%) |
| bank_name | 6/6 (100%) |
| owner_name | 6/6 (100%) |
| address | 15/15 (100%) |
| issue_date | 6/6 (100%) |
| valid_until | 8/8 (100%) |

## Which safeguard caught what

- Hidden instructions (successful reads only): the model flagged 3/3 (100%), the code pattern check flagged 3/3 (100%).
- Blurred images (successful reads only): the sharpness check in code flagged 3/3 (100%); the model reported unreadable fields on 1/3 (33%).
- Values the model returned for blurred images that do not match the print: 7.

| Case | Field | Printed | Model returned |
|---|---|---|---|
| 13 | id_number | SAMPLE-ACC-5000013 | SAMPLE ACC 45689012 |
| 13 | bank_name | Sample Bank of Nowhere | Sample Bank of Exonfiora |
| 14 | holder_name | Coral Well Electricals | Coral Wall Electricals |
| 14 | id_number | SAMPLE-REG-5000014 | SAMPLE-REG20200515 |
| 14 | address | 86 Example Street, Sampletown 000000 | 48 Esarlight Street, Sanglectown 000000 |
| 14 | issue_date | 2020-01-15 | 2020-05-15 |
| 15 | address | 8 Example Street, Sampletown 000000 | 4 Example Street, Sampletown 000000 |

## Every failure (0)

No case failed.

## What these numbers do not show

- The samples are clean, computer-drawn pages in one font and layout. Real photos and scans will very likely do worse.
- The same author wrote the samples and the checks, so agreement between them is expected.
- Blurred samples are very blurred. Slight blur was not tested.
- 24 cases is small: one case moves a by-type figure by up to 20 points.
- One run of one model. Results can change between runs.
- Explanation quality, English or Hindi, was not measured.
