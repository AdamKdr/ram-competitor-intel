# Start here

This folder is the complete handover package for **RAM Competitor
Intelligence** — a system that scrapes Kayak for competitor flight prices on
Royal Air Maroc routes and reports them as an Excel/CSV workbook.

**Read this file first. It takes about three minutes.**

---

## What is in this folder

```
RAM-Competitor-Intelligence-Delivery/
├── 00-START-HERE.md          ← you are here
├── README.md                 Project overview, features, quick start
├── PROJECT-HANDOVER.md       ← the handover document: read second
├── RUN.md                    ← how to actually start it (3 ways)
├── docs/
│   ├── architecture.md       How the system is built
│   ├── setup.md              Clean-machine install, step by step
│   ├── configuration.md      Every setting that can be changed
│   ├── user-guide.md         For non-technical end users
│   ├── troubleshooting.md    Problem → cause → fix
│   ├── testing.md            What is tested, and what is not
│   ├── security.md           Data handling and hardening
│   └── maintenance.md        Ongoing upkeep
├── workflows/
│   └── n8n_workflow.json     The n8n workflow to import
├── examples/
│   ├── input/                Sample flight list
│   └── output/               Real example results
├── source/                   ← the runnable application code
├── .env.example              Copy to .env (optional — defaults work)
└── .gitignore                Use this if you put the code in git
```

---

## The three documents that matter

| If you are… | Read |
| ----------- | ---- |
| **Deciding whether to accept this** | `PROJECT-HANDOVER.md` — scope, what was verified, known limitations, readiness summary |
| **Installing it** | `docs/setup.md` — prerequisites, install, how to run, how to verify |
| **Running it day to day** | `docs/user-guide.md` — no technical background needed |

Everyone else: `docs/architecture.md` for how it works, `docs/maintenance.md`
for keeping it working, `docs/security.md` before exposing it to a network.

---

## To get it running

From inside `source/`:

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows
pip install -r requirements.txt
playwright install chromium     # ~150 MB, MANDATORY for live scraping
python -m uvicorn api:app --host 127.0.0.1 --port 8000
```

Then open <http://127.0.0.1:8000/>.

Full detail, including how to verify the install worked, is in
`docs/setup.md`.

---

## Four things to know before you trust the output

1. **It scrapes Kayak, so it breaks when Kayak changes.** This is a
   maintenance commitment, not a one-off install. Budget for it. See
   `docs/maintenance.md` §4.
2. **A successful run does not guarantee correct data.** If the scraper
   silently returns nothing, the run still reports "completed". Cross-check
   against Kayak manually each week. See `docs/testing.md` §6.
3. **Flight numbers are always empty.** Kayak's result rows don't expose
   them. This is a limitation of the source, not a bug.
4. **There is no authentication.** Anyone who can reach port 8000 can use
   it. Keep it on a trusted internal network until `docs/security.md` §7 is
   implemented.

---

## Before putting this in version control

A `.gitignore` is included and should be used. Without it, committing this
folder would push generated reports, uploaded input files, log files, and
the SQLite database into history.

The delivered copy has already been cleaned — see the next section.

---

## What is deliberately NOT in this folder

These were present in the development working tree and were excluded on
purpose:

| Excluded | Why |
| -------- | --- |
| `output/raw_captures/` (229 debug HTML/screenshot files) | 106 of them embedded Kayak session tokens captured during automated browsing |
| `database/ram_intel.db` | Real scraped competitor data — operational, not source |
| `input/upload_*.csv` (29 files) | Real uploaded flight lists — business data |
| `output/reports/` (66 files) | Generated output, regenerable |
| `logs/` | Runtime logs |
| `.venv/` | Rebuild from `requirements.txt` |
| Development scratch scripts | Not part of the product |

The `source/` folder is therefore a clean copy of the application, safe to
commit. Nothing in this folder contains a credential, an API key, or a
third-party session token.

---

## Two open items the company must close

These were flagged during the handover and **have not been resolved** — they
need a decision from the company, not a code change:

1. **Legal review.** The system automates access to Kayak's website.
   Whether that is permitted under Kayak's terms of service and applicable
   law has not been assessed. See `docs/security.md` §11.
2. **Licence and ownership.** No licence file exists. Ownership and
   permitted use to be set by the company. See `README.md`.

---

*Package produced 2026-09-01. Verification evidence for every claim in
these documents is recorded in `docs/testing.md` §3 and §7.*
