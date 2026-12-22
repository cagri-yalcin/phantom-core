# AI_GUIDELINES: Phantom Core

This file says how AI is used in this project and **what it may not do**. The aim is not
speed, it is that everything can be **verified**. Technical responsibility lies with the owner of
the project, not with the AI.

> How these rules were **actually applied** here is in section 8. In short: the AI worked as an
> agent, and automatic verification gates took over most of the place of human review. That
> difference is written down on purpose.

---

## 1. Principles

1. **Output that was not verified is not "done".** A suggestion is not accepted before its test has
   run and the real output has been seen. "It should work" is not evidence.
2. **Small task, small diff.** One module at a time. A diff too large to review is rejected and has
   to be split.
3. **The contract is untouchable.** The data contract (7 fields) and the interfaces between modules
   do not change without an explicit decision. If the AI proposes to solve a problem by changing the
   contract, the problem is questioned first.
4. **Adding a dependency is a decision.** No new package without its reason and its alternative in
   writing. The core logic for analysis, correlation and risk uses only the standard library.
5. **At least two alternatives for architecture.** Every architecture decision needs a comparison of
   advantages, risks and cost; the decision and its reason go into ARCHITECTURE.md.
6. **Documents are compared with real behaviour.** Every command in a document is run. A command that
   does not work cannot stay there.
7. **A security claim needs evidence.** "This is safe" is not enough; a test shows which attack is
   stopped and why.

---

## 2. Project context (fixed context for prompts)

```
Project: Phantom Core, a modular platform for analysing security events (Python 3.10+)
Architecture: hexagonal (ports & adapters); the domain core does not know the infrastructure
Data contract: event_id, timestamp (ISO 8601 UTC), source, asset_id,
               event_type, severity (0-4 int), actor
Persistence: SQLite behind a repository interface
API: FastAPI, under /api/v1
Tests: pytest; unit + integration + e2e
Constraint: core analysis/correlation/risk logic uses only the standard library
Constraint: scoring is a pure function; no wall clock and no randomness
Constraint: only local/synthetic data; no real records, personal data or keys
```

Unnecessary context does not go into a prompt. The files concerned, the contract, the task and its
limits: anything beyond that wastes tokens and attention.

---

## 3. How work is done in each phase

| Phase | Asked of the AI | Control (what took its place here: section 8) |
|---|---|---|
| Requirements | List what is unclear as questions | The owner writes the acceptance criterion |
| Architecture | At least 2 alternatives with risk and cost | The owner decides and writes the reason |
| Code | Plan → small diff → test | The diff is read line by line |
| Refactoring | A change that keeps the behaviour | Regression tests before and after |
| Debugging | A hypothesis for the root cause and a test that catches it | The test is red first, then green |
| Security | The threat and evidence that it is stopped | Shown by a test |
| Documents | A draft | Every command is run |

---

## 4. Template for a task prompt

```
TASK: <one limited task in one sentence>
DO NOT CHANGE: <contracts / interfaces / files that stay as they are>
FIRST: list the plan and the error cases to handle
THEN: propose a small diff
TEST: <the scenarios that need a pytest test>
CONSTRAINT: do not add a dependency
CONSTRAINT: do not mark a result as successful before it is verified
```

---

## 5. Not allowed

- Real event records, personal data, secrets or company data are **not given** to an AI service and
  **not uploaded** to GitHub.
- Generated code copied from a source with an unknown licence is not used.
- A test result written by the AI does not go into TEST_REPORT.md without being run.
- A metric written by the AI (coverage, F1, time) is not reported unless it comes from real output.
- No code is requested or produced for scanning real targets, trying passwords, automating attacks or
  live exploitation.

---

## 6. Duty to record

Every meaningful interaction with the AI is recorded in `AI_USAGE_LOG.md` with these fields:

`date/phase · task · tool/model · prompt summary · suggestion · decision (accepted/changed/rejected)
· reason · test command · real result · commit`

**At least one rejected or corrected suggestion is explained with a concrete example.** If there was
none, that is stated honestly.

---

## 7. A note for the evaluation

The use of AI in this project is not hidden, it is **managed**. The questions in the evaluation are
about an architecture decision, the risk algorithm, an AI decision and a test; the purpose of this file
is to keep the answers on record.

---

## 8. How the rules were actually applied here

The rules above assume a person who gives the AI small tasks and reads every diff. This project did not
go that way. The AI worked **as an agent**: it planned, wrote the code, wrote the tests, ran them and
fixed what failed. The owner set the goal and the limits, approved the steps that cannot be undone and
brought in feedback from outside.

So something had to take the place of each check in the "control" column:

| Rule | Assumed human control | What took its place here | Evidence |
|---|---|---|---|
| Acceptance criteria | The owner writes them | The 6 scenarios of the guide became end-to-end tests, word for word | `tests/e2e/test_acceptance.py` |
| Architecture decision | The owner decides | Every ADR names the rejected alternative and the price; ADR-1 is enforced by a test | `test_dependency_boundaries.py` |
| Diff review | Reading line by line | `mypy --strict`, `ruff`, a coverage threshold of 85%, CI | `.github/workflows/tests.yml` |
| Regression | Tests before and after | A permanent test for every mistake that was found | TEST_REPORT section 7 |
| Detection quality | none | Labelled scenarios (F1 threshold) and a scale test with 100k events | `tests/quality/` |
| Documents match behaviour | Running commands by hand | A test that compares numbers in the documents with real output | `test_docs_match_behaviour.py` |
| Steps that cannot be undone | none | Explicit human approval (asked twice for a force-push) | AIL-018 |

**The gap in this approach.** Automatic gates catch only the questions they were asked. No gate saw the
wrong commit author (AIL-018); the owner saw it by looking at GitHub. The gates do not fully replace
human review, and this example shows it.
