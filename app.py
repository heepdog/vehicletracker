"""
app.py
======
The main Flask application. Routes are grouped as:

  AUTH         /login, /logout
  DASHBOARD    /
  VEHICLES     /vehicles, /vehicles/new, /vehicles/<id>/inspect
  ISSUES       /issues, /issues/<id>, /issues/<id>/schedule, /issues/<id>/resolve
               /vehicles/<id>/issues/new, /vehicles/<id>/issues
  ATTACHMENTS  /attachments/<id>, /attachments/<id>/thumb
  CONFIG       /config, /config/test-email  (admin only)

Roles: everyone logged in can view/edit vehicles and issues. Only users
with is_admin=True can reach /config.
"""

import os
from datetime import date
from functools import wraps
from sqlalchemy import case

from flask import (Flask, render_template, redirect, url_for, request,
                   flash, abort, send_file)
from flask_login import (LoginManager, login_user, logout_user,
                         login_required, current_user)

from config import Config, encrypt_secret, decrypt_secret
from models import (db, seed_settings, User, Vehicle, Inspection, Issue,
                    ImageAttachment, Setting)
from forms import (LoginForm, VehicleForm, InspectionForm, IssueForm,
                   IssueScheduleForm, IssueResolveForm, SettingsForm, UserForm, UserEditForm)
from email_service import mail, send_issue_report, send_issue_resolved_email
from scheduler import start_scheduler, reschedule
from storage import save_image, full_path, thumb_path, delete_image
from flask_wtf.csrf import generate_csrf

import markdown  # <-- Add this import at the top

# -----------------------------------------------------------------------------
# App & extension wiring
# -----------------------------------------------------------------------------
app = Flask(__name__)
app.config.from_object(Config)

@app.context_processor
def inject_csrf_token():
    return {"csrf_token_input": generate_csrf}

db.init_app(app)
mail.init_app(app)

login_manager = LoginManager(app)
login_manager.login_view = "login"


@login_manager.user_loader
def load_user(uid):
    user = db.session.get(User, int(uid))
    return user if (user and user.is_active) else None


def admin_required(f):
    """Decorator: aborts with 403 unless the logged-in user is an admin."""
    @wraps(f)
    def wrapper(*args, **kwargs):
        if not current_user.is_authenticated or not current_user.is_admin:
            abort(403)
        return f(*args, **kwargs)
    return wrapper


# =============================================================================
# AUTH
# =============================================================================
@app.route("/login", methods=["GET", "POST"])
def login():
    form = LoginForm()
    if form.validate_on_submit():
        user = User.query.filter_by(email=form.email.data.lower()).first()
        if user and user.is_active and user.check_password(form.password.data):
            login_user(user)
            return redirect(url_for("dashboard"))
        flash("Invalid credentials", "error")
    return render_template("login.html", form=form)


@app.route("/logout", methods=["POST"])
@login_required
def logout():
    logout_user()
    return redirect(url_for("login"))


# =============================================================================
# DASHBOARD
# =============================================================================
@app.route("/")
@login_required
def dashboard():
    """
    Shows: 4 status counters, all vehicles with their inspection status,
    overdue fixes, upcoming fixes (next 7 days), and the top open issues.
    """
    vehicles    = Vehicle.query.order_by(Vehicle.name).all()
    open_issues = Issue.query.filter_by(resolved=False).all()
    today       = date.today()

    overdue  = [i for i in open_issues if i.scheduled_for and i.scheduled_for < today]
    upcoming = [i for i in open_issues
                if i.scheduled_for
                and today <= i.scheduled_for
                and (i.scheduled_for - today).days <= 7]

    counts = {
        "valid":       sum(1 for v in vehicles if v.status == "valid"),
        "expiring":    sum(1 for v in vehicles if v.status == "expiring"),
        "expired":     sum(1 for v in vehicles if v.status == "expired"),
        "missing":     sum(1 for v in vehicles if v.status == "missing"),
        "open_issues": len(open_issues),
        "overdue":     len(overdue),
    }

    return render_template(
        "dashboard.html",
        vehicles=vehicles,
        open_issues=open_issues[:8],
        overdue=overdue,
        upcoming=upcoming,
        counts=counts,
        today=today,
    )


