"""
config.py
=========
Central configuration for the Flask app.

Environment variables (loaded from a .env file) override the defaults here.
On first boot the app copies these SMTP values into the database as "default
settings" so a non-developer admin can edit them later from the /config page.
The database values win at runtime — this file only supplies the seed values.
"""

import os
from dotenv import load_dotenv

import base64
import hashlib
from cryptography.fernet import Fernet, InvalidToken
from flask import current_app

load_dotenv()

BASE_DIR = os.path.abspath(os.path.dirname(__file__))


class Config:
    
    # Public URL used to build "view online" links inside emails.
    PUBLIC_URL = os.getenv("PUBLIC_URL", "http://localhost:5000")

    # Flask needs a secret key to sign session cookies and CSRF tokens.
    SECRET_KEY = os.getenv("SECRET_KEY", "change-me-in-production")
    if not SECRET_KEY or SECRET_KEY == "change-me-in-production" and PUBLIC_URL.startswith("https://"):
        raise RuntimeError("SECRET_KEY must be set in the environment for production!")

    # Where the SQLite file lives. Swap for postgres:// for production.
    SQLALCHEMY_DATABASE_URI = os.getenv("DATABASE_URL",
                                        f"sqlite:///{os.path.join(BASE_DIR, 'inspections.db')}")
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    

    # ---------------------------------------------------------------
    # Email (seed values only — /config page edits these in the DB)
    # ---------------------------------------------------------------
    MAIL_SERVER         = os.getenv("MAIL_SERVER", "smtp.gmail.com")
    MAIL_PORT           = int(os.getenv("MAIL_PORT", 587))
    MAIL_USE_TLS        = True
    MAIL_USERNAME       = os.getenv("MAIL_USERNAME")
    MAIL_PASSWORD       = os.getenv("MAIL_PASSWORD")
    MAIL_DEFAULT_SENDER = os.getenv("MAIL_DEFAULT_SENDER", "no-reply@example.com")

    # ---------------------------------------------------------------
    # Image uploads
    # ---------------------------------------------------------------
    # Where processed JPEGs live. Created automatically by storage.py.
    UPLOAD_FOLDER = os.getenv("UPLOAD_FOLDER", os.path.join(BASE_DIR, "uploads"))
    # Hard ceiling per HTTP request (protects against huge uploads).
    MAX_CONTENT_LENGTH = 25 * 1024 * 1024  # 25 MB
    # File extensions we accept for issue photos.
    ALLOWED_IMAGE_EXTENSIONS = {"jpg", "jpeg", "png", "webp", "heic", "heif"}
    
    #---------------------------------------------------------------
    # Session cookie settings
    #---------------------------------------------------------------
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = os.getenv("PUBLIC_URL", "").startswith("https://")

    
def _get_fernet() -> Fernet:
    secret = current_app.config["SECRET_KEY"].encode("utf-8")
    # Derive a valid 32-byte key from SECRET_KEY and base64-encode it for Fernet
    key = base64.urlsafe_b64encode(hashlib.sha256(secret).digest())
    return Fernet(key)


def encrypt_secret(plaintext: str) -> str:
    if not plaintext:
        return ""
    return _get_fernet().encrypt(plaintext.encode("utf-8")).decode("utf-8")


def decrypt_secret(ciphertext: str) -> str:
    if not ciphertext:
        return ""
    try:
        return _get_fernet().decrypt(ciphertext.encode("utf-8")).decode("utf-8")
    except InvalidToken:
        # Fallback if an existing plaintext password is still in the DB
        return ciphertext