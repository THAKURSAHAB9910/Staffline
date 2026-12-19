# Staffline

Staffline is a healthcare workforce workflow automation platform focused on staff profiles, credential catalogue management, evidence-backed credential verification, readiness evaluation, and auditability.

It is not a patient-management system, medical diagnosis tool, or autonomous hiring system. Sensitive actions—such as verifying or rejecting workforce credentials—require authenticated, role-authorized human approval.

## Stack

- **Frontend**: Next.js 14, React 18, TypeScript, Tailwind CSS
- **Backend**: Python, FastAPI, Pydantic v2, SQLAlchemy 2, Alembic
- **Database**: PostgreSQL 16 (with SQLite supported for local fallback when PostgreSQL is unavailable)
- **Testing**: Pytest, Playwright
- **Infrastructure & CI**: Docker, Docker Compose, GitHub Actions

## Implemented Scope

- **Staff Profiles**: Unique staff codes, work emails, departments, job roles, employment status, access roles (`STAFF`, `MANAGER`, `ADMIN`), and timestamps.
- **Credential Catalogue**: Configurable credential types, categories, verification requirements, readiness requirements, and validity periods.
- **Staff Credentials & Lifecycle**: Server-enforced state machine (`PENDING`, `UNDER_REVIEW`, `VERIFIED`, `REJECTED`, `EXPIRED`), private source document uploads outside the public web root, and resubmission for rejected or expired items.
- **Credential Readiness**: Server-side date evaluation distinguishing verified, pending, in-review, rejected, expired, and missing credentials without treating missing information as proof of non-compliance or reporting `READY` when required evidence is missing.
- **Role-Based Access Control**: Backend-enforced ownership, department-scoped manager review (with self-verification blocked), and administrator-only configuration.
- **Audit Trail**: Append-only audit records for credential submissions, document uploads, status transitions, and administrative changes.

## Local Setup

### Option 1: Docker Compose (PostgreSQL + Backend + Frontend)

```bash
cp .env.example .env
docker compose up --build
```

- Frontend: `http://localhost:3000`
- Backend API & OpenAPI docs: `http://localhost:8000/docs`

### Option 2: Local Development (without Docker)

1. **Backend**:
   ```bash
   cd backend
   python -m venv .venv
   # On Windows PowerShell:
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   alembic upgrade head
   python -m app.seed
   uvicorn app.main:app --reload --port 8000
   ```
   By default, without `DATABASE_URL` set, the backend uses `sqlite:///./staffline_local.db` and stores uploaded evidence in `./private_uploads`. Set `DATABASE_URL` in `.env` to connect to PostgreSQL.

2. **Frontend**:
   ```bash
   cd frontend
   npm install
   npm run dev
   ```

## Synthetic Demonstration Accounts

Running `python -m app.seed` creates clearly labelled synthetic demonstration records (password: `StafflineDemo2026!`):

- **Administrator**: `admin@staffline.local`
- **Emergency Manager**: `manager.ed@staffline.local`
- **ICU Manager**: `manager.icu@staffline.local`
- **Emergency Staff**: `nurse.ed1@staffline.local`, `nurse.ed2@staffline.local`
- **ICU Staff**: `tech.icu1@staffline.local`

Do not use real employee or patient data in development or test environments.