# =============================================================================
# VEHICLES
# =============================================================================
@app.route("/vehicles")
@login_required
def vehicles():
    return render_template("vehicles.html",
                           vehicles=Vehicle.query.order_by(Vehicle.name).all())


@app.route("/vehicles/<int:vid>")
@login_required
def vehicle_show(vid):
    vehicle = Vehicle.query.get_or_404(vid)
    return render_template("vehicle_show.html", vehicle=vehicle)


@app.route("/vehicles/new", methods=["GET", "POST"])
@login_required
def vehicle_new():
    """Create a vehicle and choose who gets notified about it."""
    form = VehicleForm()
    form.photo.data = next(
        (photo for photo in request.files.getlist("photo") if photo.filename), None)
    users = User.query.order_by(User.email).all()
    form.notify_users.choices = [(u.id, u.email) for u in users]
    if form.validate_on_submit():
        v = Vehicle(
            name=form.name.data,
            plate=form.plate.data.upper(),
            kind=form.kind.data,
            notes=form.notes.data,
        )
        v.notify_users = User.query.filter(User.id.in_(form.notify_users.data)).all()
        db.session.add(v)
        try:
            photo_data = save_image(form.photo.data)
        except ValueError as exc:
            db.session.rollback()
            form.photo.errors.append(str(exc))
            return render_template("vehicle_form.html", form=form)
        if photo_data:
            v.photo = ImageAttachment(
                uploaded_by=current_user.email, **photo_data)
        db.session.commit()
        flash("Vehicle created", "success")
        return redirect(url_for("vehicles"))
    return render_template("vehicle_form.html", form=form)


@app.route("/vehicles/<int:vid>/inspect", methods=["GET", "POST"])
@login_required
def inspection_new(vid):
    """Record a new inspection — this resets the 1-year clock for the vehicle."""
    v = Vehicle.query.get_or_404(vid)
    form = InspectionForm()
    if form.validate_on_submit():
        db.session.add(Inspection(
            vehicle_id=v.id,
            performed_on=form.performed_on.data,
            performed_by=form.performed_by.data,
            notes=form.notes.data,
        ))
        db.session.commit()
        flash(f"Inspection recorded for {v.name}", "success")
        return redirect(url_for("dashboard"))
    return render_template("inspection_form.html", form=form, vehicle=v)


@app.route("/inspections/<int:iid>")
@login_required
def inspection_show(iid):
    inspection = Inspection.query.get_or_404(iid)
    return render_template("inspection_show.html", inspection=inspection)


@app.route("/vehicles/<int:vid>/edit", methods=["GET", "POST"])
@login_required
def vehicle_edit(vid):
    """Edit a vehicle's details and update its notify recipients."""
    v = Vehicle.query.get_or_404(vid)
    form = VehicleForm(obj=v)
    form.photo.data = next(
        (photo for photo in request.files.getlist("photo") if photo.filename), None)
    
    users = User.query.order_by(User.email).all()
    form.notify_users.choices = [(u.id, u.email) for u in users]

    # Pre-select the users currently linked to this vehicle
    if request.method == "GET":
        form.notify_users.data = [u.id for u in v.notify_users]

    if form.validate_on_submit():
        try:
            photo_data = save_image(form.photo.data)
        except ValueError as exc:
            form.photo.errors.append(str(exc))
            return render_template("vehicle_form.html", form=form, vehicle=v)

        old_photo_filename = None
        v.name  = form.name.data
        v.plate = form.plate.data.upper()
        v.kind  = form.kind.data
        v.notes = form.notes.data
        
        # Update the many-to-many relationship
        v.notify_users = User.query.filter(User.id.in_(form.notify_users.data)).all()
        if photo_data:
            if v.photo:
                old_photo_filename = v.photo.filename
                for key, value in photo_data.items():
                    setattr(v.photo, key, value)
                v.photo.uploaded_by = current_user.email
            else:
                v.photo = ImageAttachment(
                    uploaded_by=current_user.email, **photo_data)
        
        db.session.commit()
        if old_photo_filename:
            delete_image(old_photo_filename)
        flash(f"Vehicle {v.name} updated", "success")
        return redirect(url_for("vehicles"))

    return render_template("vehicle_form.html", form=form, vehicle=v)


