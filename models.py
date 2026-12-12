"""
models.py
=========
SQLAlchemy models — the data layer of the app.

Entity overview
---------------
User             – login account, can be subscribed to one or more vehicles.
Vehicle          – a truck or a trailer. Tracks its own inspection history
                   and issue log, and has its own list of "notify users".
Inspection       – a single inspection event on a vehicle (valid 1 year).
Issue            – a problem found on a vehicle. Can be scheduled, assigned,
                   and eventually marked complete. Many per vehicle.
ImageAttachment  – an image attached to an issue or vehicle.
Setting          – global key/value config editable from the /config page.

Derived properties
------------------
Vehicle.expiry_date, .days_until_expiry, .status are computed from the latest
inspection and are never stored — so they stay correct as time passes without
needing a background updater.
"""

from datetime import date, datetime, timedelta
from flask_sqlalchemy import SQLAlchemy
from flask_login import UserMixin
from sqlalchemy import CheckConstraint
from werkzeug.security import generate_password_hash, check_password_hash

db = SQLAlchemy()


# -----------------------------------------------------------------------------
# Many-to-many: which users get emails about which vehicles.
# -----------------------------------------------------------------------------
vehicle_notify_users = db.Table(
    "vehicle_notify_users",
    db.Column("vehicle_id", db.Integer, db.ForeignKey("vehicle.id"), primary_key=True),
    db.Column("user_id",    db.Integer, db.ForeignKey("user.id"),    primary_key=True),
)


class User(UserMixin, db.Model):
    """Login account. is_admin gates /config and /users."""
    id            = db.Column(db.Integer, primary_key=True)
    email         = db.Column(db.String(120), unique=True, nullable=False)
    name          = db.Column(db.String(80))
    password_hash = db.Column(db.String(255))
    is_admin      = db.Column(db.Boolean, default=False)
    # Flask-Login uses this: if False, login_user() refuses and current
    # sessions treat the user as anonymous. That's how we "deactivate".
    is_active     = db.Column(db.Boolean, default=True, nullable=False)
    created_at    = db.Column(db.DateTime, default=datetime.utcnow)

    def set_password(self, pw):
        self.password_hash = generate_password_hash(pw)

    def check_password(self, pw):
        return check_password_hash(self.password_hash, pw)

    def __repr__(self):
        return f"<User {self.email} admin={self.is_admin} active={self.is_active}>"

class Vehicle(db.Model):
    """A truck or trailer. kind is 'vehicle' or 'trailer' (informational)."""
    id    = db.Column(db.Integer, primary_key=True)
    name  = db.Column(db.String(80), nullable=False)          # "Truck 12"
    plate = db.Column(db.String(20), unique=True, nullable=False)
    kind  = db.Column(db.String(20), default="vehicle")
    notes = db.Column(db.Text)

    inspections = db.relationship(
        "Inspection", backref="vehicle",
        cascade="all, delete-orphan",
        order_by="desc(Inspection.performed_on)")
    issues = db.relationship(
        "Issue", backref="vehicle",
        cascade="all, delete-orphan",
        order_by="desc(Issue.reported_on)")
    photo = db.relationship(
        "ImageAttachment", back_populates="vehicle", uselist=False,
        cascade="all, delete-orphan")

    # Users who receive emails about this vehicle (plus global recipients).
    notify_users = db.relationship("User", secondary=vehicle_notify_users,
                                   backref="subscribed_vehicles")

    # ----- derived helpers (not stored in the DB) -----

    @property
    def latest_inspection(self):
        return self.inspections[0] if self.inspections else None

    @property
    def expiry_date(self):
        """Inspection is valid for 1 year (365 days)."""
        insp = self.latest_inspection
        return (insp.performed_on + timedelta(days=365)) if insp else None

    @property
    def days_until_expiry(self):
        if not self.expiry_date:
            return None
        return (self.expiry_date - date.today()).days

    @property
    def status(self):
        """One of: missing | valid | expiring | expired. Drives the dashboard colour."""
        d = self.days_until_expiry
        if d is None:  return "missing"
        if d < 0:      return "expired"
        if d <= 30:    return "expiring"
        return "valid"


class Inspection(db.Model):
    """A single inspection event. The most recent one drives Vehicle.expiry_date."""
    id           = db.Column(db.Integer, primary_key=True)
    vehicle_id   = db.Column(db.Integer, db.ForeignKey("vehicle.id"), nullable=False)
    performed_on = db.Column(db.Date, nullable=False, default=date.today)
    performed_by = db.Column(db.String(120))
    notes        = db.Column(db.Text)
    created_at   = db.Column(db.DateTime, default=datetime.utcnow)


