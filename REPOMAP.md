# Project Anatomy: FinanceTracker
Generated: 2026-12-02 | 101 files | ~58.9K tokens if all read

## Structure
| Path | Lines | ~Tokens | Type |
|------|-------|---------|------|
| backend/app/main.py | 332 | 2.9K | source |
| backend/app/models.py | 261 | 2.3K | source |
| backend/app/services/indicators.py | 244 | 2.1K | source |
| backend/app/jobs/scheduler.py | 220 | 1.9K | source |
| tests/test_fundamentals.py | 165 | 1.4K | source |
| tests/test_portfolio.py | 165 | 1.4K | source |
| backend/app/providers/cvm.py | 138 | 1.2K | source |
| backend/app/services/backup.py | 138 | 1.2K | source |
| backend/app/services/scoring/engine.py | 129 | 1.1K | source |
| tests/test_scoring.py | 122 | 1.1K | source |
| backend/app/services/fundamental_view.py | 109 | 940 | source |
| backend/app/providers/bcb.py | 105 | 906 | source |
| tests/test_operations.py | 94 | 811 | source |
| backend/app/services/benchmark.py | 89 | 768 | source |
| backend/app/providers/cotahist.py | 80 | 690 | source |
| backend/app/services/scoring/rules.py | 79 | 681 | source |
| backend/app/services/fundamentals.py | 75 | 647 | source |
| scripts/verify_free_pipeline.py | 66 | 569 | source |
| tests/test_benchmark.py | 63 | 543 | source |
| backend/app/providers/verificaacoes.py | 62 | 535 | source |
| scripts/seed_qa.py | 59 | 509 | source |
| backend/app/services/auth.py | 56 | 483 | source |
| scripts/verify_https.py | 56 | 483 | source |
| frontend/src/components/company-panel.tsx | 42 | 442 | source |
| backend/app/providers/brapi.py | 51 | 440 | source |
| tests/test_bcb.py | 49 | 423 | source |
| tests/test_fundamental_view.py | 48 | 414 | source |
| frontend/src/app/api/[...path]/route.ts | 32 | 371 | source |
| frontend/src/app/page.tsx | 33 | 347 | source |
| backend/alembic/versions/002_fundamentals.py | 40 | 345 | source |
| backend/app/providers/b3.py | 34 | 293 | source |
| scripts/update_cvm_fixtures.py | 34 | 293 | source |
| tests/test_provider.py | 34 | 293 | source |
| tests/test_registry.py | 34 | 293 | source |
| backend/app/services/prudential.py | 31 | 267 | source |
| backend/app/services/integrity.py | 30 | 259 | source |
| tests/test_verificaacoes.py | 30 | 259 | source |
| tests/test_cotahist.py | 28 | 242 | source |
| scripts/verify_stack.py | 27 | 233 | source |
| backend/alembic/versions/005_snapshots.py | 26 | 224 | source |
| backend/app/services/market.py | 26 | 224 | source |
| frontend/src/components/health-panel.tsx | 20 | 211 | source |
| backend/app/services/portfolio.py | 24 | 207 | source |
| backend/app/database.py | 23 | 198 | source |
| backend/app/jobs/backup.py | 23 | 198 | source |
| frontend/src/components/sector-comparison.tsx | 18 | 189 | source |
| backend/alembic/versions/004_health.py | 21 | 181 | source |
| backend/app/services/snapshots.py | 21 | 181 | source |
| frontend/src/components/rules-editor.tsx | 16 | 168 | source |
| frontend/src/components/fundamental-view.tsx | 15 | 158 | source |
| scripts/setup_env.py | 18 | 155 | source |
| frontend/next.config.ts | 13 | 151 | source |
| frontend/src/lib/decimal-preview.ts | 13 | 151 | source |
| backend/alembic/versions/001_initial.py | 17 | 147 | source |
| backend/alembic/versions/003_classification.py | 16 | 138 | source |
| backend/app/services/locking.py | 15 | 129 | source |
| frontend/src/components/portfolio-chart.tsx | 12 | 126 | source |
| frontend/src/components/operations-panel.tsx | 11 | 116 | source |
| backend/alembic/versions/007_benchmark.py | 12 | 104 | source |
| backend/alembic/versions/008_external_fundamentals.py | 12 | 104 | source |
| backend/alembic/versions/006_auth.py | 11 | 95 | source |
| backend/alembic/versions/009_manual_bazin.py | 11 | 95 | source |
| frontend/next-env.d.ts | 7 | 81 | source |
| backend/alembic/env.py | 9 | 78 | source |
| frontend/src/app/layout.tsx | 5 | 53 | source |
| frontend/playwright.config.ts | 3 | 35 | source |
| backend/app/__init__.py | 1 | 9 | source |
| tests/fixtures/cvm/manifest.json | 63 | 768 | config |
| docker-compose.yml | 81 | 671 | config |
| tests/fixtures/bcb/manifest.json | 39 | 475 | config |
| frontend/tsconfig.json | 37 | 451 | config |
| frontend/package.json | 25 | 305 | config |
| docker-compose.vps.yml | 21 | 174 | config |
| .env.example | 17 | 161 | config |
| frontend/Dockerfile | 14 | 132 | config |
| backend/Dockerfile | 10 | 95 | config |
| tests/fixtures/cotahist/manifest.json | 6 | 73 | config |
| backend/alembic.ini | 4 | 29 | config |
| tests/fixtures/bcb/cadastro202606_1006.json | 2 | 24 | config |
| tests/fixtures/bcb/cadastro202606_1009.json | 2 | 24 | config |
| tests/fixtures/bcb/catalog.json | 2 | 24 | config |
| tests/fixtures/bcb/dados202606_3.json | 2 | 24 | config |
| tests/fixtures/bcb/dados202606_5.json | 2 | 24 | config |
| tests/fixtures/bcb/info202606.json | 2 | 24 | config |
| frontend/e2e/carteira.spec.ts | 57 | 660 | test |
| README.md | 124 | 1.1K | docs |
| docs/FINANCIAL-METHODOLOGY.md | 119 | 1.0K | docs |
| docs/OPERATIONS.md | 100 | 857 | docs |
| docs/qa/REPORT.md | 28 | 240 | docs |
| docs/requirements-checklist.md | 27 | 231 | docs |
| docs/SECURITY-REVIEW.md | 20 | 171 | docs |
| docs/IMPLEMENTATION.md | 14 | 120 | docs |
| docs/SECURITY.md | 8 | 69 | docs |
| backend/requirements.txt | 8 | 50 | docs |
| REPOMAP.md | 1 | 9 | docs |
| frontend/src/app/style.css | 8 | 53 | style |
| tests/fixtures/cotahist/COTAHIST_D30112026.ZIP | 1668 | 15.8K | other |
| .gitignore | 54 | 511 | other |
| deploy/Caddyfile | 18 | 170 | other |
| backend/.dockerignore | 13 | 123 | other |
| frontend/.dockerignore | 13 | 123 | other |

## Summary
- Source: 67 files, ~34.2K tokens
- Config: 17 files, ~3.5K tokens
- Test: 1 files, ~660 tokens
- Docs: 10 files, ~3.8K tokens
- Style: 1 files, ~53 tokens
- Other: 5 files, ~16.7K tokens

## Heaviest files (read these with offset/limit)
1. tests/fixtures/cotahist/COTAHIST_D30112026.ZIP — 1668 lines (~15.8K tokens)
