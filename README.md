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
11. Deployment notes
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

### 2. Change the admin password

The password can't be changed from the UI yet, so use the Flask shell:

```bash
python
>>> from app import app, db
>>> from models import User
>>> with app.app_context():
...     admin = User.query.filter_by(email="admin@example.com").first()
...     admin.set_password("a-much-better-password")
...     db.session.commit()
>>> exit()
```

### 3. Create your real users

Still in the Flask shell:

```bash
python
>>> from app import app, db
>>> from models import User
>>> with app.app_context():
...     u = User(email="driver@example.com", name="Driver", is_admin=False)
...     u.set_password("a-good-password")
...     db.session.add(u); db.session.commit()
>>> exit()
```

Repeat for each person. `is_admin=True` also lets that user reach `/config`.

### 4. Configure email on the Config page

1. Click **Config** in the top nav.
2. Fill in SMTP server, port, TLS on/off, username, password, from address.
3. Add any **global recipients** — addresses that should receive every alert regardless of vehicle.
4. Set the **alert days** you want (e.g. `30,14,7,0`) and the **daily check time** (server local time).
5. Click **Save settings**, then **Send test email** at the bottom of the page. Check the inbox.

If the test email fails, see Troubleshooting.

### 5. Create your first vehicle

1. Click **Vehicles → + New vehicle/trailer**.
2. Name (e.g. "Truck 12"), plate, and choose Vehicle or Trailer.
3. In **Notify users**, select the users who should get emails about this specific vehicle.
4. Save.

### 6. Record an inspection

From the Dashboard or the Vehicles page, click **+ Inspection** next to the vehicle. Set the date the inspection was actually performed. The 1-year clock starts from that date and the dashboard colour updates immediately.

### 7. Verify the alert job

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

There's no user-admin UI in the MVP. Use the Flask shell.

### Create a user

```bash
python
>>> from app import app, db
>>> from models import User
>>> with app.app_context():
...     u = User(email="mech@example.com", name="Mechanic", is_admin=False)
...     u.set_password("strong-password")
...     db.session.add(u); db.session.commit()
>>> exit()
```

### Promote / demote an admin

```python
>>> with app.app_context():
...     u = User.query.filter_by(email="mech@example.com").first()
...     u.is_admin = True            # or False
...     db.session.commit()
```

### Reset a forgotten password

```python
>>> with app.app_context():
...     u = User.query.filter_by(email="mech@example.com").first()
...     u.set_password("new-password")
...     db.session.commit()
```

### Delete a user

```python
>>> with app.app_context():
...     u = User.query.filter_by(email="mech@example.com").first()
...     db.session.delete(u); db.session.commit()
```

Deleting a user also removes them from every vehicle's notify list.

### Notes

- Only admins (`is_admin=True`) can reach the Config page.
- Everyone logged in can create vehicles, record inspections, report issues, schedule fixes, and mark them complete.
- Password hashing uses Werkzeug's default (`pbkdf2:sha256`). No plaintext is ever stored.
- No public signup. Accounts only exist if an admin creates them via shell.

---

## Managing vehicles & notify recipients

When creating a vehicle you choose which users receive emails about it. The notify-users multi-select lists every user account.

What recipients receive:

- Expiry alert → per-vehicle subscribers + global recipients
- New issue report → per-vehicle subscribers + global recipients
- Issue resolved → per-vehicle subscribers + global recipients

A vehicle with no notify users still triggers emails — but only to the global list. Set at least one per vehicle, or use global recipients as a safety net.

### Editing a vehicle's recipients

The VehicleForm supports notify-user selection at creation. To edit an existing vehicle's recipients, use the shell:

```python
>>> with app.app_context():
...     from models import Vehicle, User
...     v = Vehicle.query.filter_by(plate="ABC123").first()
...     v.notify_users = [User.query.filter_by(email="mech@example.com").first()]
...     db.session.commit()
```

---

## Configuration page

Reachable at `/config` — admins only. Everything here lives in the database Setting table, so edits take effect immediately without a restart and without redeploying.

Settings:

