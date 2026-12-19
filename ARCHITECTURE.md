# Architecture

## System Overview

Staffline uses a modular monolith backend (FastAPI) paired with a Next.js TypeScript frontend and a relational database (PostgreSQL in Docker and CI; SQLite supported for local fallback).

```
┌─────────────────────────┐       HTTPS / JSON + Bearer JWT       ┌──────────────────────────┐
│   Next.js Frontend      │ ────────────────────────────────────▶ │   FastAPI Backend        │
│   (React, TypeScript)   │                                       │   - Auth & RBAC          │
│   - Directory & Profile │                                       │   - Lifecycle Service    │
│   - Submission & Review │                                       │   - Readiness Service    │
│   - Catalogue & Audit   │                                       │   - Audit Service        │
└─────────────────────────┘                                       └────────────┬─────────────┘
                                                                               │
                                                      ┌────────────────────────┴────────────────────────┐
                                                      ▼                                                 ▼
                                       ┌─────────────────────────────┐                   ┌─────────────────────────────┐
                                       │  PostgreSQL / SQLAlchemy    │                   │  Private File Storage       │
                                       │  - staff_profiles           │                   │  (UPLOAD_DIR outside web    │
                                       │  - credential_types         │                   │   root; UUID storage keys)  │
                                       │  - staff_credentials        │                   └─────────────────────────────┘
                                       │  - audit_logs               │
                                       └─────────────────────────────┘
```

## Backend Layering

- **Routers (`backend/app/routers/`)**: HTTP request/response handling, Pydantic validation, and dependency-injected authentication/RBAC checks.
- **Security (`backend/app/security.py`)**: `hashlib.scrypt` password hashing, HS256 JWT bearer tokens, role guards, department-scoped manager checks, and self-review prevention.
- **Domain Services (`backend/app/services/`)**:
  - `lifecycle.py`: Enforces valid credential state transitions (`PENDING -> UNDER_REVIEW -> VERIFIED | REJECTED`), requires source evidence when `requires_verification` is enabled, and computes server-side expiry (`expiry_date < as_of_date`).
  - `readiness.py`: Evaluates all active credential types for a staff member and produces explicit `attention_items` and `overall_status` (`READY` vs `ACTION_REQUIRED`).
  - `storage.py`: Validates MIME type and size, computes SHA-256 checksums, writes files to `UPLOAD_DIR` under randomized UUID keys, and prevents path traversal.
  - `audit.py`: Appends immutable `AuditLog` entries inside the caller's database transaction and emits structured JSON application logs without logging file contents.

## Key Architectural Decisions

1. **Server-Authoritative Lifecycle & Readiness**: Clients cannot supply `verification_status`, `verified_by_id`, or `verified_at`. Readiness is computed dynamically on the server against UTC dates.
2. **Private Evidence Storage**: Uploaded documents are never placed inside `frontend/public` or served via static file mounts. Downloads require an authenticated request authorized for the staff owner, their department manager, or an administrator.
3. **Database-Level Invariants**: Uniqueness of active credentials (`PENDING`, `UNDER_REVIEW`, `VERIFIED`) per `(staff_id, credential_type_id)` is enforced both in service logic and by a partial unique index (`uq_active_staff_credential`), supported in both PostgreSQL and SQLite.
