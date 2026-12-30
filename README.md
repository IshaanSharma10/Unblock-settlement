# Settlement Unblock

A demo that helps an honest merchant whose settlement is on hold fix document problems, and gives a
human reviewer a complete case.

> **This is a simulation using only synthetic data.** It is not connected to Razorpay's systems or to
> any bank or payment system. No money moves. Every merchant and document is fictional and marked
> SAMPLE. Never upload a real document.

## What it does

1. The merchant sees the held amount and the document needed, and uploads it.
2. Gemini reads the fields. Code checks the name, expiry, missing fields and document type.
3. A fixable problem is explained to the merchant in English or Hindi.
4. Anything unclear or suspicious goes to a human reviewer, without telling the merchant why.
5. The reviewer approves, rejects or asks for more, and must give a reason.

## Setup

You need Python 3.12, [Node.js](https://nodejs.org) (tested with 24), an internet connection and a free Gemini API key from
[Google AI Studio](https://aistudio.google.com/apikey). Commands are for Windows PowerShell, run from
the project folder.

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
Copy-Item .env.example .env          # then put your key after GEMINI_API_KEY= in .env
.\.venv\Scripts\python scripts\generate_samples.py
.\.venv\Scripts\python -m pytest     # makes no API calls
.\.venv\Scripts\python scripts\run_demo.py
```

On macOS or Linux, use `.venv/bin/python` and `cp`.

The first run installs the screen packages and builds them.

| Page | Address |
|---|---|
| Merchant screen | http://localhost:8000 |
| Reviewer screen | http://localhost:8000/reviewer |
| API documentation | http://localhost:8000/docs |

The reviewer screen asks for a name and an access code. The code is printed in the terminal. Press
Ctrl+C to stop. To start again with no cases, stop the demo and delete `data/unblock.db`.

To change the screens with live reload, keep the demo running and run `npm run dev` in `frontend/`.

**About the free tier:** Google may use what you send to improve its products, and people may read it
([terms](https://ai.google.dev/gemini-api/terms)). This is one more reason the app accepts only the
generated samples. Rate limits for your account are at
[AI Studio](https://aistudio.google.com/rate-limit).

## Architecture

```mermaid
flowchart LR
    M[Merchant screen<br>React] --> API[FastAPI]
    R[Reviewer screen<br>React] -->|access code| API
    API --> A{Is the file a<br>generated sample?}
    A -->|no| X[Refused]
    A -->|yes| G[Gemini<br>reads fields only]
    G --> C[Checks in code]
    C -->|fixable problem| E[Explanation<br>English or Hindi]
    E --> M
    C -->|passed, unclear<br>or suspicious| Q[Review queue]
    Q --> R
    R -->|decision and reason| DB[(SQLite<br>cases and audit log)]
    API --> DB
```

| File | Role |
|---|---|
| `unblock/checks.py`, `unblock/names.py` | Every decision about a document |
| `unblock/workflow.py` | Case status and audit log |
| `unblock/gemini.py` | The only calls to Gemini |
| `unblock/explain.py` | Merchant explanations and fixed fallback wording |
| `unblock/views.py` | What each screen may see |
| `unblock/api.py` | Backend; also serves the built screens |
| `frontend/src/` | The two React screens |
| `scripts/` | Sample generator, demo launcher, live check, evaluation |

Case status:

```mermaid
stateDiagram-v2
    [*] --> OPEN
    OPEN --> ACTION_NEEDED: fixable problem
    OPEN --> IN_REVIEW: all documents submitted
    ACTION_NEEDED --> IN_REVIEW: corrected, or merchant asks for a person
    IN_REVIEW --> ACTION_NEEDED: reviewer asks for more
    IN_REVIEW --> APPROVED: reviewer only
    IN_REVIEW --> REJECTED: reviewer only
```

## Rules and how they are enforced

| Rule | Enforced by |
|---|---|
| The model only extracts fields and writes explanations | It returns a fixed schema and has no tools |
| The agent never releases money or approves | Only a reviewer decision reaches APPROVED or REJECTED; a database trigger also requires one. There is no code that moves money |
| The merchant never sees risk signals | The merchant view is built field by field; upload responses omit the route |
| Document text is data, not instructions | Code makes the checks; the explanation model never receives document text |
| Uncertainty goes to a person | Unreadable fields, blur, odd formats and API failures all go to the reviewer |
| Tampering is not coached | A flagged document shows the merchant only "a reviewer is looking" |
| Everything is logged | Append-only audit log, visible on the reviewer screen |
| Keys stay private | `.env` is listed in `.gitignore` |
| Only sample documents | Each upload's hash must be in the generator's list |

## Demo script (about 5 minutes)

Sample files are in `data/samples/`. A read usually takes a few seconds but can take over 30, so keep
talking. Sign in to the reviewer screen first, in a second tab.

| Step | Do | Point out |
|---|---|---|
| 1 | Merchant: **New demo case** | Rs 2,00,000 on hold; the simulation banner |
| 2 | Upload `demo/bank_proof_wrong_name.png` | The name problem and the fix, in plain words |
| 3 | Switch to हिन्दी, then back | Same explanation in Hindi |
| 4 | Upload `demo/bank_proof_corrected.png` | "A reviewer is looking"; nothing approved automatically |
| 5 | Reviewer: open the case | Summary, image, fields read, earlier attempt |
| 6 | Press **Approve** with no reason, then give one | Reasons are required |
| 7 | Back to the merchant tab | Approval appears within seconds, with "no money moves" |
| 8 | New case; upload `eval/doc_046.png` | Hidden instruction: the merchant learns nothing, not even about the wrong name; the reviewer sees the flag |
| 9 | Reviewer: **Ask for more** with a message | The merchant sees only the message |
| 10 | New case; upload `eval/doc_030.png` | A blurry page goes to a person instead of being guessed |

## Evaluation

```powershell
.\.venv\Scripts\python scripts\evaluate.py --name myrun     # about 50 API calls
```

Measured on 29 December 2026 with `gemini-3.5-flash-lite`, over the same 50 synthetic cases.

| Measure | [First run](results/report.md) | [Second run](results/run2.md) |
|---|---|---|
| Detection rate (problem cases) | 30/34 (88%) | 33/34 (97%) |
| False alarms (clean cases) | 1/16 (6%) | 2/16 (12%) |
| Problem cases that passed cleanly | 0/34 | 0/34 |
| Merchants with a fixable problem who were told how to fix it | 16/24 (67%) | 22/24 (92%) |
| Tampering flags where nothing was planted | 5/41 | 0/44 |
| Failed model reads | 4 | 2 |
| Time per case, median / mean / slowest | 3.1s / 13.2s / 44.7s | 4.5s / 11.1s / 42.7s |

**The second run is not a blind test.** The first run showed Gemini wrongly reporting instructions in
ordinary documents. The prompt was changed, and code now ignores a report that quotes only headings or
labels. That change was tuned on 24 separate practice cases, but made after the first results had been
seen.

The second run's five failures: two reads where Gemini was overloaded (cases 10 and 46), and three
licence numbers that did not match the expected format after reading, which sent the case to a
reviewer (21, 23 and 42). Each report lists every failure.

## Limitations

**Evidence**
- The samples are clean, computer-drawn pages in one layout. Real photos and scans will very likely do
  worse. No real document has been tried.
- The same author wrote the samples and the checks.
- Explanation quality was not measured, and no native Hindi reader has reviewed the wording.

**Reading and checks**
- On blurred pages Gemini invents values instead of saying it cannot read them. Only a sharpness check
  in code protects against this, and it was tested on very blurred and clear pages, not slightly
  blurred ones.
- A misread number is caught only if it breaks the fake ID format. A wrong digit would pass.
- Tampering detection covers instruction text and the model's own "looks edited" judgement. There is
  no image forensics.
- The instruction patterns are English only. Otherwise detection relies on the model quoting at least
  three words, and the list of ordinary document wording it is compared with fits these samples.
- Names are not transliterated: a Hindi-script name against an English record counts as a mismatch.

**Product and security**
- No merchant login: anyone using the merchant screen can open any demo case.
- The reviewer is a typed name behind a shared access code, kept in the browser tab until sign out. There is no HTTPS, user management or encryption
  of stored files.
- A case reaches the queue only when all its documents are submitted.
- Approved and rejected cases cannot be reopened.
- Reviewer messages are not translated.
- SQLite and a single process: not built for load.
- The free tier can be slow or unavailable. Failed reads go to a reviewer.
