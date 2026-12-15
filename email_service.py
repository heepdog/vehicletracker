"""
email_service.py
================
All outgoing email lives here so the business logic stays clean.

Two kinds of email:
  - Inspection expiry alerts (sent by the daily scheduler job).
  - Issue reports / issue resolved notices (sent on user action).

SMTP credentials are read from the Setting table at send time so that
/config edits take effect immediately without an app restart.
Per-vehicle subscribers are combined with global recipients — everyone
gets a copy, with duplicates removed.
"""

from flask_mail import Message, Mail
from flask import current_app
import os

from models import Setting
from storage import thumb_path
from config import decrypt_secret

mail = Mail()

def _refresh_mail_config():
    """Copy the current SMTP settings from DB into Flask-Mail."""
    port = Setting.get_int("smtp_port", current_app.config.get("MAIL_PORT", 587))
    use_tls = Setting.get_bool("smtp_use_tls", True)
    # Automatically use SSL on port 465 unless explicitly configured otherwise
    use_ssl = Setting.get_bool("smtp_use_ssl", port == 465)

    current_app.config.update(
        MAIL_SERVER         = Setting.get("smtp_server", current_app.config.get("MAIL_SERVER")),
        MAIL_PORT           = port,
        MAIL_USE_TLS        = False if use_ssl else use_tls,
        MAIL_USE_SSL        = use_ssl,
        MAIL_USERNAME       = Setting.get("smtp_username", current_app.config.get("MAIL_USERNAME")),
        MAIL_PASSWORD       = decrypt_secret(Setting.get("smtp_password", current_app.config.get("MAIL_PASSWORD"))),
        MAIL_DEFAULT_SENDER = Setting.get("mail_sender", current_app.config.get("MAIL_DEFAULT_SENDER")),
    )
    # Re-bind Flask-Mail's internal state to pick up the updated config
    mail.init_app(current_app)




def _all_recipients(vehicle=None):
    """Union of the vehicle's subscribers + the global recipients, deduped."""
    emails = set()
    if vehicle:
        emails.update(u.email for u in vehicle.notify_users)
    emails.update(Setting.get_list("global_recipients", []))
    return sorted(emails)


def send_email(subject, recipients, body):
    """Low-level send. Caller is responsible for content."""
    if not recipients:
        return
    _refresh_mail_config()
    msg = Message(subject=subject, recipients=recipients, body=body)
    mail.send(msg)


def send_inspection_alert(vehicle, days_left):
    """Expiry alert — fired by the scheduler when a checkpoint day is reached."""
    recipients = _all_recipients(vehicle)
    if not recipients:
        current_app.logger.warning(f"No recipients configured for {vehicle.plate}")
        return
    subject = f"[Inspection] {vehicle.name} ({vehicle.plate}) expires in {days_left} days"
    body = (
        f"Vehicle/Trailer: {vehicle.name}\n"
        f"Plate: {vehicle.plate}\n"
        f"Type: {vehicle.kind}\n"
        f"Current inspection: {vehicle.latest_inspection.performed_on}\n"
        f"Expires on: {vehicle.expiry_date}\n"
        f"Days remaining: {days_left}\n\n"
        f"Please schedule a new inspection.\n"
    )
    send_email(subject, recipients, body)


def send_issue_report(issue, attachments=None, is_update=False):
    """Email an issue report or update. Inlines thumbnails via CID.

    Reply-To is set to the reporter's email so recipients can reply directly
    to the person who found the issue.
    """
    v = issue.vehicle
    recipients = _all_recipients(v)
    if not recipients:
        current_app.logger.warning(f"No recipients configured for {v.plate}")
        return

    subject_prefix = "ISSUE UPDATE" if is_update else "ISSUE"
    subject = f"[{subject_prefix} {issue.severity.upper()}] {v.name} ({v.plate}) - {issue.title}"
    body = (
        f"{'An issue has been updated' if is_update else 'A new issue has been reported'} "
        f"for {v.name} ({v.plate}).\n\n"
        f"Title: {issue.title}\n"
        f"Severity: {issue.severity}\n"
        f"Reported by: {issue.reported_by}\n"
        f"Reported on: {issue.reported_on}\n"
        f"Scheduled for: {issue.scheduled_for or 'not scheduled'}\n"
        f"Assigned to: {issue.assigned_to or 'unassigned'}\n\n"
        f"Description:\n{issue.description}\n"
    )
    if attachments or is_update:
        base = current_app.config.get("PUBLIC_URL", "")
        if attachments:
            body += f"\n{len(attachments)} photo(s) attached.\n"
        body += f"View online: {base}/issues/{issue.id}\n"

    _refresh_mail_config()

    # Reply-To: prefer the guaranteed-email column, fall back to reported_by
    # if it happens to look like an email (legacy rows created before this change).
    reply_to = issue.reported_by_email
    if not reply_to and issue.reported_by and "@" in issue.reported_by:
        reply_to = issue.reported_by

    msg = Message(
        subject=subject,
        recipients=recipients,
        body=body,
        reply_to=reply_to,
    )

    for att in attachments or []:
        p = thumb_path(att)
        if os.path.exists(p):
            with open(p, "rb") as fh:
                msg.attach(
                    filename=os.path.basename(p),
                    content_type="image/jpeg",
                    data=fh.read(),
                    disposition="inline",
                    headers=[("Content-ID", f"<thumb-{att.id}>")],
                )
    mail.send(msg)
    issue.email_sent = True


def send_issue_resolved_email(issue):
    """Sent when the issue is marked complete.

    Reply-To is set to whoever marked it resolved (always a valid email,
    since resolved_by is populated from current_user.email).
    """
    v = issue.vehicle
    recipients = _all_recipients(v)
    if not recipients:
        return

    subject = f"[RESOLVED] {v.name} ({v.plate}) - {issue.title}"
    body = (
        f"The following issue has been marked complete.\n\n"
        f"Vehicle: {v.name} ({v.plate})\n"
        f"Issue: {issue.title}\n"
        f"Severity: {issue.severity}\n"
        f"Reported: {issue.reported_on} by {issue.reported_by}\n"
        f"Resolved: {issue.resolved_on} by {issue.resolved_by}\n\n"
        f"Resolution note:\n{issue.resolution_note or '(none)'}\n"
    )

    _refresh_mail_config()

    # resolved_by is always an email address — set it as Reply-To so anyone
    # with questions can answer directly to the person who closed it.
    reply_to = issue.resolved_by if issue.resolved_by and "@" in issue.resolved_by else None

    msg = Message(
        subject=subject,
        recipients=recipients,
        body=body,
        reply_to=reply_to,
    )
    mail.send(msg)