# =============================================================================
# ISSUES
# =============================================================================
@app.route("/issues")
@login_required
def issues():
    """
    The work queue. Filterable by state/vehicle/severity/assignee.
    Ordering surfaces overdue items first, then by scheduled date.
    """
    state      = request.args.get("state", "active")  # active|open|scheduled|overdue|resolved|all
    vehicle_id = request.args.get("vehicle", type=int)
    severity   = request.args.get("severity")
    assignee   = request.args.get("assignee")

    q = Issue.query
    if state == "active":
        q = q.filter(Issue.resolved == False)
    elif state == "open":
        q = q.filter(Issue.resolved == False, Issue.scheduled_for.is_(None))
    elif state == "scheduled":
        q = q.filter(Issue.resolved == False, Issue.scheduled_for.isnot(None))
    elif state == "overdue":
        q = q.filter(Issue.resolved == False,
                     Issue.scheduled_for.isnot(None),
                     Issue.scheduled_for < date.today())
    elif state == "resolved":
        q = q.filter(Issue.resolved == True)

    if vehicle_id: q = q.filter(Issue.vehicle_id == vehicle_id)
    if severity:   q = q.filter(Issue.severity == severity)
    if assignee:   q = q.filter(Issue.assigned_to.ilike(f"%{assignee}%"))

    order = case((Issue.scheduled_for.is_(None), 1), else_=0).asc()
    rows = q.order_by(order, Issue.scheduled_for.asc(), Issue.reported_on.desc()).all()

    return render_template(
        "issues.html",
        issues=rows,
        state=state, vehicle_id=vehicle_id, severity=severity, assignee=assignee,
        vehicles=Vehicle.query.order_by(Vehicle.name).all(),
        today=date.today(),
    )


@app.route("/issues/<int:iid>")
@login_required
def issue_show(iid):
    """Detail view with photo gallery and action buttons."""
    issue = Issue.query.get_or_404(iid)
    return render_template("issue_show.html", issue=issue)


@app.route("/vehicles/<int:vid>/issues")
@login_required
def vehicle_issues(vid):
    """Every issue ever reported for one vehicle (open and resolved)."""
    v = Vehicle.query.get_or_404(vid)
    return render_template("vehicle_issues.html", vehicle=v, issues=v.issues)


@app.route("/vehicles/<int:vid>/issues/new", methods=["GET", "POST"])
@login_required
def issue_new(vid):
    """Report a new issue. Saves photos first, then sends the email."""
    v = Vehicle.query.get_or_404(vid)
    form = IssueForm()
    if form.validate_on_submit():

        # The reporter's display value is whatever they typed (or their email as fallback).
        # The reporter's *email* is always current_user.email — that's what we use for Reply-To.
        display = (form.reported_by.data or "").strip() or current_user.email
        issue = Issue(
            vehicle_id=v.id,
            title=form.title.data,
            description=form.description.data,
            severity=form.severity.data,
            reported_by=display,
            reported_by_email=current_user.email,
            scheduled_for=form.scheduled_for.data,
            assigned_to=form.assigned_to.data,
        )
      
        db.session.add(issue)
        db.session.flush()   # need issue.id before writing files

        saved = []
        for f in (form.photos.data or []):
            if not f:
                continue
            try:
                meta = save_image(f)
                if meta:
                    meta.update(uploaded_by=current_user.email)
                    att = ImageAttachment(issue_id=issue.id, **meta)
                    db.session.add(att)
                    saved.append(att)
            except Exception as e:
                app.logger.warning(f"Photo skipped ({f.filename}): {e}")
                flash(f"Could not attach {f.filename}: {e}", "warning")

        db.session.flush()   # assign IDs to attachments (needed for CID headers)

        try:
            send_issue_report(issue, attachments=saved)
        except Exception as e:
            app.logger.error(f"Email failed: {e}")
            flash("Issue saved but email failed to send", "warning")

        db.session.commit()
        flash("Issue reported and email sent", "success")
        return redirect(url_for("issue_show", iid=issue.id))

    return render_template("issue_form.html", form=form, vehicle=v)

