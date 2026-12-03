# Google Cloud Platform (GCP) Deployment Guide

> **Document Status**: Implementation Guide  
> **Target Stack**: Google Cloud Run, Cloud SQL (PostgreSQL 15), Cloud Storage (GCS), Secret Manager, Cloud Build, Artifact Registry, Google OAuth 2.0  
> **Traceability**: Complements [`docs/CYBERSECURITY.md`](../CYBERSECURITY.md), [`docs/DATA_MODEL.md`](../DATA_MODEL.md), [`config/settings.py`](../../config/settings.py), and [`core/oauth_urls.py`](../../core/oauth_urls.py).

---

## 1. Architecture Overview

This guide deploys **Sonderring** end-to-end using **100% Google Cloud services** so application hosting, PostgreSQL persistence, encrypted Document Vault storage, cryptographic secrets, CI/CD builds, and Google OAuth credentials all live inside a single Google Cloud project.

```mermaid
flowchart LR
    User["User Browser (HTTPS)"] --> Domain["Custom Domain + Managed SSL"]
    Domain --> CloudRun["Google Cloud Run (Django + Gunicorn + WhiteNoise)"]
    CloudRun -->|"Unix Socket (/cloudsql/...)"| CloudSQL["Cloud SQL (PostgreSQL 15)"]
    CloudRun -->|"django-storages[google]"| GCS["Cloud Storage Bucket (Private Vault Files)"]
    CloudRun -->|"Env Injection"| Secrets["Google Secret Manager (Keys & Passwords)"]
    CloudRun <-->|"OAuth 2.0 (/oauth/google/callback/)"| GoogleAuth["Google Identity / OAuth 2.0"]
    GitHub["GitHub Repo"] --> CloudBuild["Cloud Build + Artifact Registry"]
    CloudBuild --> CloudRun
```

### Service Roles & Cost Summary

| Role | Google Cloud Service | Notes & Pricing Tier |
| :--- | :--- | :--- |
| **Web Application** | **Cloud Run** | Runs Django + Gunicorn in a managed container, scales to zero when idle, includes free managed HTTPS. Generous Always Free tier (2M requests/mo). |
| **Relational Database** | **Cloud SQL (PostgreSQL 15)** | Managed PostgreSQL connected privately over a Unix socket. Covered by the **\$300 GCP Free Trial credit** (~$10–$15/mo for `db-f1-micro` after credits; instance can be stopped anytime to pause billing). |
| **Vault File Storage** | **Cloud Storage (GCS)** | Private object storage for [`VaultAttachment.file`](../../core/models.py) uploads (`vault/%Y/%m/`). Always Free up to 5 GB in eligible US regions. |
| **Secret Storage** | **Secret Manager** | Encrypted storage for `DJANGO_SECRET_KEY`, `FIELD_ENCRYPTION_KEY`, `POSTGRES_PASSWORD`, and `GOOGLE_CLIENT_SECRET`. Free tier covers up to 6 active secret versions. |
| **Container Build & Registry** | **Cloud Build + Artifact Registry** | Builds the Docker image in Google Cloud (no local Docker installation needed) and supports automatic deploys on `git push`. |
| **Authentication** | **Google OAuth 2.0** | Pre-wired in [`core/oauth_urls.py`](../../core/oauth_urls.py) (`/oauth/google/callback/`). |

---

## 2. Phase 1: Prepare the Codebase for Cloud Run

Before deploying, apply these four production-readiness updates inside [`Sonderringv0/`](../../):

### 2.1 Add Production Dependencies
Append `whitenoise` (for serving `/static/` assets when `DJANGO_DEBUG=False`) and `django-storages[google]` (for Vault uploads to Google Cloud Storage) to [`requirements.txt`](../../requirements.txt):

```text
whitenoise>=6.6.0
django-storages[google]>=1.14.2
```

