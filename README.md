# Inspection Tracker

A small Flask web app for tracking annual **vehicle and trailer inspections**, managing **issues** that arise during the year, and emailing the right people at the right times. Designed to work well on a phone, including **capturing photos with the device camera** when reporting an issue.

---

## Table of contents

1. What it does
2. Requirements
3. Quick start
4. First run walkthrough
5. How it works
6. Managing users
7. Managing vehicles & notify recipients
8. Configuration page
9. Image uploads in depth
10. Email behaviour
11. **Docker & Production Deployment**
12. Troubleshooting
13. Directory reference
14. Data & backups
15. Security notes
16. License

---

## What it does

- **Vehicles & trailers** — one record each, with a 1-year inspection clock.
- **Inspections** — record the date; the clock resets automatically.
- **Dashboard** — colour-coded status for every vehicle: `valid`, `expiring (≤30 days)`, `expired`, `missing`.
- **Expiry email alerts** — a daily job emails subscribers at configurable checkpoints (e.g. 30, 14, 7, 0 days before expiry).
- **Issue tracking** — report a problem, schedule a fix, assign it to someone, attach photos, mark it complete with a resolution note.
- **Issue emails** — the moment an issue is reported, subscribers get a full report with inline photo thumbnails. When it's resolved, they get a "RESOLVED" email.
- **Config page** — admin-editable alert schedule, SMTP credentials, and global recipients. No redeploy needed to change SMTP.
- **Mobile-first** — tables stack as cards on small screens; a "Take photo" button opens the rear camera on iOS and Android.

---

## Requirements

- Python **3.14+**
- A mail account for outgoing email (Gmail App Password works well)
- On Linux, if you want iPhone HEIC photos to convert server-side you may need the system library: `sudo apt install libheif-dev`

---

## Quick start

```bash
cd inspection_tracker
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env
# edit .env — at minimum set SECRET_KEY and SMTP details
python app.py
```

Open http://localhost:5000 in your browser.

First-boot admin account:

```
email:    admin@example.com
password: changeme
```

Change that password immediately — see Managing users.

---

## First run walkthrough

### 1. Log in

Go to http://localhost:5000/login and sign in with `admin@example.com` / `changeme`.

### 2. Create your real users

1. Click **Users** in the top nav.
2. Click **+ New user**.
3. Create your own admin account (e.g., `you@example.com`), make sure **Admin** is checked, and set a secure password.
4. Log out, and log back in as your new account.
5. Go back to **Users**, find `admin@example.com`, and click **Deactivate** next to it.

### 3. Configure email on the Config page

1. Click **Config** in the top nav.
2. Fill in SMTP server, port, TLS on/off, username, password, from address.
3. Add any **global recipients** — addresses that should receive every alert regardless of vehicle.
4. Set the **alert days** you want (e.g. `30,14,7,0`) and the **daily check time** (server local time).
5. Click **Save settings**, then **Send test email** at the bottom of the page. Check the inbox.

If the test email fails, see Troubleshooting.

### 4. Create your first vehicle

1. Click **Vehicles → + New vehicle/trailer**.
2. Name (e.g. "Truck 12"), plate, and choose Vehicle or Trailer.
3. In **Notify users**, select the users who should get emails about this specific vehicle (Hold Ctrl/Cmd to select multiple).
4. Save.

### 5. Record an inspection

From the Dashboard or the Vehicles page, click **+ Inspection** next to the vehicle. Set the date the inspection was actually performed. The 1-year clock starts from that date and the dashboard colour updates immediately.

### 6. Verify the alert job

Temporarily set the daily check time to a minute or two in the future on `/config`, save, and create a vehicle whose `days_until_expiry` matches one of your alert days. Watch the app console — you should see `Sent expiry alert for ...`. Set the time back when done.

That's it — the app is ready for daily use.

---

## How it works

### The inspection clock

Each `Vehicle` has many `Inspection` records. The latest one determines:

- `expiry_date = performed_on + 365 days`
- `days_until_expiry = expiry_date - today`
- `status = missing | valid | expiring (≤30d) | expired`

These are computed properties — nothing needs to be updated nightly. Recording a new inspection instantly resets the clock.

### Expiry alerts

Every day at the configured time, `scheduler.py` runs `check_expirations()`. For each vehicle whose `days_until_expiry` matches one of the configured checkpoints, it emails:

- every user linked to that vehicle (notify_users), plus
- every address in the global_recipients setting.

Checkpoint days and the daily run time are editable at `/config`.

### Issue lifecycle

```
open ──schedule──▶ scheduled ──(date passes)──▶ overdue
  │                     │                          │
  └─────────────────────┴──────complete────────────┴──▶ resolved
```

- **Reporting** an issue emails subscribers with photos inline.
- **Scheduling** sets the planned fix date + assignee.
- **Overdue** issues surface automatically on the dashboard.
- **Resolving** stamps who/when and optionally sends a "RESOLVED" email with your resolution note.

---

## Managing users

Admins can create, edit, and deactivate users entirely from the browser by clicking **Users** in the top navigation.

