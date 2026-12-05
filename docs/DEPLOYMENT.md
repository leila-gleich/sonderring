# Sonderring — Deployment, Staging & Release Process

This runbook defines Sonderring's three-tier environment architecture (**Local**, **Staging**, **Production**), the automated push-to-staging pipeline, safe database schema evolution rules, and the mandatory confirmation step required before any change moves to production.

> **Related Docs**: [`docs/version-control.md`](version-control.md) · [`docs/fundamental-documentation/gcp-deployment-guide.md`](fundamental-documentation/gcp-deployment-guide.md) · [`AGENTS.md`](../AGENTS.md)

---

## 1. Three-Environment Architecture

| Environment | Branch | URL | Database & Storage | Key Settings |
| :--- | :--- | :--- | :--- | :--- |
| **Local** | `feat/*` or `working-dev` | `http://127.0.0.1:8000` | Local PostgreSQL (or `USE_SQLITE=True`) + local `media/` | `APP_ENV=local`, `DJANGO_DEBUG=True`, `ENABLE_DEMO_SWITCHER=True` |
| **Staging (Live Testing)** | `working-dev` | Cloud Run `sonderring-staging` URL | Separate Cloud SQL DB (`sonderring_staging`) + separate GCS bucket (`${PROJECT_ID}-sonderring-staging-vault`) | `APP_ENV=staging`, `DJANGO_DEBUG=False`, amber **STAGING** top banner, `X-Robots-Tag: noindex, nofollow` |
| **Production (Live Users)** | `main` | Custom domain / Cloud Run `sonderring` URL | Production Cloud SQL DB (`sonderring`) + prod GCS bucket (`${PROJECT_ID}-sonderring-vault`) | `APP_ENV=production`, `DJANGO_DEBUG=False`, `ENABLE_DEMO_SWITCHER=False`, automated backups + PITR |

### Isolation Guarantees
- **Separate databases**: Staging connects to `sonderring_staging` using its own DB user (`sonderring_staging_user`), so staging tests can never read or modify production trips.
- **Separate encryption & signing keys**: Staging uses its own Secret Manager entries (`django-secret-key-staging`, `field-encryption-key-staging`, `postgres-password-staging`). Never share production keys with staging.
- **Unmistakable UI & crawl protection**: Setting `APP_ENV=staging` automatically enables an amber banner above the navbar, prefixes `<title>` with `[STAGING]`, adds `<meta name="robots" content="noindex, nofollow">`, and sends `X-Robots-Tag: noindex, nofollow` on every HTTP response.

---

## 2. Standard Change & Release Workflow (Every Push)

```mermaid
flowchart LR
    Local["1. Local Dev<br>(feat/* → working-dev)"] -->|"Verify tests & migrations"| Push["2. Push to working-dev"]
    Push --> CI["3. GitHub Actions CI<br>(Postgres 15 tests, migrations,<br>deploy check, Docker build)"]
    CI --> Stage["4. Deploy to Staging<br>(Cloud Run Job migrate →<br>sonderring-staging)"]
    Stage --> Notify["5. Confirmation PR<br>(working-dev → main)<br>+ Staging Notification"]
    Notify -->|"User clicks link & merges PR"| Prod["6. Deploy to Production<br>(Cloud SQL backup →<br>Cloud Run Job migrate →<br>sonderring)"]
```

### Step-by-Step Process
1. **Develop & verify locally** on a feature branch (or `working-dev`), never directly on `main`:
   ```bash
   python manage.py makemigrations --check --dry-run
   python manage.py test
   ```
2. **Push to `working-dev`**.
3. **Automated CI ([`.github/workflows/ci.yml`](../.github/workflows/ci.yml))** runs on every push and PR:
   - Spins up a real **PostgreSQL 15** container (catching PostgreSQL `CheckConstraint` and `v_itinerary_items` view issues that SQLite misses).
   - Verifies no missing migrations (`makemigrations --check --dry-run`).
   - Applies all migrations and runs the full test suite (`core/tests.py`).
   - Runs `python manage.py check --deploy --fail-level WARNING`.
   - Validates `docker build` and `collectstatic`.
4. **Automated Staging Deploy ([`.github/workflows/deploy-staging.yml`](../.github/workflows/deploy-staging.yml))**:
   - Builds and pushes an immutable Docker image tagged with the git commit SHA.
   - Runs the Cloud Run Job `sonderring-staging-migrate` (`python manage.py migrate --noinput`) against `sonderring_staging`.
   - Deploys that exact image SHA to `sonderring-staging` with `APP_ENV=staging`.
   - Opens (or updates) the `working-dev` → `main` confirmation Pull Request.
5. **Mandatory Staging Notification**:
   - After changes are pushed and staged, the workflow and/or AI agent **must** notify the owner with:
     > The changes you made are currently staged. Please click [link] to confirm if the changes should be merged and moved to production
   - Test the live Staging URL (existing trips load, create/edit/delete flows work, mobile layout looks right).