### 2.2 Update [`config/settings.py`](../../config/settings.py)
1. **Enable WhiteNoise Middleware**: Insert `'whitenoise.middleware.WhiteNoiseMiddleware'` immediately after `'django.middleware.security.SecurityMiddleware'` in `MIDDLEWARE`.
2. **Trust Cloud Run's HTTPS Proxy Header (Critical)**: Cloud Run terminates TLS at Google's load balancer and forwards HTTP internally with `X-Forwarded-Proto: https`. Because `SECURE_SSL_REDIRECT = True` is enabled when `DJANGO_DEBUG=False`, add this setting inside the production block to prevent an infinite redirect loop:
   ```python
   SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
   ```
3. **Configure `CSRF_TRUSTED_ORIGINS`**: Read trusted HTTPS origins from the environment so logins and `POST` forms succeed behind your domain:
   ```python
   CSRF_TRUSTED_ORIGINS = [
       origin.strip()
       for origin in os.environ.get('DJANGO_CSRF_TRUSTED_ORIGINS', '').split(',')
       if origin.strip()
   ]
   ```
4. **Configure Cloud Storage for Vault Media**: Use Google Cloud Storage when `GS_BUCKET_NAME` is provided, falling back to local `media/` during local development:
   ```python
   GS_BUCKET_NAME = os.environ.get('GS_BUCKET_NAME', '')
   if GS_BUCKET_NAME:
       STORAGES = {
           'default': {
               'BACKEND': 'storages.backends.gcloud.GoogleCloudStorage',
               'OPTIONS': {
                   'bucket_name': GS_BUCKET_NAME,
                   'default_acl': None,
                   'querystring_auth': True,
               },
           },
           'staticfiles': {
               'BACKEND': 'whitenoise.storage.CompressedStaticFilesStorage',
           },
       }
   ```

### 2.3 Create `Dockerfile`
Create `Sonderringv0/Dockerfile`:

```dockerfile
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .
RUN python manage.py collectstatic --noinput

CMD exec gunicorn config.wsgi:application \
    --bind 0.0.0.0:${PORT:-8080} \
    --workers 2 \
    --threads 4 \
    --timeout 0
```

### 2.4 Create `.dockerignore`
Create `Sonderringv0/.dockerignore` so local secrets, databases, and virtual environments are never uploaded to Cloud Build:

```dockerignore
.env
.env.*
.git
.gitignore
.DS_Store
__pycache__/
*.pyc
venv/
agenv/
media/
db.sqlite3
staticfiles/
```

### 2.5 Commit and Push
Push the updated code to your GitHub repository (`main` branch).

---

## 3. Phase 2: Provision Google Cloud Services