@app.route("/issues/<int:iid>/edit", methods=["GET", "POST"])
@login_required
def issue_edit(iid):
    """Edit an existing issue, change priority, or append new photos."""
    issue = Issue.query.get_or_404(iid)
    
    # Populate the form with the current issue data on GET
    form = IssueForm(obj=issue)
    
    if form.validate_on_submit():
        # Update text fields
        issue.title = form.title.data
        issue.description = form.description.data
        issue.severity = form.severity.data
        
        # Only update schedule/assignee if they were filled in
        issue.scheduled_for = form.scheduled_for.data
        issue.assigned_to = form.assigned_to.data

        # Handle new photo uploads (append to existing ones)
        saved = []
        for f in (form.photos.data or []):
            if not f:
                continue
            try:
                meta = save_image(f)
                if meta:
                    meta.update(uploaded_by=current_user.email)
                    att = ImageAttachment(issue_id=issue.id, **meta)
                    db.session.add(att)
                    saved.append(att)
            except Exception as e:
                app.logger.warning(f"Photo skipped ({f.filename}): {e}")
                flash(f"Could not attach {f.filename}: {e}", "warning")

        db.session.flush() # Give new attachments IDs

        # Added photos continue to trigger an email; the explicit action can
        # also send the update when no new photos were attached.
        if saved or request.form.get("action") == "save_and_email":
            try:
                send_issue_report(issue, attachments=saved, is_update=True)
                flash("Issue updated and emailed to subscribers", "success")
            except Exception as e:
                app.logger.error(f"Email failed: {e}")
                flash("Issue updated, but email failed to send", "warning")
        else:
            flash("Issue updated successfully", "success")

        db.session.commit()
        return redirect(url_for("issue_show", iid=issue.id))

    return render_template("issue_form.html", form=form, vehicle=issue.vehicle, issue=issue)


@app.route("/issues/<int:iid>/schedule", methods=["GET", "POST"])
@login_required
def issue_schedule(iid):
    """Set / change the planned fix date and assignee."""
    issue = Issue.query.get_or_404(iid)
    form = IssueScheduleForm(obj=issue)
    if form.validate_on_submit():
        issue.scheduled_for = form.scheduled_for.data
        issue.assigned_to   = form.assigned_to.data
        db.session.commit()
        flash("Schedule updated", "success")
        return redirect(url_for("issues"))
    return render_template("issue_schedule.html", form=form, issue=issue)


@app.route("/issues/<int:iid>/resolve", methods=["GET", "POST"])
@login_required
def issue_resolve(iid):
    """Mark complete + optional resolution note + optional RESOLVED email."""
    issue = Issue.query.get_or_404(iid)
    form = IssueResolveForm()
    if form.validate_on_submit():
        issue.resolved        = True
        issue.resolved_on     = date.today()
        issue.resolved_by     = current_user.email
        issue.resolution_note = form.resolution_note.data
        if form.notify.data:
            try:
                send_issue_resolved_email(issue)
            except Exception as e:
                app.logger.error(f"Resolved email failed: {e}")
                flash("Issue closed but email failed", "warning")
        db.session.commit()
        flash("Issue marked complete", "success")
        return redirect(url_for("issues"))
    return render_template("issue_resolve.html", form=form, issue=issue)


# =============================================================================
# ATTACHMENTS
# =============================================================================
@app.route("/attachments/<int:aid>")
@login_required
def attachment_full(aid):
    """Stream the full-size image. Served by DB id (no path traversal risk)."""
    att = ImageAttachment.query.get_or_404(aid)
    return send_file(full_path(att), mimetype=att.content_type or "image/jpeg",
                     max_age=3600)


@app.route("/attachments/<int:aid>/thumb")
@login_required
def attachment_thumb(aid):
    """Stream the thumbnail. Falls back to the full image if missing."""
    att = ImageAttachment.query.get_or_404(aid)
    p = thumb_path(att)
    if not os.path.exists(p):
        p = full_path(att)
    return send_file(p, mimetype="image/jpeg", max_age=3600)