- `alert_days` — Comma-separated days before expiry to send an alert. Default `30,14,7,0`.
- `alert_hour` / `alert_minute` — Daily time the check runs (server local time). Default `7` / `0`.
- `smtp_server` — SMTP host. Default `smtp.gmail.com`.
- `smtp_port` — SMTP port. Default `587`.
- `smtp_use_tls` — STARTTLS on/off. Default on.
- `smtp_username` — SMTP username. Seeded from `.env`.
- `smtp_password` — SMTP password. Seeded from `.env`.
- `mail_sender` — From: address on all emails. Seeded from `.env`.
- `global_recipients` — Comma-separated emails that get every alert. Default empty.
- `attachment_retention_days` — Delete photos from resolved issues older than N days. Default `365`.

The `.env` file only provides seed values. On first boot those are copied into the Setting table, and the Config page becomes the source of truth.

### Send test email

There's a **Send test email** button at the bottom of `/config`. It uses the currently-saved SMTP settings and sends to the global recipients (or to the admin's own address if none are set). Use it after every SMTP change.

---

## Image uploads in depth

### How photos are captured on a phone

The report form uses two `<input type="file" accept="image/*">` elements:

- one with `capture="environment"` — opens the rear camera directly on iOS Safari and Android Chrome;
- one without `capture` — opens the phone's photo gallery.

Only one is used per submission — the other input is simply empty. Both inputs share `name="photos"` so the server reads whichever the user actually used.

### What happens server-side

Every photo goes through `storage.save_issue_image()`:

1. Opened with Pillow. If pillow-heif is installed, iPhone HEIC files are decoded transparently.
2. Rotated per EXIF. iPhone photos are usually stored sideways with an orientation tag; `ImageOps.exif_transpose()` fixes this.
3. Downscaled so the longest edge is at most 1600 px. A 12 MB photo becomes ~200–400 KB.
4. Re-encoded as JPEG, quality 82. This also drops GPS EXIF coordinates as a side effect.
5. A 400 px thumbnail is also generated for list views and inline emails.

Two files per photo end up on disk:

```
uploads/<issue_id>/<uuid>.jpg
uploads/<issue_id>/<uuid>_thumb.jpg
```

The database stores only the relative path and metadata (original filename, dimensions, size). Files are never exposed via a static route — they're served through authenticated `/attachments/<id>` handlers so only logged-in users can see them.

### HEIC — iPhone default format

iOS shoots HEIC by default. Two approaches:

**Preferred — install pillow-heif** (already in requirements.txt). It registers a HEIC decoder with Pillow so the images just work. On Linux distros without pre-built wheels you also need `libheif-dev`:

```bash
sudo apt install libheif-dev
pip install pillow-heif
```

On macOS and Windows the wheel bundles everything — no system library needed.

**Fallback — switch the iPhone to JPEG.** Settings → Camera → Formats → Most Compatible.

### Upload limits and safety

- `MAX_CONTENT_LENGTH = 25 MB` per request. Enforced by Flask; oversized uploads get a 413 error before touching disk.
- Extension allow-list: `jpg`, `jpeg`, `png`, `webp`, `heic`, `heif`. Other extensions are rejected with a friendly flash; the issue itself is still saved.
- Serving by DB ID, never by path. `<img src="/attachments/42/thumb">` looks up attachment #42 in the database and streams the matching file. No path-traversal surface.
- Login required on every image route.

### Retention / cleanup

A weekly job (`cleanup_old_attachments`, Sundays at 03:00) deletes photos belonging to issues that were resolved more than `attachment_retention_days` ago (default 365). The issue record itself is kept — only the heavy image files are removed. Set the value to `0` to disable purging.

---

## Email behaviour

Emails are sent through Flask-Mail using the SMTP settings from `/config` at send time — so SMTP changes apply immediately without restarting.

Recipients are the union of users subscribed to the affected vehicle plus addresses in `global_recipients`. Duplicates are removed.

When emails are sent:

- Daily expiry check hits a checkpoint day → vehicle subscribers + global. Contains vehicle info, expiry date, days remaining.
- New issue reported → vehicle subscribers + global. Contains full issue details + inline photo thumbnails + link to the issue.
- Issue marked complete → vehicle subscribers + global. Contains original report + resolution note + who/when.
- Config → Send test email → global recipients (or admin). Fixed test message.

### Gmail setup

1. Enable 2-factor authentication on the Google account.
2. Create an **App Password** at https://myaccount.google.com/apppasswords.
3. Use that 16-character password as `smtp_password`. Not the account password — regular passwords are rejected by Gmail for SMTP since 2022.

---

## Deployment notes