Open the **[Google Cloud Console](https://console.cloud.google.com/)** and click **Activate Cloud Shell** (`>_`) in the top-right toolbar. Cloud Shell provides a pre-authenticated terminal with `gcloud` and `git` already installed.

### Step 1: Configure Project Variables & Enable APIs
Replace `YOUR_PROJECT_ID` and `yourdomain.com` with your actual Google Cloud Project ID and domain name:

```bash
export PROJECT_ID="YOUR_PROJECT_ID"
export REGION="us-west1"
export DOMAIN="yourdomain.com"

gcloud config set project "$PROJECT_ID"

gcloud services enable \
  run.googleapis.com \
  sqladmin.googleapis.com \
  cloudbuild.googleapis.com \
  artifactregistry.googleapis.com \
  secretmanager.googleapis.com \
  storage.googleapis.com
```

### Step 2: Create the Cloud SQL PostgreSQL Instance
```bash
# 1. Provision PostgreSQL 15 instance (~3-5 minutes)
gcloud sql instances create sonderring-db \
  --database-version=POSTGRES_15 \
  --tier=db-f1-micro \
  --region="$REGION" \
  --storage-size=10GB

# 2. Create the Sonderring database
gcloud sql databases create sonderring --instance=sonderring-db

# 3. Generate a strong password and create the application user
export DB_PASS=$(openssl rand -base64 24)
gcloud sql users create sonderring_user \
  --instance=sonderring-db \
  --password="$DB_PASS"

# 4. Capture the Unix socket connection name (PROJECT:REGION:sonderring-db)
export INSTANCE_CONNECTION_NAME=$(gcloud sql instances describe sonderring-db --format='value(connectionName)')
echo "Instance connection name: $INSTANCE_CONNECTION_NAME"
```

### Step 3: Create the Private Vault Bucket (Cloud Storage)
```bash
export BUCKET_NAME="${PROJECT_ID}-sonderring-vault"

gcloud storage buckets create "gs://${BUCKET_NAME}" \
  --location="$REGION" \
  --uniform-bucket-level-access \
  --public-access-prevention
```

### Step 4: Store Secrets in Secret Manager & Configure IAM
Generate fresh production cryptographic keys (never reuse the local development defaults in [`config/settings.py`](../../config/settings.py)):

```bash
# Create encrypted production secrets
openssl rand -base64 48 | tr -d '\n' | gcloud secrets create django-secret-key --data-file=-
openssl rand -base64 32 | tr -d '\n' | gcloud secrets create field-encryption-key --data-file=-
printf "%s" "$DB_PASS" | gcloud secrets create postgres-password --data-file=-
```

> **Security Note**: Save a secure offline backup of `field-encryption-key` (or keep Secret Manager version history intact). Losing the AES-256-GCM key renders previously encrypted booking confirmation codes unrecoverable (see [`docs/CYBERSECURITY.md`](../CYBERSECURITY.md)).

Grant the Cloud Run runtime service account least-privilege access to Secret Manager, Cloud SQL, and the Vault bucket:

```bash
PROJECT_NUMBER=$(gcloud projects describe "$PROJECT_ID" --format='value(projectNumber)')
SERVICE_ACCOUNT="${PROJECT_NUMBER}-compute@developer.gserviceaccount.com"

for ROLE in roles/secretmanager.secretAccessor roles/cloudsql.client roles/storage.objectAdmin; do
  gcloud projects add-iam-policy-binding "$PROJECT_ID" \
    --member="serviceAccount:${SERVICE_ACCOUNT}" \
    --role="$ROLE"
done
```

---

## 4. Phase 3: Build, Deploy & Migrate on Cloud Run

### Step 5: Clone Repository & Deploy to Cloud Run
Run from Cloud Shell:

```bash
git clone https://github.com/leila-gleich/sonderring.git
cd sonderring

gcloud run deploy sonderring \
  --source . \
  --region "$REGION" \
  --allow-unauthenticated \
  --add-cloudsql-instances "$INSTANCE_CONNECTION_NAME" \
  --set-env-vars="^@^DJANGO_DEBUG=False@DJANGO_ALLOWED_HOSTS=.run.app,${DOMAIN},www.${DOMAIN}@DJANGO_CSRF_TRUSTED_ORIGINS=https://${DOMAIN},https://www.${DOMAIN}@POSTGRES_DB=sonderring@POSTGRES_USER=sonderring_user@POSTGRES_HOST=/cloudsql/${INSTANCE_CONNECTION_NAME}@GS_BUCKET_NAME=${BUCKET_NAME}" \
  --set-secrets="DJANGO_SECRET_KEY=django-secret-key:latest,FIELD_ENCRYPTION_KEY=field-encryption-key:latest,POSTGRES_PASSWORD=postgres-password:latest"
```

Cloud Build compiles the container, pushes it to Artifact Registry, and deploys the service. When finished, note the generated `https://sonderring-xxxxx.a.run.app` service URL.

### Step 6: Run Django Database Migrations via a Cloud Run Job
Use a **Cloud Run Job** with the same built container image and private Cloud SQL socket to apply all Django migrations safely:

```bash
IMAGE_URL=$(gcloud run services describe sonderring --region "$REGION" --format='value(spec.template.spec.containers[0].image)')

gcloud run jobs create sonderring-migrate \
  --image "$IMAGE_URL" \
  --region "$REGION" \
  --set-cloudsql-instances "$INSTANCE_CONNECTION_NAME" \
  --set-env-vars="DJANGO_DEBUG=False,POSTGRES_DB=sonderring,POSTGRES_USER=sonderring_user,POSTGRES_HOST=/cloudsql/${INSTANCE_CONNECTION_NAME}" \
  --set-secrets="DJANGO_SECRET_KEY=django-secret-key:latest,FIELD_ENCRYPTION_KEY=field-encryption-key:latest,POSTGRES_PASSWORD=postgres-password:latest" \
  --command "python" \
  --args "manage.py,migrate,--noinput"

gcloud run jobs execute sonderring-migrate --region "$REGION" --wait
```

*(For future schema updates, update the job image to the newest revision and re-run `gcloud run jobs execute sonderring-migrate --region "$REGION" --wait`.)*

---

## 5. Phase 4: Custom Domain, HTTPS & Google OAuth

### Step 7: Map Your Custom Domain in Cloud Run
1. Open **Google Cloud Console → Cloud Run → Manage Custom Domains → Add Mapping**.
2. Choose service **`sonderring`** and map both `yourdomain.com` and `www.yourdomain.com`.
3. Complete domain verification in **Google Search Console** if prompted (add the provided `TXT` record at your domain registrar).
4. Add the DNS records displayed by Cloud Run at your registrar (or in **Google Cloud DNS** if migrating DNS to Google):
   * **`A` / `AAAA` records** for the apex domain (`@`)
   * **`CNAME` record** (`ghs.googlehosted.com.`) for `www`
5. Wait ~15–30 minutes for DNS propagation and Google's automatic SSL certificate provisioning.

### Step 8: Enable Production Google OAuth 2.0
Once `https://yourdomain.com` serves over HTTPS:
1. In Google Cloud Console, navigate to **APIs & Services → Credentials → OAuth 2.0 Client IDs**.
2. Add to **Authorized JavaScript origins**:
   * `https://yourdomain.com`
3. Add to **Authorized redirect URIs** (matching [`core/oauth_urls.py`](../../core/oauth_urls.py)):
   * `https://yourdomain.com/oauth/google/callback/`
4. Store the OAuth client secret in Secret Manager and enable OAuth on Cloud Run:
   ```bash
   printf "%s" "YOUR_GOOGLE_CLIENT_SECRET" | gcloud secrets create google-client-secret --data-file=-

   gcloud run services update sonderring \
     --region "$REGION" \
     --update-env-vars="ENABLE_GOOGLE_OAUTH=True,GOOGLE_CLIENT_ID=YOUR_GOOGLE_CLIENT_ID" \
     --update-secrets="GOOGLE_CLIENT_SECRET=google-client-secret:latest"
   ```

---

## 6. Optional: Continuous Deployment from GitHub

To automatically redeploy whenever you push to `main`:
1. In Google Cloud Console, open **Cloud Run → `sonderring` → Set up Continuous Deployment**.
2. Connect GitHub (`leila-gleich/sonderring`) via **Cloud Build**.
3. Select branch `^main$` and build type **Dockerfile**.

---

## 7. Production Verification Checklist

After deployment completes, verify the following:

- [ ] `https://yourdomain.com` loads over HTTPS with a valid Google-managed certificate and zero redirect loops.
- [ ] Static CSS, fonts, and favicon load cleanly with HTTP `200` responses via WhiteNoise.
- [ ] `ENABLE_DEMO_SWITCHER` is disabled (`False`) and `DJANGO_DEBUG` is `False`.
- [ ] Email/password sign-up & login succeed (verifying `CSRF_TRUSTED_ORIGINS` and `SESSION_COOKIE_SECURE`).
- [ ] Google OAuth login completes the `/oauth/google/callback/` flow without redirect URI mismatch.
- [ ] Creating an encrypted confirmation code and uploading/downloading a Vault attachment persists to Cloud SQL and Cloud Storage respectively.
- [ ] Cloud Storage bucket public access prevention is enabled (direct unauthenticated bucket URLs return `403`).
