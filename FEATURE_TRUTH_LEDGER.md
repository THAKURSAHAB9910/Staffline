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
| Policy Ingestion, Versioning & Archival | Implemented | `policies.py`, `policy_pipeline.py`, `0003_policy_intelligence` | `/policies` | `test_policy_intelligence.py`, Playwright E2E |
| Permission-Filtered Policy RAG & Citations | Implemented | `policy_rag.py`, `POST /api/policies/query` (`pgvector` on Postgres, JSON cosine fallback on SQLite) | `/policies` | `test_policy_intelligence.py`, Playwright E2E |
| Workforce Scheduling & Shift Changes | Implemented | `schedules.py`, `scheduling.py`, `0004_workforce_operations` | `/schedule`, `/schedule/[id]`, `/approvals` | `test_workforce_operations.py`, Playwright E2E |
| Leave Management & Private Documents | Implemented | `leave.py`, `0004_workforce_operations` | `/leave`, `/approvals` | `test_workforce_operations.py`, Playwright E2E |
| Timesheet Submission, Review & Resubmission | Implemented | `timesheets.py`, `0004_workforce_operations` | `/timesheets`, `/schedule/[id]`, `/approvals` | `test_workforce_operations.py`, Playwright E2E |
| Dashboards & In-App Notifications | Implemented | `dashboard.py`, `notifications.py`, `notifications.py` service | `/dashboard`, `/notifications` | `test_workforce_operations.py`, Playwright E2E |
| Synthetic Seed Data | Implemented | `backend/app/seed.py` | `/login`, `/policies`, `/schedule`, `/leave` | Executed locally and in CI |

## Out of Scope / Not Implemented

- Patient management, medical diagnosis, or autonomous hiring.
- Payroll calculations, external email/SMS notifications, and voice automation.
- Live paid LLM API calls (deterministic grounded synthesis is used and labelled `deterministic_grounded`).
