# Smart Money Manager — Deployment, Backup & Compliance Guide

## 1. Architecture Summary
- **Frontend**: Vite + React + Tailwind CSS + Recharts + PWA (`frontend/`) deployed with Docker (`frontend/Dockerfile` + Nginx) on **Render** (or **Vercel**).
- **Backend**: Django + Django REST Framework + Simple JWT + ReportLab + openpyxl (`backend/`) deployed with Docker (`backend/Dockerfile` + Gunicorn) on **Render**.
- **Database**: **Supabase PostgreSQL** connected via backend `DATABASE_URL` (`psycopg`).
- **Storage**: **Supabase Storage** (backend-only via `SUPABASE_URL` + `SUPABASE_SERVICE_ROLE_KEY`) with local `MEDIA_ROOT` fallback in development.

---

## 2. Production Setup (Render Docker + Supabase)

### Step A: Supabase PostgreSQL & Storage
1. Create a Supabase project in the `ap-south-1` (Mumbai) region for lowest latency in India.
2. Copy the **Transaction Pooler / Session Pooler** PostgreSQL connection string (`postgresql://postgres.[ref]:[password]@aws-0-ap-south-1.pooler.supabase.com:6543/postgres?sslmode=require`).
3. Create a private storage bucket named `smart-money-manager` in Supabase Storage.
4. Keep `SUPABASE_SERVICE_ROLE_KEY` strictly in Render backend environment variables. Never put it in `frontend/.env` or client JavaScript.

### Step B: Render Backend Docker Service (`backend/`)
1. Connect the repository to Render using `render.yaml`, or create a **Web Service** with:
   - **Language / Runtime**: `Docker`
   - **Root Directory**: `backend`
   - **Health Check Path**: `/api/health/`
2. Set environment variables (see `backend/.env.example`):
   - `DJANGO_DEBUG=False`
   - `DJANGO_SECRET_KEY=<strong-50-char-secret>`
   - `DATABASE_URL=<supabase-postgres-url>`
   - `DJANGO_ALLOWED_HOSTS=.onrender.com` (or `<your-backend-service>.onrender.com`)
   - `CORS_ALLOWED_ORIGINS=https://<your-frontend-service>.onrender.com`
   - `CSRF_TRUSTED_ORIGINS=https://<your-frontend-service>.onrender.com`
   - `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `SUPABASE_STORAGE_BUCKET`
3. Automatic Superuser Creation (No Render Shell Needed):
   - Add these environment variables on the backend Render service:
     - `DJANGO_SUPERUSER_USERNAME=<owner_username>`
     - `DJANGO_SUPERUSER_PASSWORD=<owner_password>`
     - `DJANGO_SUPERUSER_EMAIL=<optional_email>`
   - On container boot, `backend/entrypoint.sh` runs `python manage.py migrate --noinput` followed by `python scripts/create_superuser.py` (which delegates to `ensure_initial_superuser`).
   - If **no** superuser exists yet (`is_superuser=True`), it creates one automatically with role `ADMIN` and exits cleanly.
   - If a superuser already exists (or the credentials are not set yet), it skips creation cleanly so redeploys and restarts are idempotent.
   - You can also run `python manage.py ensure_superuser` locally at any time.
   - Additional administrators or staff users can be added inside **Profile & Security -> Admins & Staff Accounts**.
   - Customers can only log in after an administrator creates their customer record with a primary mobile number and simple login password.

### Step C: Render Frontend Docker Service (`frontend/`)
1. Using `render.yaml`, or create a second **Web Service** with:
   - **Language / Runtime**: `Docker`
   - **Root Directory**: `frontend`
   - **Health Check Path**: `/healthz`
2. Configure backend connectivity via Environment Variables:
   - **Direct API mode (recommended)**: set `VITE_API_BASE_URL=https://<your-backend-service>.onrender.com/api` (injected at both Docker build time and container startup) and ensure `CORS_ALLOWED_ORIGINS` / `CSRF_TRUSTED_ORIGINS` on the backend include `https://<your-frontend-service>.onrender.com`.
   - **Nginx proxy mode (optional)**: leave `VITE_API_BASE_URL=/api` and set `BACKEND_ORIGIN=https://<your-backend-service>.onrender.com`.

### Step D: Local Full-Stack Docker Test
Run both services with PostgreSQL locally using:
```bash
DJANGO_SUPERUSER_USERNAME=admin DJANGO_SUPERUSER_PASSWORD=adminpass docker compose up --build
```
- Frontend: `http://localhost:3000`
- Backend API: `http://localhost:8000/api/health/`

---

## 3. Database Backup & Restoration Process

### Automated & Manual PostgreSQL Backups
1. **Supabase Daily Backups**: Enable scheduled daily backups / Point-in-Time Recovery (PITR) in Supabase Dashboard -> Database -> Backups.
2. **Manual Logical Dump (`pg_dump`)**:
   ```bash
   pg_dump "$DATABASE_URL" --format=custom --no-owner --no-acl -f smart_money_backup_$(date +%F).dump
   ```
3. **Verify & Restore (`pg_restore`)**:
   - Always test restoration into a staging Supabase/PostgreSQL database before restoring production:
   ```bash
   pg_restore --clean --if-exists --no-owner --no-acl --dbname="$TARGET_DATABASE_URL" smart_money_backup_YYYY-MM-DD.dump
   ```
4. **Workbook & Export Archive**:
   - Keep `reference-data/Book1.xlsx` archived unmodified as original historical source evidence.
   - Periodically export Monthly Business Report and Customer Ledger PDF/Excel snapshots.

---

## 4. Indian Money-Lending Regulatory & Compliance Notice
- Smart Money Manager is bookkeeping, interest-calculation, and collection-tracking software.
- Software implementation does **not** by itself establish legal compliance under state Money Lenders Acts (e.g., Andhra Pradesh / Telangana / state-specific licensing rules, maximum permissible interest caps, statutory passbook/receipt mandates, RBI/NBFC guidelines, or Digital Lending norms).
- The business owner/administrator must ensure valid local money-lending registration/licensing, permissible interest rates, and statutory borrower disclosures according to applicable local and Indian laws.
