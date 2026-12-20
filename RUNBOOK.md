# Staffline Operational Runbook

## 1. Startup & Runtime Architecture
- **Backend (`backend/`)**: FastAPI + Uvicorn (`uvicorn app.main:app --host 0.0.0.0 --port $PORT`).
- **Frontend (`frontend/`)**: Next.js 14 (`npm run build && npm run start`).
- **Database**: PostgreSQL 16+ with `pgvector` (`vector` extension).
- **Private Storage**:
  - Local development: `STORAGE_BACKEND=local` (`UPLOAD_DIR=./private_uploads`, `0700` permissions).
  - Free-tier cloud persistence (Render + Supabase): `STORAGE_BACKEND=supabase` using a **private** Supabase Storage bucket (`staffline-private-uploads`) with `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY` configured exclusively on the backend.

## 2. Database Migrations
Run Alembic migrations once per release before starting new application workers:
```bash
cd backend
alembic upgrade head
```
Never run `alembic downgrade` against a live production database.

## 3. Health & Readiness Checks
- **Liveness:** `GET /health` -> `200 {"status": "ok"}`
- **Readiness:** `GET /ready` -> `200 {"status": "ready" | "degraded", "database": "ok", "storage_backend": "...", "storage": "ok" | "degraded:..."}` (returns `503` if database connectivity fails; reports temporary storage issues as `degraded` without crashing unrelated endpoints).
- Every HTTP response includes `X-Request-ID`, and structured JSON logs automatically attach `request_id` for correlation.

## 4. Supabase Storage Free-Tier Setup (Zero-Paid-Infrastructure)
1. In the Supabase dashboard, open **Storage** -> **New bucket**.
2. Name it `staffline-private-uploads` and leave **Public bucket** unchecked (private).
3. In Render environment variables (never in frontend `NEXT_PUBLIC_*`), set:
   - `STORAGE_BACKEND=supabase`
   - `SUPABASE_URL=https://<project-ref>.supabase.co`
   - `SUPABASE_SERVICE_ROLE_KEY=<service-role-key>`
   - `SUPABASE_STORAGE_BUCKET=staffline-private-uploads`
4. Monitor Supabase Storage usage in the Supabase dashboard (**Free plan limits:** **1 GB** total storage quota and **50 MB** maximum individual file size; Staffline enforces `MAX_UPLOAD_BYTES=5242880` / 5 MiB by default). If quota is exceeded, Staffline returns `507 Insufficient Storage` rather than silently falling back to ephemeral disk.
5. **Diagnosing storage errors:**
   - `413 Payload Too Large`: File exceeds `MAX_UPLOAD_BYTES` (5 MiB) or the Supabase bucket object-size limit (50 MB on Free plan).
   - `507 Insufficient Storage`: Confirmed Supabase storage quota exhaustion (1 GB Free plan limit).
   - `503 Service Unavailable`: Missing bucket (`degraded:bucket_missing`), invalid `SUPABASE_SERVICE_ROLE_KEY` (`degraded:auth_failed`), or temporary storage outage.
   - `504 Gateway Timeout`: Upstream storage timeout.
   - `502 Bad Gateway`: Unexpected upstream `4xx` response from storage.
   Do not store real sensitive employee documents in an unverified free-tier demonstration environment.

## 5. Backup, Restore & Secret Rotation
- **Database Backup:** Use `pg_dump` or Supabase automated/manual snapshots (`pg_dump --format=custom "$DATABASE_URL" > staffline_backup.dump`).
- **Database Restore:** Restore into a clean target database with `pg_restore --no-owner --dbname="$TARGET_DATABASE_URL" staffline_backup.dump` and verify `alembic current`.
- **Secret Rotation:**
  - Rotate `SECRET_KEY` (`>= 32` chars) in Render to invalidate all existing JWTs immediately.
  - Rotate `SUPABASE_SERVICE_ROLE_KEY` in Supabase Project Settings -> API if compromised and update Render immediately.
  - **Shared Rate Limiting:** Login brute-force rate limiting (`POST /api/auth/login`, 15 failed attempts per 60s per hashed `ip:email`) is stored in PostgreSQL (`auth_rate_limits`, migration `0008_login_rate_limits`) so multiple FastAPI workers share the same limits without Redis, failing closed (`503`) if the rate-limit store is unavailable.

## 6. Troubleshooting
- **Upload Failures (`400` / `413` / `503` / `504` / `507`):**
  - `400 Bad Request`: File content failed magic-byte/MIME validation or was empty.
  - `413 Payload Too Large`: File exceeded `MAX_UPLOAD_BYTES` (default 5 MiB) or Supabase bucket file-size limit (50 MB Free plan); verify `MAX_UPLOAD_BYTES` and file size.
  - `507 Insufficient Storage`: Supabase project storage quota exceeded; free space or archive unused test objects in the private bucket.
  - `503` / `504`: Check `GET /ready`, verify `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `SUPABASE_STORAGE_BUCKET=staffline-private-uploads`, and confirm the private bucket exists.
- **Download Authorization Failures (`401` / `403` / `404`):**
  - All credential, leave, and policy downloads route through backend RBAC (`401` missing/revoked JWT, `403` cross-user or cross-department access, `404` missing metadata or storage object). Inspect `GET /api/audit` for denied or unexpected access patterns and correlate with `X-Request-ID`.
- **Database Migration Errors (`alembic upgrade head`):**
  - Verify `DATABASE_URL` points to PostgreSQL 16+ with the `vector` (`pgvector`) extension enabled, confirm `alembic current`, and inspect failing revision (`0001`–`0008`). Never run `alembic downgrade` on a live production database; restore from backup if rollback is needed.
- **Login Rate-Limit `503` Errors:**
  - `POST /api/auth/login` fails closed (`503`) when `auth_rate_limits` is unreachable or missing. Verify migration `0008_login_rate_limits` has been applied and check `GET /ready` for database connectivity.
- **Failed PostgreSQL Concurrency CI Tests (`tests/test_postgres_concurrency.py`):**
  - CI enforces `skipped == 0` for `test_postgres_concurrency.py` against `pgvector/pgvector:pg16`. If a concurrency test fails, inspect `pg_conc.xml` and job logs for row-locking (`FOR UPDATE`), `uq_active_staff_credential`, or `auth_rate_limits` atomic upsert regressions.
