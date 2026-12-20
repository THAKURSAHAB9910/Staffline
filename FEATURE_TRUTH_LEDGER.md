# Feature Truth Ledger

This ledger records only implemented, verified capabilities of Staffline.

| Capability | Status | Backend Enforcement | Frontend Surface | Verification |
| --- | --- | --- | --- | --- |
| Staff Profiles & Directory | Implemented | `GET /api/staff`, `POST /api/staff`, `GET /api/staff/{id}` | `/staff`, `/staff/[id]` | `test_auth_rbac.py` |
| Credential Catalogue | Implemented | `GET /api/catalogue`, `POST /api/catalogue`, `PATCH /api/catalogue/{id}` | `/catalogue` | `test_auth_rbac.py` |
| Credential Submission & Resubmission | Implemented | `POST /api/credentials`, `POST /api/credentials/{id}/resubmit` | `/staff/[id]` | `test_lifecycle_readiness.py`, Playwright E2E |
| Private Evidence Upload & Download | Implemented | `POST /api/credentials/{id}/document`, `GET /api/credentials/{id}/document` | `/staff/[id]`, `/reviews` | `test_api_validation_audit.py`, Playwright E2E |
| Credential Lifecycle State Machine | Implemented | `POST /api/credentials/{id}/transition` (`lifecycle.py`) | `/staff/[id]`, `/reviews` | `test_lifecycle_readiness.py`, Playwright E2E |
| Server-Side Readiness & Expiry | Implemented | `GET /api/staff/{id}/readiness` (`readiness.py`) | `/staff/[id]` | `test_lifecycle_readiness.py` |
| Role-Based Access Control | Implemented | `security.py` dependencies on all protected routes | Role-aware navigation & route views | `test_auth_rbac.py` |
| Append-Only Audit Trail | Implemented | `audit.py`, `GET /api/audit` (no update/delete routes) | `/audit` | `test_api_validation_audit.py`, Playwright E2E |
| Policy Ingestion, Versioning, Reindexing & Archival | Implemented | `policies.py`, `policy_pipeline.py`, `0003` & `0005` migrations | `/policies` | `test_policy_intelligence.py`, `test_policy_semantic_llm.py`, Playwright E2E |
| Hybrid Policy Retrieval (RRF) & Grounded LLM / Fallback | Implemented | `policy_rag.py`, `POST /api/policies/query` (`SentenceTransformer`/`OpenAI`/`DeterministicHash` + RRF + `OpenAIGroundedGenerator` with deterministic fallback) | `/policies` | `test_policy_semantic_llm.py`, Playwright E2E |
| Workforce Scheduling & Shift Changes | Implemented | `schedules.py`, `scheduling.py`, `0004_workforce_operations` | `/schedule`, `/schedule/[id]`, `/approvals` | `test_workforce_operations.py`, Playwright E2E |
| Leave Management & Private Documents | Implemented | `leave.py`, `0004_workforce_operations` | `/leave`, `/approvals` | `test_workforce_operations.py`, Playwright E2E |
| Timesheet Submission, Review & Resubmission | Implemented | `timesheets.py`, `0004_workforce_operations` | `/timesheets`, `/schedule/[id]`, `/approvals` | `test_workforce_operations.py`, Playwright E2E |
| Dashboards & In-App Notifications | Implemented | `dashboard.py`, `notifications.py`, `notifications.py` service | `/dashboard`, `/notifications` | `test_workforce_operations.py`, Playwright E2E |
| Bounded Workforce Assistant & Proposals | Implemented | `assistant.py`, `agent_orchestrator.py`, `0006_agent_proposals` | `/assistant` | `test_agent_workflows.py`, Playwright E2E |
| Browser-Native Voice Input & Speech Playback | Implemented | Uses existing `/api/assistant/query` | `/assistant` (Web Speech APIs + text fallback) | `voice-analytics-workflow.spec.ts` |
| CSV Data Contracts, Ingestion, SCD2 & ETL | Implemented | `data_engineering.py`, `scd2.py`, `0007_data_eng_scd2_analytics` | `/analytics` (Admin) | `test_data_engineering_analytics.py`, Playwright E2E |
| Workforce Analytics & Trend Reporting | Implemented | `analytics.py`, `analytics_department_daily` | `/analytics`, `/dashboard` | `test_data_engineering_analytics.py`, Playwright E2E |
| Flexible CSV Auto-Categorization & Task Assignment | Implemented | `data_engineering.py` (`/forms/preview`, `/forms/apply`) | `/analytics` (Admin) | `test_data_engineering_analytics.py` |
| Workforce Risk Radar, Readiness Score & What-If Simulator | Implemented | `risk_radar.py`, `simulator.py`, `/api/risk-radar/*` | `/dashboard`, `/assistant`, `/analytics` | `test_risk_radar_copilot.py`, Playwright E2E |
| Security Headers, Login Rate Limit & Analytics CSV Export | Implemented | `main.py`, `auth.py`, `analytics.py` (`/export`) | Global API + `/analytics` | `test_risk_radar_copilot.py` |
| Synthetic Seed Data | Implemented | `backend/app/seed.py` | `/login`, `/policies`, `/schedule`, `/leave`, `/analytics` | Executed locally and in CI |

## Out of Scope / Not Implemented

- Patient management, medical diagnosis, or autonomous hiring.
- Payroll calculations, external email/SMS notifications, and voice automation.
- Autonomous execution of consequential actions without explicit user confirmation.