### Add a user

1. Users → **+ New user**.
2. Enter email, display name, and password (8+ chars).
3. Check **Admin** if this person should manage users and settings.
4. Leave **Active** checked so they can log in right away.

### Edit a user

Click **Edit** on the user's row:
- Change name or email.
- Promote/demote admin status.
- Reset password (leave the field blank to keep the current one).
- Deactivate (see below).

### Deactivate vs. delete

We don't delete users — issues they've reported would lose their audit trail. **Deactivate** instead: the user can no longer log in, but their name and email stay attached to historical issues, vehicles, and email Reply-To headers.

### Admin rules

- Only admins see the Users and Config pages.
- An admin can't demote or deactivate themselves (safety net against locking everyone out).
- Two admins can demote each other — keep at least one long-lived admin account.

### Shell access (rarely needed)

Password reset, if you're already logged out and can't get back in:

```bash
python
>>> from app import app, db
>>> from models import User
>>> with app.app_context():
...     u = User.query.filter_by(email="you@example.com").first()
...     u.set_password("new-password")
...     db.session.commit()
>>> exit()
```

---

## Managing vehicles & notify recipients

When creating or editing a vehicle, you choose which users receive emails about it.

- **Notify Users:** Hold `Ctrl` (Windows) or `Cmd` (Mac) to select multiple users from the list. These users receive expiry alerts and issue reports for that specific vehicle.
- **Global Recipients:** (Set in `/config`) These addresses receive alerts for *all* vehicles, acting as a safety net.

A vehicle with no notify users will still trigger emails, but only to the global list.

---

## Configuration page

Reachable at `/config` — admins only. Everything here lives in the database Setting table, so edits take effect immediately without a restart and without redeploying.

| Setting | Default | Description |
|---------|---------|-------------|
| `alert_days` | `30,14,7,0` | Days before expiry to send an alert |
| `alert_hour` / `alert_minute` | `7` / `0` | Daily time the check runs (server local time) |
| `smtp_server` | `smtp.gmail.com` | SMTP host |
| `smtp_port` | `587` | SMTP port |
| `smtp_use_tls` | on | STARTTLS on/off |
| `smtp_username` | (from `.env`) | SMTP username |
| `smtp_password` | (from `.env`) | SMTP password |
| `mail_sender` | (from `.env`) | From: address on all emails |
| `global_recipients` | (empty) | Comma-separated emails that get every alert |
| `attachment_retention_days` | `365` | Delete photos from resolved issues older than N days |

The `.env` file only provides seed values. On first boot those are copied into the Setting table, and the Config page becomes the source of truth.

---

## Image uploads in depth

### How photos are captured

The report form uses two `<input type="file" accept="image/*">` elements:
- one with `capture="environment"` — opens the rear camera on iOS/Android.
- one without `capture` — opens the photo gallery.

Only one is used per submission. Both share `name="photos"` so the server reads whichever the user actually used.

### What happens server-side

Every photo goes through `storage.save_issue_image()`:
1. Opened with Pillow. If pillow-heif is installed, iPhone HEIC files are decoded transparently.
2. Rotated per EXIF (fixes sideways iPhone photos).
3. Downscaled so the longest edge is at most 1600 px.
4. Re-encoded as JPEG, quality 82 (drops GPS EXIF coordinates as a side effect).
5. A 400 px thumbnail is also generated for list views and inline emails.

Two files per photo end up on disk:
```
uploads/<issue_id>/<uuid>.jpg
uploads/<issue_id>/<uuid>_thumb.jpg
```

Files are served through authenticated `/attachments/<id>` handlers so only logged-in users can see them.

### HEIC — iPhone default format

iOS shoots HEIC by default. We include `pillow-heif` in `requirements.txt`. On Linux you also need `libheif-dev` (`sudo apt install libheif-dev`). On macOS/Windows the wheel bundles everything.

**Fallback:** Switch the iPhone to JPEG (Settings → Camera → Formats → Most Compatible).

---

## Email behaviour

Emails are sent through Flask-Mail using the SMTP settings from `/config` at send time.

Recipients are the union of users subscribed to the affected vehicle plus addresses in `global_recipients`.

When emails are sent:
- **Daily expiry check** → vehicle subscribers + global. Contains vehicle info, expiry date, days remaining.
- **New issue reported** → vehicle subscribers + global. Contains full issue details, inline photo thumbnails, and a link to the issue. Reply-To is set to the reporter.
- **Issue marked complete** → vehicle subscribers + global. Contains resolution note. Reply-To is set to whoever resolved it.

### Gmail setup

1. Enable 2-factor authentication on the Google account.
2. Create an **App Password** at https://myaccount.google.com/apppasswords.
3. Use that 16-character password as `smtp_password`. (Regular passwords are rejected by Gmail for SMTP).

---

## Docker & Production Deployment

For production, the recommended stack is **Docker + Gunicorn + Nginx**.

### 1. The Gunicorn Worker Rule (Critical)
Because `scheduler.py` runs in the background to send daily emails, **you must only run one Gunicorn worker**. If you run multiple workers, users will receive duplicate emails every morning.

