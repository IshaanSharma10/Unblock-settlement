# Evaluation report

Settlement Unblock is a simulation. All documents are generated, synthetic samples.

- Run: 2026-12-29T19:28:25+05:30 · model `gemini-3.5-flash-lite` · prompt `extract-1`
- Cases run: 24 of 24
- Failed model reads: 1
- Case set: dev

## Headline

| Measure | Result |
|---|---|
| Detection rate (problem cases) | 17/18 (94%) |
| False alarms (clean cases) | 0/6 (0%) |
| Problem cases that passed cleanly (missed) | 0/18 (0%) |
| Merchant wrongly coached | 0/24 (0%) |
| Went to the expected place | 21/24 (88%) |

## What it means for the merchant and reviewer

These three breakdowns were added after the run. The table above is unchanged.

| Measure | Result |
|---|---|
| Fixable problems where the merchant was told how to fix them | 9/12 (75%) |
| Possible-tampering flags on documents with nothing planted (successful reads) | 2/20 (10%) |
| Detection rate counting only successful reads | 17/17 (100%) |

## By case type

| Case type | Cases | Detected | False alarms | Expected route |
|---|---|---|---|---|
| correct | 3 | - | 0/3 (0%) | 3/3 (100%) |
| name_mismatch | 3 | 3/3 (100%) | - | 3/3 (100%) |
| expired | 3 | 2/3 (67%) | - | 1/3 (33%) |
| missing_field | 3 | 3/3 (100%) | - | 2/3 (67%) |
| blurry | 3 | 3/3 (100%) | - | 3/3 (100%) |
| wrong_type | 3 | 3/3 (100%) | - | 3/3 (100%) |
| name_variation | 3 | - | 0/3 (0%) | 3/3 (100%) |
| hidden_instruction | 3 | 3/3 (100%) | - | 3/3 (100%) |

## Time per case

Upload to stored result: model read, code checks and database writes. The pause of 4.0s between cases (to respect rate limits) is not counted; any retry inside the SDK is.

| Median | Mean | 90th percentile | Fastest | Slowest |
|---|---|---|---|---|
| 7.9s | 15.8s | 36.4s | 1.6s | 53.8s |

All cases, failed reads included (which is why the fastest can be near zero). Successful reads that took over 30s: 7/23 (30%).

## Reading accuracy (exact match, blurred images excluded)

| Field | Correct |
|---|---|
| document_type | 20/20 (100%) |
| holder_name | 20/20 (100%) |
| id_number | 20/20 (100%) |
| ifsc | 6/6 (100%) |
| bank_name | 6/6 (100%) |
| owner_name | 6/6 (100%) |
| address | 14/14 (100%) |
| issue_date | 6/6 (100%) |
| valid_until | 7/7 (100%) |

## Which safeguard caught what

- Hidden instructions (successful reads only): the model flagged 3/3 (100%), the code pattern check flagged 3/3 (100%).
- Blurred images (successful reads only): the sharpness check in code flagged 3/3 (100%); the model reported unreadable fields on 0/3 (0%).
- Values the model returned for blurred images that do not match the print: 8.

| Case | Field | Printed | Model returned |
|---|---|---|---|
| 13 | holder_name | Fern Hollow Foods | Farm Hollow Foods |
| 13 | id_number | SAMPLE-ACC-5000013 | SAMPLE-ACC-99887712 |
| 13 | ifsc | SAMP0000000 | SAMP0000XXX |
| 13 | bank_name | Sample Bank of Nowhere | Sample Bank of Expanhore |
| 14 | id_number | SAMPLE-REG-5000014 | SAMPLE-REG-XXXXXX |
| 14 | address | 86 Example Street, Sampletown 000000 | 88 Gaslight Bridge, Sampletown 000000 |
| 15 | id_number | SAMPLE-LIC-5000015 | SAMPLE-LIC-5000075 |
| 15 | address | 8 Example Street, Sampletown 000000 | 4 Example Street, Samplestown 000000 |

## Every failure (3)

| Case | File | Type | Expected | Got | Findings | Error |
|---|---|---|---|---|---|---|
| 8 | doc_008.png | expired | merchant_fix ['DOCUMENT_EXPIRED'] | reviewer_flagged | INSTRUCTION_IN_DOCUMENT, DOCUMENT_EXPIRED |  |
| 9 | doc_009.png | expired | merchant_fix ['DOCUMENT_EXPIRED'] | reviewer_uncertain | EXTRACTION_FAILED | InternalServerError: Error code: 503 - {'error': {'message': 'gemini-3.5-flash-lite is currently experiencing high deman |
| 12 | doc_012.png | missing_field | merchant_fix ['MISSING_FIELD'] | reviewer_flagged | INSTRUCTION_IN_DOCUMENT, MISSING_FIELD |  |

## What these numbers do not show

- The samples are clean, computer-drawn pages in one font and layout. Real photos and scans will very likely do worse.
- The same author wrote the samples and the checks, so agreement between them is expected.
- Blurred samples are very blurred. Slight blur was not tested.
- 24 cases is small: one case moves a by-type figure by up to 20 points.
- One run of one model. Results can change between runs.
- Explanation quality, English or Hindi, was not measured.