# =============================================================================
# USERS (admin only)
# =============================================================================
@app.route("/users")
@login_required
@admin_required
def users():
    """List every user with quick stats."""
    all_users = User.query.order_by(User.email).all()
    return render_template("users.html", users=all_users)


@app.route("/users/new", methods=["GET", "POST"])
@login_required
@admin_required
def user_new():
    form = UserForm()
    if form.validate_on_submit():
        email = form.email.data.lower().strip()
        if User.query.filter_by(email=email).first():
            flash("A user with that email already exists", "error")
            return render_template("user_form.html", form=form, mode="new")

        u = User(
            email=email,
            name=(form.name.data or "").strip() or None,
            is_admin=form.is_admin.data,
            is_active=form.is_active.data,
        )
        u.set_password(form.password.data)
        db.session.add(u)
        db.session.commit()
        flash(f"User {u.email} created", "success")
        return redirect(url_for("users"))

    return render_template("user_form.html", form=form, mode="new")


@app.route("/users/<int:uid>/edit", methods=["GET", "POST"])
@login_required
@admin_required
def user_edit(uid):
    u = User.query.get_or_404(uid)
    form = UserEditForm(obj=u)

    if form.validate_on_submit():
        email = form.email.data.lower().strip()
        # Email uniqueness — allow keeping the same email.
        clash = User.query.filter(User.email == email, User.id != u.id).first()
        if clash:
            flash("Another user already has that email", "error")
            return render_template("user_form.html", form=form, mode="edit", user=u)

        # Self-protection: don't let the acting admin demote or deactivate themselves.
        if u.id == current_user.id:
            if not form.is_admin.data:
                flash("You can't remove your own admin role", "error")
                return render_template("user_form.html", form=form, mode="edit", user=u)
            if not form.is_active.data:
                flash("You can't deactivate your own account", "error")
                return render_template("user_form.html", form=form, mode="edit", user=u)

        u.email     = email
        u.name      = (form.name.data or "").strip() or None
        u.is_admin  = form.is_admin.data
        u.is_active = form.is_active.data
        if form.new_password.data:
            u.set_password(form.new_password.data)
        db.session.commit()
        flash(f"User {u.email} updated", "success")
        return redirect(url_for("users"))

    return render_template("user_form.html", form=form, mode="edit", user=u)


@app.route("/users/<int:uid>/toggle-active", methods=["POST"])
@login_required
@admin_required
def user_toggle_active(uid):
    """Quick enable/disable from the list view."""
    u = User.query.get_or_404(uid)
    if u.id == current_user.id:
        flash("You can't deactivate your own account", "error")
        return redirect(url_for("users"))
    u.is_active = not u.is_active
    db.session.commit()
    flash(f"{u.email} is now {'active' if u.is_active else 'inactive'}", "success")
    return redirect(url_for("users"))