Use this command:
```bash
gunicorn -w 1 --threads 4 -b 0.0.0.0:5000 app:app
```
- `-w 1`: One worker process (scheduler runs exactly once).
- `--threads 4`: Handles multiple web requests concurrently so the app stays fast.

*(If you need multiple workers in the future, you must migrate the scheduler to Celery Beat or a system cron job).*

### 2. App Startup (Gunicorn)
If you are running under Gunicorn (`gunicorn app:app`), the `if __name__ == "__main__":` block is ignored. To ensure the database and scheduler initialize, make sure the bottom of `app.py` looks like this:

```python
# Initialize DB and scheduler immediately so Gunicorn runs them
bootstrap()
start_scheduler(app)

if __name__ == "__main__":
    # Only used for local development
    app.run(host="0.0.0.0", port=5000, debug=True)
```

### 3. Nginx Upload Limit (Critical for Photos)
By default, Nginx limits uploads to **1 MB**. Phone photos will exceed this and trigger a `413 Request Entity Too Large` error before reaching Flask.

In your Nginx `server` or `location` block, add:
```nginx
client_max_body_size 25M;
```
*(This matches the `MAX_CONTENT_LENGTH = 25 * 1024 * 1024` set in `config.py`).*

### 4. Docker Volumes (Don't lose your data!)
Docker containers are ephemeral. If the container is destroyed, you lose the SQLite database and the uploaded photos. You must map these two paths to the host machine in your `docker-compose.yml`:

```yaml
volumes:
  - ./data/inspections.db:/app/inspections.db
  - ./data/uploads:/app/uploads
```

### 5. Timezones
Docker containers default to UTC time. If your alert schedule is set to `7:00 AM`, it will fire at `7:00 AM UTC`. Set the `TZ` environment variable in Docker to match your local time:

```yaml
environment:
  - TZ=America/New_York
```

### Sample Dockerfile

```dockerfile
FROM python:3.11-slim

# Install system dependencies for Pillow (image processing) and HEIC (iPhone photos)
RUN apt-get update && apt-get install -y \
    libheif-dev \
    gcc \
    python3-dev \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

EXPOSE 5000

# 1 worker (for the scheduler), 4 threads (for speed)
CMD ["gunicorn", "-w", "1", "--threads", "4", "-b", "0.0.0.0:5000", "app:app"]
```

---

## Troubleshooting

### "Invalid credentials" on login
The default admin is only created if the User table is empty. If you lost your password, reset it via the Python shell (see Managing users).

### "Send test email" fails
- Gmail: ensure you are using an App Password, not the account password.
- Check that `smtp_use_tls` matches your provider: 587 → TLS on (most common); 465 → TLS off, use SSL; 25 → usually TLS off.
- Corporate networks often block outbound SMTP. Try port 587 first.

### Photos don't upload from iPhone
- The site must be served over **HTTPS**. iOS refuses camera access on HTTP (except localhost).
- If photos upload but show "Photo skipped", it's likely a HEIC error. Ensure `libheif-dev` is installed on the server, or switch the iPhone to JPEG format.

### Tables look broken on mobile
They shouldn't — the stacking behaviour only applies below 640 px viewport width. Check your browser zoom level or OS display scaling.

---

## Directory reference

```
inspection_tracker/
├── app.py              Flask app, routes, startup, bootstrap
├── config.py           Environment + seed configuration
├── models.py           DB models (User, Vehicle, Inspection, Issue, ...)
├── forms.py            WTForms for every form
├── email_service.py    All outgoing email (SMTP, alerts, issue reports)
├── scheduler.py        APScheduler jobs (expiry alerts, cleanup)
├── storage.py          Image saving / resizing / deleting
├── templates/          Jinja HTML for every page
├── static/
│   └── style.css       Mobile-first styling
├── uploads/            Auto-created at runtime — user photos
├── requirements.txt
├── .env.example
├── .gitignore
└── README.md
```

---

## Data & backups

Two things need backing up together:
1. The database — `inspections.db` (SQLite) or Postgres.
2. The uploads folder — `uploads/`.

Backup example (Linux, cron):
```bash
tar czf /backups/inspection_$(date +%F).tar.gz inspections.db uploads/
```

Restore: stop the app, unpack over the original paths, restart.

Do not commit either to git — `.gitignore` already excludes both.

---

## Security notes

- The SMTP password is stored in plaintext in the Setting table. If that's not acceptable, encrypt it with `cryptography.Fernet` keyed from `SECRET_KEY`.
- The default admin (`admin@example.com` / `changeme`) is only created when the User table is empty. Change it immediately.
- Session cookies are signed by `SECRET_KEY`. Use a long random value from `python -c "import secrets; print(secrets.token_hex(32))"`.
- CSRF protection is on for every form via Flask-WTF's `hidden_tag()`.
- Login is required on every route except `/login`.
- File uploads never land in a public static folder — they're served by DB-ID lookup through authenticated routes.

---

## License

Internal use — do what you like with it.