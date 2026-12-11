"""
scheduler.py
============
Background jobs (APScheduler).

Two jobs are registered:
  1. daily_expiry_check   – emails expiry alerts at the configured time.
  2. cleanup_attachments  – purges photos older than the retention window.

IMPORTANT: in production, run only ONE worker process running the scheduler
(e.g. gunicorn -w 1), or use Celery Beat / external cron. Multiple workers
would send duplicate emails.
"""

from apscheduler.schedulers.background import BackgroundScheduler
from datetime import date, timedelta

from models import Setting, Vehicle, Issue, db
from email_service import send_inspection_alert

scheduler = BackgroundScheduler()
JOB_EXPIRY = "daily_expiry_check"
JOB_CLEAN  = "cleanup_attachments"


# -----------------------------------------------------------------------------
# Job 1 — daily expiry alerts
# -----------------------------------------------------------------------------
def check_expirations(app):
    """Send an alert for any vehicle whose days_until_expiry matches a checkpoint."""
    with app.app_context():
        # List like [30, 14, 7, 0]
        alert_days = [int(x) for x in Setting.get_list("alert_days", ["30","14","7","0"])]
        for v in Vehicle.query.all():
            d = v.days_until_expiry
            if d is None:
                continue
            if d in alert_days:
                try:
                    send_inspection_alert(v, d)
                    app.logger.info(f"Sent expiry alert for {v.plate} ({d} days)")
                except Exception as e:
                    app.logger.error(f"Expiry alert failed for {v.plate}: {e}")


# -----------------------------------------------------------------------------
# Job 2 — weekly image cleanup
# -----------------------------------------------------------------------------
def cleanup_old_attachments(app):
    """Delete photos for issues resolved more than N days ago (per Setting)."""
    from storage import delete_issue_files
    with app.app_context():
        days = Setting.get_int("attachment_retention_days", 365)
        if days <= 0:
            return  # 0 or negative means "keep forever"
        cutoff = date.today() - timedelta(days=days)
        stale = Issue.query.filter(
            Issue.resolved == True,
            Issue.resolved_on < cutoff,
        ).all()
        for issue in stale:
            if issue.attachments:
                delete_issue_files(issue.id)
                for a in list(issue.attachments):
                    db.session.delete(a)
                app.logger.info(f"Purged attachments for issue {issue.id}")
        db.session.commit()


# -----------------------------------------------------------------------------
# Registration
# -----------------------------------------------------------------------------
def _schedule_jobs(app):
    """(Re)register the cron triggers from DB settings."""
    hour   = Setting.get_int("alert_hour", 7)
    minute = Setting.get_int("alert_minute", 0)

    scheduler.add_job(
        func=lambda: check_expirations(app),
        trigger="cron", hour=hour, minute=minute,
        id=JOB_EXPIRY, replace_existing=True,
    )
    scheduler.add_job(
        func=lambda: cleanup_old_attachments(app),
        trigger="cron", day_of_week="sun", hour=3, minute=0,
        id=JOB_CLEAN, replace_existing=True,
    )
    return hour, minute


def start_scheduler(app):
    """Call once from app startup."""
    with app.app_context():
        _schedule_jobs(app)
    if not scheduler.running:
        scheduler.start()


def reschedule(app):
    """Call after the admin edits times on the /config page."""
    with app.app_context():
        return _schedule_jobs(app)