6. **Confirm & Merge to Production ([`.github/workflows/deploy-production.yml`](../.github/workflows/deploy-production.yml))**:
   - Merging the `working-dev` → `main` PR automatically:
     1. Re-verifies CI checks.
     2. Creates an on-demand Cloud SQL backup (`pre-deploy-<sha>`).
     3. Runs Cloud Run Job `sonderring-migrate` against the production `sonderring` DB.
     4. Deploys the tested container image to `sonderring` (`APP_ENV=production`).

---

## 3. Safe Database Schema & Migration Rules

When a change modifies [`core/models.py`](../core/models.py):

1. **Never edit or delete an already-deployed migration file.** Always create a new sequential migration.
2. **Two-step ("Expand & Contract") rule for deletions or renames:**
   - **Release 1:** Remove/hide the feature in the UI (**Item Input**), make the DB column `null=True, blank=True` if keeping it briefly, and write a `migrations.RunPython` data migration if user data should be preserved (e.g., copying a retiring field into `notes` or `description`).
   - **Release 2 (later):** Drop the unused column/table once the previous Cloud Run revision is no longer needed for rollback.
3. **Keep `v_itinerary_items` in sync:** [`0019_create_itinerary_items_view.py`](../core/migrations/0019_create_itinerary_items_view.py) creates a PostgreSQL view reading from `stays`, `moves`, `tastes`, and `plays`. If a migration drops or changes the type of a column referenced by `v_itinerary_items`, drop and recreate the view in the same migration and test on Staging first.
4. **Never run `migrate` inside the web container's `CMD`.** Always execute migrations via the dedicated Cloud Run Job (`sonderring-staging-migrate` / `sonderring-migrate`) before routing web traffic.
5. **Enable automated daily backups + Point-in-Time Recovery (PITR)** on `sonderring-db`:
   ```bash
   gcloud sql instances patch sonderring-db \
     --backup-start-time=09:00 \
     --enable-point-in-time-recovery
   ```

### Instant Production Rollback
If a UI or application bug appears after deploying to production (and no irreversible destructive DB migration ran):
1. Open **Google Cloud Console → Cloud Run → `sonderring` → Revisions**.
2. Select the previous healthy revision and click **Manage Traffic → Route 100%**.

---

## 4. One-Time GCP Staging Environment Setup

Run these commands once in **Google Cloud Shell** (reusing the existing `sonderring-db` Cloud SQL instance provisioned in [`gcp-deployment-guide.md`](fundamental-documentation/gcp-deployment-guide.md) to keep cost near \$0):

### 4.1 Create Staging Database, User & Vault Bucket
```bash
export PROJECT_ID="YOUR_PROJECT_ID"
export REGION="us-west1"
export INSTANCE_CONNECTION_NAME=$(gcloud sql instances describe sonderring-db --format='value(connectionName)')

# 1. Create separate logical staging database on existing Cloud SQL instance
gcloud sql databases create sonderring_staging --instance=sonderring-db

# 2. Create dedicated staging DB user
export STAGING_DB_PASS=$(openssl rand -base64 24)
gcloud sql users create sonderring_staging_user \
  --instance=sonderring-db \
  --password="$STAGING_DB_PASS"

# 3. Create separate private GCS bucket for staging Vault uploads
export STAGING_BUCKET="${PROJECT_ID}-sonderring-staging-vault"
gcloud storage buckets create "gs://${STAGING_BUCKET}" \
  --location="$REGION" \
  --uniform-bucket-level-access \
  --public-access-prevention

# 4. Create isolated staging secrets in Secret Manager
openssl rand -base64 48 | tr -d '\n' | gcloud secrets create django-secret-key-staging --data-file=-
openssl rand -base64 32 | tr -d '\n' | gcloud secrets create field-encryption-key-staging --data-file=-
printf "%s" "$STAGING_DB_PASS" | gcloud secrets create postgres-password-staging --data-file=-
```