# =============================================================================
# CONFIG (admin only)
# =============================================================================
@app.route("/config", methods=["GET", "POST"])
@login_required
@admin_required
def config():
    form = SettingsForm()

    # Populate form with current values on GET.
    if request.method == "GET":
        form.alert_days.data        = Setting.get("alert_days", "30,14,7,0")
        form.alert_hour.data        = Setting.get_int("alert_hour", 7)
        form.alert_minute.data      = Setting.get_int("alert_minute", 0)
        form.smtp_server.data       = Setting.get("smtp_server", "")
        form.smtp_port.data         = Setting.get_int("smtp_port", 587)
        form.smtp_use_tls.data      = Setting.get_bool("smtp_use_tls", True)
        form.smtp_username.data     = Setting.get("smtp_username", "")
        form.mail_sender.data       = Setting.get("mail_sender", "")
        form.global_recipients.data = Setting.get("global_recipients", "")

    if form.validate_on_submit():
        # Validate alert days are integers.
        try:
            [int(x) for x in form.alert_days.data.split(",") if x.strip()]
        except ValueError:
            flash("Alert days must be comma-separated integers", "error")
            return render_template("config.html", form=form)

        Setting.set("alert_days",        form.alert_days.data)
        Setting.set("alert_hour",        form.alert_hour.data)
        Setting.set("alert_minute",      form.alert_minute.data)
        Setting.set("smtp_server",       form.smtp_server.data)
        Setting.set("smtp_port",         form.smtp_port.data)
        Setting.set("smtp_use_tls",      "1" if form.smtp_use_tls.data else "0")
        Setting.set("smtp_username",     form.smtp_username.data or "")
        # Only overwrite the password if a new one was typed.
        if form.smtp_password.data:
            Setting.set("smtp_password", encrypt_secret(form.smtp_password.data))
            Setting.set("mail_sender",       form.mail_sender.data)
        Setting.set("global_recipients", form.global_recipients.data or "")
        db.session.commit()

        h, m = reschedule(app)
        flash(f"Settings saved. Daily check now runs at {h:02d}:{m:02d}.", "success")
        return redirect(url_for("config"))
    elif request.method == "POST":
        for field, errors in form.errors.items():
            for error in errors:
                flash(f"Error in {getattr(form, field).label.text}: {error}", "error")

    return render_template("config.html", form=form)


@app.route("/config/test-email", methods=["POST"])
@login_required
@admin_required
def config_test_email():
    """Fire a small test email to confirm SMTP settings work."""
    from email_service import send_email
    recipients = Setting.get_list("global_recipients", []) or [current_user.email]
    try:
        send_email(
            subject="[Inspection Tracker] Test email",
            recipients=recipients,
            body="If you received this, SMTP settings on the /config page are working.",
        )
        flash(f"Test email sent to {', '.join(recipients)}", "success")
    except Exception as e:
        app.logger.exception("Test email failed")
        flash(f"Test email failed: {e}", "error")
    return redirect(url_for("config"))

# =============================================================================
# HELP / DOCUMENTATION
# =============================================================================
@app.route("/help")
@login_required
def help_page():
    """Reads the README.md and extracts only the User Documentation."""
    readme_path = os.path.join(app.root_path, "README.md")
    
    try:
        with open(readme_path, "r", encoding="utf-8") as f:
            content = f.read()
    except FileNotFoundError:
        return "README.md not found on the server.", 404

    # Extract only the text between our markers
    start_marker = "<!-- USER_DOCS_START -->"
    end_marker = "<!-- USER_DOCS_END -->"
    
    if start_marker in content and end_marker in content:
        # Split the text and grab the middle part
        user_content = content.split(start_marker)[1].split(end_marker)[0]
    else:
        # Fallback: if markers are missing, show the whole file
        user_content = content

    # Convert the extracted Markdown to HTML
    html_content = markdown.markdown(user_content, extensions=['fenced_code', 'tables'])
    
    return render_template("help.html", content=html_content)

@app.route("/help/admin")
@login_required
@admin_required  # Only admins can see this
def help_admin():
    """Shows the FULL README, intended for admins."""
    readme_path = os.path.join(app.root_path, "README.md")
    
    try:
        with open(readme_path, "r", encoding="utf-8") as f:
            content = f.read()
    except FileNotFoundError:
        return "README.md not found on the server.", 404

    # Render the ENTIRE markdown file
    html_content = markdown.markdown(content, extensions=['fenced_code', 'tables'])
    
    return render_template("help.html", content=html_content, is_admin_view=True)

# =============================================================================
# Boot
# =============================================================================
def bootstrap():
    """Create tables, seed default settings, create first admin if none exists."""
    with app.app_context():
        db.create_all()
        seed_settings()
        if not User.query.first():
            admin = User(email="admin@example.com", name="Admin", is_admin=True)
            admin.set_password("changeme")
            db.session.add(admin)
            db.session.commit()
            print("Created default admin: admin@example.com / changeme")

# =============================================================================
# After-request security headers
# =============================================================================
@app.after_request
def add_security_headers(response):
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "SAMEORIGIN"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    return response

bootstrap()
start_scheduler(app)

if __name__ == "__main__":
    app.run(debug=True)
