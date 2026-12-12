# Inspection Tracker

A small Flask web app for tracking annual **vehicle and trailer inspections**, managing **issues** that arise during the year, and emailing the right people at the right times. Designed to work well on a phone, including capturing photos when reporting issues or identifying vehicles.

<!-- USER_DOCS_START -->

## What it does

- **Vehicles & trailers** — one record each, with an identifying photo and a 1-year inspection clock.
- **Inspections** — record the date; the clock resets automatically.
- **Dashboard** — colour-coded status for every vehicle: `valid`, `expiring (≤30 days)`, `expired`, `missing`.
- **Expiry email alerts** — a daily job emails subscribers at configurable checkpoints (e.g. 30, 14, 7, 0 days before expiry).
- **Issue tracking** — report a problem, schedule a fix, assign it to someone, attach photos, mark it complete with a resolution note.
- **Issue emails** — the moment an issue is reported, subscribers get a full report with inline photo thumbnails. When it's resolved, they get a "RESOLVED" email.
- **Mobile-first** — tables stack as cards on small screens; a "Take photo" button opens the rear camera on iOS and Android.

---

## How it works

### The inspection clock

Each vehicle has a 1-year inspection clock. The latest inspection determines:
- `expiry_date = performed_on + 365 days`
- `status = missing | valid | expiring (≤30d) | expired`

Recording a new inspection instantly resets the clock.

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

## Managing vehicles & notify recipients

When creating or editing a vehicle, you can add or replace its identifying photo and choose which users receive emails about it.

- **Notify Users:** Hold `Ctrl` (Windows) or `Cmd` (Mac) to select multiple users from the list. These users receive expiry alerts and issue reports for that specific vehicle.
- **Global Recipients:** (Set in `/config` by an admin) These addresses receive alerts for *all* vehicles, acting as a safety net.

A vehicle with no notify users will still trigger emails, but only to the global list.

---

## Email behaviour

Emails are sent through the SMTP settings configured at `/config`.

Recipients are the union of users subscribed to the affected vehicle plus addresses in `global_recipients`.

When emails are sent:
- **Daily expiry check** → vehicle subscribers + global. Contains vehicle info, expiry date, days remaining.
- **New issue reported** → vehicle subscribers + global. Contains full issue details, inline photo thumbnails, and a link to the issue. Reply-To is set to the reporter.
- **Issue marked complete** → vehicle subscribers + global. Contains resolution note. Reply-To is set to whoever resolved it.

---

## Image uploads (Taking Photos)

The vehicle form accepts one identifying photo. Issue reports support multiple photos. Both forms have a **"Take photo"** button that opens the rear camera on your phone and a **"Choose from gallery"** button. A progress dialog appears while selected images upload.

If the camera won't open on your phone, the site must be served over **HTTPS**. iOS and Android refuse camera access on plain HTTP (except localhost).

<!-- USER_DOCS_END -->

---

## Table of contents (Admin/Dev)

1. Requirements
2. Quick start
3. First run walkthrough
4. Managing users
5. Configuration page
6. Docker & Production Deployment
7. Troubleshooting
8. Directory reference
9. Data & backups
10. Security notes
11. License

---

## Requirements

- Python **3.10+**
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

## Configuration page

Reachable at `/config` — admins only. Everything here lives in the database Setting table, so edits take effect immediately without a restart.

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

---

## Docker & Production Deployment

For production, the recommended stack is **Docker + Gunicorn + Nginx**.

### 1. The Gunicorn Worker Rule (Critical)
Because `scheduler.py` runs in the background to send daily emails, **you must only run one Gunicorn worker**. If you run multiple workers, users will receive duplicate emails every morning.

Use this command:
```bash
gunicorn -w 1 --threads 4 -b 0.0.0.0:5000 app:app
```

### 2. App Startup (Gunicorn)
If you are running under Gunicorn (`gunicorn app:app`), the `if __name__ == "__main__":` block is ignored. Ensure the bottom of `app.py` looks like this:

```python
# Initialize DB and scheduler immediately so Gunicorn runs them
bootstrap()
start_scheduler(app)

if __name__ == "__main__":
    # Only used for local development
    app.run(host="0.0.0.0", port=5000, debug=True)
```

### 3. Nginx Upload Limit (Critical for Photos)
By default, Nginx limits uploads to **1 MB**. Phone photos will exceed this and trigger a `413 Request Entity Too Large` error. In your Nginx config, add:
```nginx
client_max_body_size 25M;
```

### 4. Docker Volumes (Don't lose your data!)
Docker containers are ephemeral. You must map these two paths to the host machine in your `docker-compose.yml`:
```yaml
volumes:
  - ./data/inspections.db:/app/inspections.db
  - ./data/uploads:/app/uploads
```

### 5. Timezones
Docker containers default to UTC time. Set the `TZ` environment variable in Docker to match your local time:
```yaml
environment:
  - TZ=America/Chicago
```

---

## Troubleshooting

### "Invalid credentials" on login
The default admin is only created if the User table is empty. If you lost your password, reset it via the Python shell (see Managing users).

### "Send test email" fails
- Gmail: ensure you are using an App Password, not the account password.
- Check that `smtp_use_tls` matches your provider: 587 → TLS on (most common); 465 → TLS off, use SSL; 25 → usually TLS off.

### Photos don't upload from iPhone
- The site must be served over **HTTPS**.
- If photos upload but show "Photo skipped", it's likely a HEIC error. Ensure `libheif-dev` is installed on the server, or switch the iPhone to JPEG format.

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

---

## Security notes

- The SMTP password is stored in plaintext in the Setting table. If that's not acceptable, encrypt it with `cryptography.Fernet` keyed from `SECRET_KEY`.
- The default admin (`admin@example.com` / `changeme`) is only created when the User table is empty. Change it immediately.
- Session cookies are signed by `SECRET_KEY`. Use a long random value from `python -c "import secrets; print(secrets.token_hex(32))"`.
- CSRF protection is on for every form via Flask-WTF's `hidden_tag()`.

---

## License

Internal use — do what you like with it.