class Issue(db.Model):
    """
    A problem found on a vehicle. Lifecycle:

        open ──schedule──▶ scheduled ──(date passes)──▶ overdue
          │                     │                          │
          └─────────────────────┴──────complete───────────┴──▶ resolved
    """
    id          = db.Column(db.Integer, primary_key=True)
    vehicle_id  = db.Column(db.Integer, db.ForeignKey("vehicle.id"), nullable=False)
    title       = db.Column(db.String(160), nullable=False)
    description = db.Column(db.Text, nullable=False)
    severity    = db.Column(db.String(20), default="medium")
    reported_on = db.Column(db.Date, default=date.today)
    reported_by       = db.Column(db.String(120))   # display name or email (what the user typed)
    reported_by_email = db.Column(db.String(120))   # always a valid email — used for Reply-To
    email_sent  = db.Column(db.Boolean, default=False)

    # Scheduling
    scheduled_for = db.Column(db.Date)            # planned fix date
    assigned_to   = db.Column(db.String(120))     # free text, can be a name or email

    # Completion
    resolved        = db.Column(db.Boolean, default=False)
    resolved_on     = db.Column(db.Date)
    resolved_by     = db.Column(db.String(120))
    resolution_note = db.Column(db.Text)
    attachments = db.relationship(
        "ImageAttachment", back_populates="issue",
        cascade="all, delete-orphan",
        order_by="ImageAttachment.uploaded_at")

    @property
    def state(self):
        """Derived state used everywhere in the UI."""
        if self.resolved:
            return "resolved"
        if self.scheduled_for:
            return "overdue" if self.scheduled_for < date.today() else "scheduled"
        return "open"

    @property
    def days_until_scheduled(self):
        if not self.scheduled_for or self.resolved:
            return None
        return (self.scheduled_for - date.today()).days


class ImageAttachment(db.Model):
    """An image belonging to either one issue or one vehicle."""
    __table_args__ = (
        CheckConstraint(
            "(issue_id IS NOT NULL AND vehicle_id IS NULL) OR "
            "(issue_id IS NULL AND vehicle_id IS NOT NULL)",
            name="ck_image_attachment_single_owner",
        ),
    )

    id            = db.Column(db.Integer, primary_key=True)
    issue_id      = db.Column(db.Integer, db.ForeignKey("issue.id"))
    vehicle_id    = db.Column(db.Integer, db.ForeignKey("vehicle.id"), unique=True)
    filename      = db.Column(db.String(255), nullable=False)  # relative path
    original_name = db.Column(db.String(255))                  # as uploaded
    content_type  = db.Column(db.String(60))
    size_bytes    = db.Column(db.Integer)
    width         = db.Column(db.Integer)
    height        = db.Column(db.Integer)
    uploaded_at   = db.Column(db.DateTime, default=datetime.utcnow)
    uploaded_by   = db.Column(db.String(120))

    issue   = db.relationship("Issue", back_populates="attachments")
    vehicle = db.relationship("Vehicle", back_populates="photo")


class Setting(db.Model):
    """Global key/value store for settings edited on the /config page."""
    key   = db.Column(db.String(80), primary_key=True)
    value = db.Column(db.Text)

    # --- convenience accessors ---

    @staticmethod
    def get(key, default=None):
        s = db.session.get(Setting, key)
        return s.value if s else default

    @staticmethod
    def get_int(key, default):
        try:
            return int(Setting.get(key, default))
        except (TypeError, ValueError):
            return default

    @staticmethod
    def get_bool(key, default=False):
        raw = Setting.get(key)
        if raw is None:
            return default
        return raw.lower() in ("1", "true", "yes", "on")

    @staticmethod
    def get_list(key, default):
        raw = Setting.get(key)
        if not raw:
            return default
        return [x.strip() for x in raw.split(",") if x.strip()]

    @staticmethod
    def set(key, value):
        s = db.session.get(Setting, key)
        if s:
            s.value = str(value)
        else:
            db.session.add(Setting(key=key, value=str(value)))


# Defaults written to the Setting table on first boot.
DEFAULT_SETTINGS = {
    "alert_days":             "30,14,7,0",
    "alert_hour":             "7",
    "alert_minute":           "0",
    "smtp_server":            "smtp.gmail.com",
    "smtp_port":              "587",
    "smtp_use_tls":           "1",
    "smtp_username":          "",
    "smtp_password":          "",
    "mail_sender":            "no-reply@example.com",
    "global_recipients":      "",
    "attachment_retention_days": "365",
}


def seed_settings():
    """Insert any missing default settings. Safe to call on every boot."""
    for k, v in DEFAULT_SETTINGS.items():
        if db.session.get(Setting, k) is None:
            db.session.add(Setting(key=k, value=v))
    db.session.commit()