### 4.2 Create Artifact Registry Repo, Staging Service & Migration Job
```bash
# 1. Ensure Artifact Registry repository exists
gcloud artifacts repositories create sonderring \
  --repository-format=docker \
  --location="$REGION" \
  --description="Sonderring container images" || true

# 2. Deploy initial Cloud Run staging service (scales to 0 when idle)
gcloud run deploy sonderring-staging \
  --source . \
  --region "$REGION" \
  --allow-unauthenticated \
  --min-instances 0 \
  --add-cloudsql-instances "$INSTANCE_CONNECTION_NAME" \
  --set-env-vars="^@^APP_ENV=staging@DJANGO_DEBUG=False@ENABLE_DEMO_SWITCHER=True@DJANGO_ALLOWED_HOSTS=.run.app@POSTGRES_DB=sonderring_staging@POSTGRES_USER=sonderring_staging_user@POSTGRES_HOST=/cloudsql/${INSTANCE_CONNECTION_NAME}@GS_BUCKET_NAME=${STAGING_BUCKET}" \
  --set-secrets="DJANGO_SECRET_KEY=django-secret-key-staging:latest,FIELD_ENCRYPTION_KEY=field-encryption-key-staging:latest,POSTGRES_PASSWORD=postgres-password-staging:latest"

# 3. Set CSRF trusted origin to the generated staging URL
export STAGING_URL=$(gcloud run services describe sonderring-staging --region "$REGION" --format='value(status.url)')
gcloud run services update sonderring-staging \
  --region "$REGION" \
  --update-env-vars="DJANGO_CSRF_TRUSTED_ORIGINS=${STAGING_URL}"

# 4. Create staging migration Cloud Run Job and run initial migrations
IMAGE_URL=$(gcloud run services describe sonderring-staging --region "$REGION" --format='value(spec.template.spec.containers[0].image)')
gcloud run jobs create sonderring-staging-migrate \
  --image "$IMAGE_URL" \
  --region "$REGION" \
  --set-cloudsql-instances "$INSTANCE_CONNECTION_NAME" \
  --set-env-vars="APP_ENV=staging,DJANGO_DEBUG=False,POSTGRES_DB=sonderring_staging,POSTGRES_USER=sonderring_staging_user,POSTGRES_HOST=/cloudsql/${INSTANCE_CONNECTION_NAME}" \
  --set-secrets="DJANGO_SECRET_KEY=django-secret-key-staging:latest,FIELD_ENCRYPTION_KEY=field-encryption-key-staging:latest,POSTGRES_PASSWORD=postgres-password-staging:latest" \
  --command "python" \
  --args "manage.py,migrate,--noinput"

gcloud run jobs execute sonderring-staging-migrate --region "$REGION" --wait
echo "Live Staging URL: ${STAGING_URL}"
```

### 4.3 Connect GitHub Actions to Google Cloud (Optional Auto-Deploy)
In GitHub (**Settings → Secrets and variables → Actions**):

- **Repository Variables (`vars`)**:
  - `GCP_PROJECT_ID`: Your GCP Project ID
  - `GCP_REGION`: `us-west1` (default)
  - `GCP_ARTIFACT_REPO`: `sonderring` (default)
  - `STAGING_URL`: Your live `https://sonderring-staging-xxxx.a.run.app` URL (used even if deploying manually via Cloud Build)
- **Repository Secrets (`secrets`)**:
  - `GCP_WORKLOAD_IDENTITY_PROVIDER`: Workload Identity Federation provider resource name
  - `GCP_SERVICE_ACCOUNT`: Deployer service account email (with `roles/run.admin`, `roles/artifactregistry.writer`, `roles/cloudsql.admin`, and `roles/iam.serviceAccountUser`)

> **Note**: Even before GCP auto-deploy variables are set in GitHub Actions, pushing to `working-dev` still runs full PostgreSQL CI checks and automatically opens/updates the `working-dev` → `main` confirmation PR with the staging notification.

### 4.4 Recommended GitHub Branch Protection for `main`
In GitHub (**Settings → Branches → Add branch protection rule** for `main`):
- Enable **Require a pull request before merging**.
- Enable **Require status checks to pass before merging** and select:
  - `Django Tests & Migration Check (PostgreSQL 15)`
  - `Validate Docker Build & collectstatic`
- Disable **Allow force pushes**.

### 4.5 Beta Feedback Email Delivery (Gmail SMTP)
All feedback submitted via the global navbar **Beta** modal is always saved to the `BetaFeedback` database table (viewable in Django Admin) first, and then emailed to `BETA_FEEDBACK_RECIPIENT_EMAIL` (default: `sonderringllc@gmail.com`).

To enable live email delivery on Cloud Run (Staging or Production):
1. Enable 2-Step Verification on `sonderringllc@gmail.com` and create a **Google App Password**.
2. Store the App Password in Google Secret Manager (e.g., `gmail-app-password`) and attach it to your Cloud Run service alongside these environment variables:
   - `IS_BETA=True` (set to `False` when graduating out of beta)
   - `BETA_FEEDBACK_RECIPIENT_EMAIL=sonderringllc@gmail.com`
   - `EMAIL_HOST=smtp.gmail.com`
   - `EMAIL_PORT=587`
   - `EMAIL_USE_TLS=True`
   - `EMAIL_HOST_USER=sonderringllc@gmail.com`
   - `EMAIL_HOST_PASSWORD` *(mounted from Secret Manager)*
3. When `EMAIL_HOST` is omitted (such as local development), Django automatically falls back to `console.EmailBackend` so feedback prints to stdout without failing.

