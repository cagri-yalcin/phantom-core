# Delivery page: Challenge 002 / Phantom Core

Every item the challenge guide asks for, and where its evidence is. **İbrahim Çağrı Yalçın** · 21 December 2026 – 3 January 2027

| Item | Where | State |
|---|---|---|
| Repository | https://github.com/cagri-yalcin/phantom-core | ✅ |
| Version tag | [Releases](https://github.com/cagri-yalcin/phantom-core/releases) | 🟦 pre-releases are out, `v1.0.0` on delivery |
| Technical report (2-3 pages) | [docs/TECHNICAL_REPORT.pdf](docs/TECHNICAL_REPORT.pdf) | ✅ 3 pages, renewed for `v1.0.0` |
| Demo (3-5 minutes) | [docs/DEMO.mp4](docs/DEMO.mp4) | ✅ 4 min 53 s, silent with captions, renewed for `v1.0.0` |
| Installation from nothing | [README.md](README.md) | 🟦 v0.15.0 was tried in a fresh clone; repeated for `v1.0.0` |

To try it in five minutes:

```bash
git clone https://github.com/cagri-yalcin/phantom-core && cd phantom-core
python -m venv .venv && . .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
phantom-core analyze data/samples/acceptance.csv  # the 7-row example of the guide
pytest
```

## Common minimum checks

| Scenario | Test (`tests/e2e/test_acceptance.py`) |
|---|---|
| Import: 5 valid, 1 duplicate, 1 invalid | `test_acceptance_ingest` |
| Correlation: ≥3 `login_failed` in 5 minutes | `test_acceptance_correlation` |
| Risk: explained, 0-100, repeatable | `test_acceptance_risk` |
| Evidence: E01-E03 are kept | `test_acceptance_evidence` |
| Reporting: counts, findings, reasons | `test_acceptance_report` |
| Running again: same result, records do not multiply | `test_acceptance_rerun_idempotent` |

## Required areas

| Area | Code | Evidence |
|---|---|---|
| Python / OOP | [domain](src/phantom_core/domain), [ports](src/phantom_core/ports) | [test_dependency_boundaries.py](tests/unit/test_dependency_boundaries.py), `mypy --strict` |
| REST API | [api](src/phantom_core/api) | [test_api.py](tests/integration/test_api.py) |
| Database | [persist](src/phantom_core/persist) | [test_repository.py](tests/integration/test_repository.py), [test_databases.py](tests/integration/test_databases.py) |
| Plugin architecture | [plugins](src/phantom_core/plugins), 5 built-in plugins | [test_plugin_contract.py](tests/unit/test_plugin_contract.py); CI installs a separate package |
| JSON / CSV | [ingest](src/phantom_core/ingest) | [test_ingest.py](tests/unit/test_ingest.py) |
| Asynchronous work | [api](src/phantom_core/api) | [test_jobs.py](tests/integration/test_jobs.py) |
| Error handling / logging | [observability](src/phantom_core/observability) | [TEST_REPORT.md](TEST_REPORT.md), table of edge cases |
| Pytest | [tests](tests) | unit, integration, end to end, quality |
| Docker / CI | [Dockerfile](Dockerfile), [tests.yml](.github/workflows/tests.yml) | [Actions](https://github.com/cagri-yalcin/phantom-core/actions): 12 jobs |

Which code belongs to each of the nine modules: [ARCHITECTURE.md](ARCHITECTURE.md) section 3.1.

## Optional features

| Suggested by the guide | State | Evidence |
|---|---|---|
| Web interface | ✅ also with the keyboard alone, on a phone and at 400 % | [test_panel.py](tests/integration/test_panel.py), [check_access.py](scripts/check_access.py) |
| Visualisation | ✅ contribution bars, timeline | [panel.png](docs/assets/panel.png) |
| AI-assisted explanation | ✅ tried with three real local models | [test_explain.py](tests/unit/test_explain.py), [real-model.yml](.github/workflows/real-model.yml), [TEST_REPORT.md](TEST_REPORT.md) section 9.5 |
| Role-based access | ✅ | [test_auth.py](tests/integration/test_auth.py) |
| Performance measurement | ✅ | [benchmark.py](scripts/benchmark.py), [TEST_REPORT.md](TEST_REPORT.md) section 9 |
| PDF reports | ✅ | [test_report_pdf.py](tests/unit/test_report_pdf.py) |
| Plugin interface for developers | ✅ `plugins new`, `plugins check` | [test_plugin_tools.py](tests/unit/test_plugin_tools.py) |

Additions the guide does not mention (EK-1 … EK-32) are in [ROADMAP.md](ROADMAP.md).

## Documents

[README](README.md) · [REQUIREMENTS](REQUIREMENTS.md) · [ARCHITECTURE](ARCHITECTURE.md) ·
[ROADMAP](ROADMAP.md) · [AI_GUIDELINES](AI_GUIDELINES.md) · [AI_USAGE_LOG](AI_USAGE_LOG.md) ·
[TEST_REPORT](TEST_REPORT.md) · [SECURITY](SECURITY.md) · [CHANGELOG](CHANGELOG.md)

## Still open

- **The common evaluation package** is not in this repository. Everything was checked with the
  7-row example of the guide and our own synthetic data; the package will join the same tests
  when it arrives.
- Technical limits: [README.md](README.md), "Known limitations".