- Run exactly ONE worker process if you rely on the built-in APScheduler. Running multiple workers will fire the daily email multiple times. Example: `gunicorn -w 1 --threads 4 -b 0.0.0.0:8000 app:app`. For multi-worker setups, replace APScheduler with Celery Beat or a real cron job that hits an internal endpoint.
- Put it behind HTTPS. Phones will refuse camera access on plain HTTP (except localhost). A self-signed cert on your LAN works for testing; use Let's Encrypt or your corporate proxy for real use.
- SQLite is fine for small fleets (a few dozen vehicles). Switch `DATABASE_URL` to Postgres for anything bigger: `DATABASE_URL=postgresql+psycopg2://user:pass@host/dbname`
- Back up the SQLite DB and the `uploads/` folder together — they are a matched pair. Restoring one without the other gives you broken image links or orphaned files.
- Reverse proxy — put nginx or Caddy in front with `client_max_body_size` at least matching `MAX_CONTENT_LENGTH` (25 MB), or uploads will be cut off by the proxy before Flask ever sees them.

---

## Troubleshooting

### "Invalid credentials" on login

The default admin is only created if the User table is empty. If you previously ran the app against a database that already had users, the default admin doesn't exist. Reset a known user's password via the shell (see Managing users).

### "Send test email" fails

- Gmail: make sure you're using an App Password, not the account password.
- Check that `smtp_use_tls` matches what your provider needs: 587 → TLS on (most common). 465 → TLS off, use SSL — the current code only supports STARTTLS on 587. For 465, set `MAIL_USE_SSL=True` in config.py. 25 → usually TLS off.
- Firewalls: many corporate networks block outbound SMTP. Try port 587 first.
- Look in the app console for the `app.logger.error(...)` line — it prints the exact SMTP exception.

### Expiry alerts aren't arriving

- Confirm the daily job time on `/config` — it uses the server's local time zone, not the browser's.
- Confirm at least one of your `alert_days` matches a vehicle's current `days_until_expiry` (check the dashboard "Days left" column).
- Check the app console for `Sent expiry alert for ...`.
- If you're running under gunicorn with `-w 2` or more, the job may be firing on the wrong worker or firing multiple times. Use `-w 1`.

### Photos don't upload from iPhone

- Confirm the site is served over HTTPS. iOS refuses camera access on HTTP.
- If photos upload but show a "Photo skipped" message in the flash area, it's likely a HEIC decoding error. Install pillow-heif and libheif-dev (Linux), or ask the user to switch iPhone camera to JPEG.
- If uploading a large photo just fails, check the reverse-proxy body size limit (`client_max_body_size` in nginx).

### Tables look broken on desktop

They shouldn't — the stacking behaviour only applies below 640 px viewport width. If they stack when they shouldn't, check the browser zoom level or your OS display scaling.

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
│   ├── base.html
│   ├── login.html
│   ├── dashboard.html
│   ├── vehicles.html
│   ├── vehicle_form.html
│   ├── vehicle_issues.html
│   ├── inspection_form.html
│   ├── issues.html
│   ├── issue_form.html
│   ├── issue_show.html
│   ├── issue_schedule.html
│   ├── issue_resolve.html
│   └── config.html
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

1. The database — `inspections.db` (SQLite) or your Postgres instance.
2. The uploads folder — `uploads/`.

Backup example (Linux, cron):

```bash
tar czf /backups/inspection_$(date +%F).tar.gz inspections.db uploads/
```

Restore is the reverse: stop the app, unpack over the original paths, restart.

Do not commit either the database or the uploads folder to git — `.gitignore` already excludes both.

---

## Security notes

- The SMTP password is stored in plaintext in the Setting table. If that's not acceptable for your environment, encrypt it with `cryptography.Fernet` keyed from `SECRET_KEY`, or leave the password blank in the DB and let `config.py` fall back to `.env` on every send.
- The default admin (`admin@example.com` / `changeme`) is only created when the User table is empty. Change it immediately — or delete it and create your own admin via the shell.
- Session cookies are signed by `SECRET_KEY`. Use a long random value from `python -c "import secrets; print(secrets.token_hex(32))"`.
- CSRF protection is on for every form via Flask-WTF's `hidden_tag()`.
- Login required on every route except `/login`. Use your reverse proxy's auth or an SSO in front of the app if it's exposed to the internet.
- File uploads never land in a public static folder — they're served by DB-ID lookup through authenticated routes.
- No public signup. Accounts only exist if an admin creates them via the shell.

---

## License

Internal use — do what you like with it.