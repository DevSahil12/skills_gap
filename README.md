# PlaceMux — Task 17: Skill-Gap Analytics (Data Analyst, Week 5, Phase 2)

A Streamlit dashboard for skill-gap analytics, built the way the study guide
asks: every metric traces back to a real event, forward to a real decision,
and can be defended live on the spot.

## Run it

```bash
pip install -r requirements.txt
python data_gen.py        # builds placemux.db (synthetic-but-realistic event data)
streamlit run app.py
```

Log in with (also shown in-app):

| Username  | Password | Sees |
|---|---|---|
| `admin`   | `admin123` | All colleges (founder / placement-cell rollup) |
| `college1`...`college8` | `pass123` | Only that one college — hard-scoped server-side |

`college3` (Konkan Valley Poly) is deliberately seeded with **stale** events
and a **smaller cohort** so the freshness check has something real to catch.

## What's actually in the data (not a toy dataset)

- 8 colleges, 380 students, 25 skills, 9 companies, 86 real job-requirement
  rows, ~2,900 skill-assessment rows, ~300 placement-outcome rows, and a
  raw `events_log` of 3,000+ events that everything else is derived from.
- Deliberately injected messiness: null proficiency values, duplicate
  assessment events (retry storms), one out-of-range score, one college
  with a stale ingestion pipeline, and ~20% of students missing outcome
  data (the "Score + outcome data" upstream dependency the brief flags as
  something to chase early — here it's *partially* late, on purpose).

## How this maps to the scoring rubric

| Rubric item | Where it's addressed |
|---|---|
| **Core deliverable — Skill-gap analytics built, working & demoable (50)** | `metrics.py::skill_gap_by_college_and_skill` (real SQL over real tables) + the **Skill-Gap Analytics** tab, with drill-down to individual student rows and a working **Recommendation v1** engine. |
| **Real-data quality & correctness (20)** | 380 students / 2,900+ assessment rows / 9 companies — not a 5-row happy path — plus intentionally injected nulls, dupes, and an out-of-range score that the **Freshness & Data Quality** tab must actually surface. |
| **Live verification & evidence (15)** | Dashboard reads live from `placemux.db` on every interaction (no hardcoded numbers); every gap % can be drilled into to show the exact students behind it. |
| **Dependency, failure & edge-case handling (15)** | Stale-college detection with an escalation message; partial upstream outcome data handled explicitly (shown as "missing", never silently zeroed); tenant isolation enforced server-side per login. |

## Answering the study guide's self-check (Section 11) live

See the **Self-Check / Demo Script** tab inside the app — it walks through
exactly these four questions with where to click:
1. Show skill-gap analytics working live.
2. Show what a college placement officer sees on login.
3. Prove one college can't see another's data.
4. State the decision each number drives.

## Design notes / what "v1" means here

- The recommendation rule is intentionally simple and explainable
  (`gap_pct × affected_student_count`) rather than a black box — the study
  guide's rubric rewards a defensible, demoable v1 over a fancier model
  nobody can explain on the spot.
- Tenant isolation is enforced in the query layer (`scoped_college_id` is
  fixed from the logged-in user, not from anything the UI lets a college
  user change) — this is what "prove it can't" actually requires, not just
  hiding a dropdown.
