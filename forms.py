"""
forms.py
========
WTForms definitions for every form in the app.
Using Flask-WTF means we get CSRF protection for free on every POST.
"""

from datetime import date
from flask_wtf import FlaskForm
from flask_wtf.file import MultipleFileField, FileAllowed
from wtforms import (StringField, TextAreaField, SelectField, FileField,
                     SelectMultipleField, DateField, PasswordField,
                     SubmitField, IntegerField, BooleanField)
from wtforms.validators import DataRequired, InputRequired, Email, Optional, NumberRange
from wtforms.validators import EqualTo, Length



class LoginForm(FlaskForm):
    email    = StringField("Email", validators=[DataRequired(), Email()])
    password = PasswordField("Password", validators=[DataRequired()])
    submit   = SubmitField("Sign in")


class VehicleForm(FlaskForm):
    name         = StringField("Name", validators=[DataRequired()])
    plate        = StringField("Plate", validators=[DataRequired()])
    kind         = SelectField("Type", choices=[("vehicle", "Vehicle"), ("trailer", "Trailer")])
    notes        = TextAreaField("Notes", validators=[Optional()])
    photo        = FileField("Vehicle photo",
                             validators=[FileAllowed(["jpg", "jpeg", "png", "webp", "heic", "heif"],
                                                     "Images only!")])
    notify_users = SelectMultipleField("Notify users", coerce=int)
    submit       = SubmitField("Save")


class InspectionForm(FlaskForm):
    performed_on = DateField("Performed on", default=date.today, validators=[DataRequired()])
    performed_by = StringField("Performed by", validators=[Optional()])
    notes        = TextAreaField("Notes", validators=[Optional()])
    submit       = SubmitField("Record inspection")


class IssueForm(FlaskForm):
    """Report a brand-new issue. Photos are optional but commonly used on mobile."""
    title         = StringField("Title", validators=[DataRequired()])
    description   = TextAreaField("Description", validators=[DataRequired()])
    severity      = SelectField("Severity",
                                choices=[("low","Low"),("medium","Medium"),("high","High")])
    reported_by   = StringField("Reported by (optional)", validators=[Optional()])
    scheduled_for = DateField("Schedule fix for (optional)", validators=[Optional()])
    assigned_to   = StringField("Assigned to (optional)", validators=[Optional()])
    photos        = MultipleFileField(
        "Photos",
        validators=[FileAllowed(["jpg","jpeg","png","webp","heic","heif"], "Images only!")])
    submit        = SubmitField("Report issue & notify")


class IssueScheduleForm(FlaskForm):
    scheduled_for = DateField("Scheduled for", validators=[DataRequired()])
    assigned_to   = StringField("Assigned to", validators=[Optional()])
    submit        = SubmitField("Save schedule")


class IssueResolveForm(FlaskForm):
    resolution_note = TextAreaField("Resolution note", validators=[Optional()])
    notify          = BooleanField("Email vehicle subscribers that this is resolved",
                                   default=True)
    submit          = SubmitField("Mark complete")


class SettingsForm(FlaskForm):
    """Editable on /config by an admin. These override the .env seed values."""
    alert_days   = StringField("Alert days before expiry (comma-separated)",
                               validators=[DataRequired()])
    alert_hour   = IntegerField("Daily check hour (0–23)",
                                validators=[InputRequired(), NumberRange(min=0, max=23)])
    alert_minute = IntegerField("Daily check minute (0–59)",
                                validators=[InputRequired(), NumberRange(min=0, max=59)])

    smtp_server   = StringField("SMTP server", validators=[DataRequired()])
    smtp_port     = IntegerField("SMTP port",
                                 validators=[InputRequired(), NumberRange(min=1, max=65535)])
    smtp_use_tls  = BooleanField("Use TLS")
    smtp_username = StringField("SMTP username", validators=[Optional()])
    smtp_password = PasswordField("SMTP password", validators=[Optional()])

    mail_sender       = StringField("From address", validators=[DataRequired(), Email()])
    global_recipients = StringField("Global recipients (comma-separated emails)",
                                    validators=[Optional()])

    submit = SubmitField("Save settings")

class UserForm(FlaskForm):
    """Create a new user. Password is required on create."""
    email     = StringField("Email", validators=[DataRequired(), Email()])
    name      = StringField("Display name", validators=[Optional()])
    password  = PasswordField("Password",
                              validators=[DataRequired(), Length(min=8, max=128)])
    confirm   = PasswordField("Confirm password",
                              validators=[DataRequired(), EqualTo("password", message="Passwords must match")])
    is_admin  = BooleanField("Admin (can manage users and settings)")
    is_active = BooleanField("Active (can log in)", default=True)
    submit    = SubmitField("Create user")


class UserEditForm(FlaskForm):
    """Edit an existing user. Password is optional — only change if typed."""
    email     = StringField("Email", validators=[DataRequired(), Email()])
    name      = StringField("Display name", validators=[Optional()])
    new_password = PasswordField("New password (leave blank to keep current)",
                                 validators=[Optional(), Length(min=8, max=128)])
    is_admin  = BooleanField("Admin (can manage users and settings)")
    is_active = BooleanField("Active (can log in)")
    submit    = SubmitField("Save changes")