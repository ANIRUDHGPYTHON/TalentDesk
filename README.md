# TalentDesk — AI-assisted Recruitment Management System

A Flask-based recruitment workflow starter featuring HR accounts, roles, jobs, candidate records, PDF resume parsing, explainable keyword skill matching, candidate comparison, resume version history, interview scheduling, pipeline statuses, analytics, audit logs and PDF candidate reports.

## Important status

This repository is a **functional prototype / pilot foundation**, not a certified production HR system. Do not upload real candidate personal data or deploy for live hiring until your organization has completed security review, privacy/legal review, data-retention design, backups, monitoring, accessibility testing and load testing. Resume parsing and skill matching are heuristic and can miss information. Scores must not be the sole basis for hiring decisions.

## Requirements

- Python 3.11+
- pip
- VS Code (recommended)

## Run locally

```bash
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# macOS/Linux:
source .venv/bin/activate

pip install -r requirements.txt
copy .env.example .env   # Windows
# cp .env.example .env   # macOS/Linux
```

Edit `.env` and replace `SECRET_KEY` with a long random value. Then:

```bash
flask --app app init-db
flask --app app create-admin
flask --app app run
```

Open http://127.0.0.1:5000

Create the first administrator with the CLI command. New self-registered accounts receive the `recruiter` role. An administrator can change roles at **User access**.

## Main workflows

1. Admin creates accounts and assigns roles.
2. HR creates a job and enters comma-separated required and preferred skills.
3. HR creates a candidate record.
4. HR confirms consent and uploads a text-based PDF resume.
5. HR runs matching against a job from the candidate page.
6. HR reviews matched/missing skills, compares applicants, and manually updates pipeline stage.
7. HR schedules interviews, records feedback, reviews analytics and exports a candidate report.

## Features included

- HR registration/login, password hashing, session authentication, role-based access
- Job requisitions and required/preferred skills
- Candidate records and search/filter
- Private PDF upload (8 MB limit), text extraction and resume versions
- Keyword skill extraction and transparent required-skill overlap score
- Candidate ranking/comparison per job
- Match history / candidate growth view
- Recruitment pipeline and rejection reason capture
- Interview scheduling and feedback
- Recruitment analytics
- Duplicate candidate warning is not implemented as an automatic blocker; search by email before creating a profile
- PDF candidate report
- Admin role management and audit log
- CSRF protection, upload extension/size checks, private file route

## Matching methodology

The baseline score is:

`matched required skills / total required skills × 100`

All required skills are equally weighted. Preferred skills are displayed separately. Skill detection uses a curated keyword list and does not validate proficiency, years of experience, context, or project quality. It can produce false positives and false negatives. Extend and validate the skill taxonomy for each role. Consider adding a human-reviewed skills rubric and structured assessment rather than relying on resume text alone.

## Deployment outline (Render)

1. Push this repository to a **private** GitHub repository first.
2. Create a Render Web Service and connect the repository.
3. Build command: `pip install -r requirements.txt`
4. Start command: `gunicorn app:app`
5. Set environment variables: `SECRET_KEY` (strong random secret), `DATABASE_URL` (managed PostgreSQL URL), `COOKIE_SECURE=1`, `FLASK_DEBUG=0`.
6. Use a persistent managed database and private object storage for resumes. The included local `private_uploads/` directory is not durable shared storage on ephemeral hosts and is not suitable for production.
7. Run database migrations (this starter uses `create_all`; use Alembic/Flask-Migrate before schema changes).
8. Create the initial admin in a secure one-off shell using `flask --app app create-admin`.
9. Configure HTTPS, backups, monitoring, retention/deletion workflows and incident response before live use.

## Deployment outline (Vercel demo)

1. Import the GitHub repository into Vercel with the repository root as the project root. Vercel detects the Flask app in `app.py` and the Python version from `.python-version`.
2. Set `SECRET_KEY` to a strong random value, `COOKIE_SECURE=1` and `FLASK_DEBUG=0` in the Vercel project environment.
3. This app uses `/tmp/private_uploads` on Vercel so the read-only deployment bundle can start. Vercel's temporary filesystem is not durable, so uploaded files may disappear between invocations.
4. The default SQLite database is not persistent on Vercel. Connect a managed PostgreSQL database and private object storage before using recruiter workflows or handling candidate data. Until then, treat the deployment as a landing-page demo only.

## Known limitations / production work required

- No email verification, password reset, MFA, SSO, rate limiting or account lockout yet.
- No candidate self-service portal in this starter.
- Resume storage is local filesystem; use private S3-compatible object storage in production.
- Scanned/image-only PDFs require OCR, not included.
- Database migrations, automated tests, backup/restore and monitoring need to be added.
- Add data retention, consent withdrawal, candidate data export/deletion, privacy notice and access review.
- Add audit coverage for all sensitive reads/downloads and changes.
- Validate file content/malware scan, secure storage, encryption at rest and least-privilege access.
- Add organization/tenant isolation before serving multiple companies.
- Interview time zone handling and email/calendar notifications need production implementation.
- Improve matching with role-specific taxonomy and validation; do not infer protected characteristics or rank based on them.
- Conduct accessibility, security and privacy testing with qualified reviewers.

## Suggested next engineering steps

1. Add automated tests (auth, access control, upload validation, matching, candidate status).
2. Add Flask-Migrate/Alembic.
3. Add private object storage and retention/deletion workflows.
4. Add MFA, email verification, password reset and rate limiting.
5. Add tenant isolation if multiple organizations will use the same deployment.
6. Add structured human review and candidate-facing transparency.
