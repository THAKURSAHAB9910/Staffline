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
| Synthetic Seed Data | Implemented | `backend/app/seed.py` | `/login` demo quick-fill | Executed locally with `python -m app.seed` |

## Out of Scope / Not Implemented

- Patient management, medical diagnosis, or autonomous hiring.
- Policy Q&A, timesheets, shift scheduling, and leave requests.
- Email/SMS notifications, SSO/OIDC integration, and background job queues.
