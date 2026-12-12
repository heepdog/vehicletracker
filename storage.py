"""
storage.py
==========
Image handling for issue attachments and vehicle photos.

Why this exists
---------------
Phone cameras produce 3–12 MB photos with orientation metadata (EXIF).
We:
  1. Open with Pillow (HEIC supported via pillow-heif when installed).
  2. Rotate according to EXIF so the photo isn't sideways.
  3. Downscale so the longest edge is <= 1600 px (email-friendly).
  4. Re-encode as JPEG at quality 82 — drops the GPS EXIF as a side effect.
  5. Also produce a 400 px thumbnail for list views and inline emails.

File layout on disk:
    uploads/<uuid>.jpg
    uploads/<uuid>_thumb.jpg

The DB stores only the relative path to the full-size image.
"""

import os
import uuid
from io import BytesIO
from PIL import Image, ImageOps, UnidentifiedImageError
from flask import current_app
from werkzeug.utils import secure_filename

# Optional HEIC/HEIF support. If pillow-heif isn't installed, .heic uploads
# will fail to open — everything else still works.
try:
    import pillow_heif
    pillow_heif.register_heif_opener()
except ImportError:
    pass

MAX_DIM       = 1600       # longest edge of the stored image
THUMB_DIM     = 400        # longest edge of the thumbnail
JPEG_QUALITY  = 82
Image.MAX_IMAGE_PIXELS = 60_000_000  # ~10k x 10k, prevents DoS via huge uploads

def _ext_allowed(filename):
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    return ext in current_app.config["ALLOWED_IMAGE_EXTENSIONS"]


def save_image(file_storage):
    """
    Validate, resize and persist one image for an issue or vehicle.

    Returns metadata suitable for ImageAttachment(**meta), or None if nothing
    was uploaded.
    Raises ValueError if the file type isn't in the allow-list.
    """
    if not file_storage or not file_storage.filename:
        return None
    if not _ext_allowed(file_storage.filename):
        raise ValueError("Unsupported image type")

    # 1) Load into Pillow, honor orientation, normalize to RGB.
    try:
        img = Image.open(file_storage.stream)
        img.verify()  # catch truncated or corrupt files
        file_storage.stream.seek(0)  # reset for re-opening
        img = Image.open(file_storage.stream)
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError):
        raise ValueError("Invalid image file")
    img = ImageOps.exif_transpose(img)
    if img.mode not in ("RGB", "L"):
        img = img.convert("RGB")

    # 2) Resize the main image in place.
    img.thumbnail((MAX_DIM, MAX_DIM), Image.LANCZOS)
    full_buf = BytesIO()
    img.save(full_buf, "JPEG", quality=JPEG_QUALITY, optimize=True)

    # 3) Make a thumbnail copy.
    thumb = img.copy()
    thumb.thumbnail((THUMB_DIM, THUMB_DIM), Image.LANCZOS)
    thumb_buf = BytesIO()
    thumb.save(thumb_buf, "JPEG", quality=JPEG_QUALITY, optimize=True)

    # 4) Write both files to disk.
    base      = current_app.config["UPLOAD_FOLDER"]
    os.makedirs(base, exist_ok=True)

    uid         = uuid.uuid4().hex
    full_name   = f"{uid}.jpg"
    thumb_name  = f"{uid}_thumb.jpg"
    with open(os.path.join(base, full_name),  "wb") as f:
        f.write(full_buf.getvalue())
    with open(os.path.join(base, thumb_name), "wb") as f:
        f.write(thumb_buf.getvalue())

    return {
        "filename":      full_name,
        "original_name": secure_filename(file_storage.filename),
        "content_type":  "image/jpeg",
        "size_bytes":    full_buf.tell(),
        "width":         img.width,
        "height":        img.height,
    }


def full_path(attachment):
    """Absolute filesystem path to the full-size image."""
    return os.path.join(current_app.config["UPLOAD_FOLDER"], attachment.filename)


def thumb_path(attachment):
    """Absolute filesystem path to the thumbnail (may not exist for legacy rows)."""
    root, name = os.path.split(attachment.filename)
    return os.path.join(current_app.config["UPLOAD_FOLDER"], root,
                        name.replace(".jpg", "_thumb.jpg"))


def delete_image(filename):
    """Remove an image file and its thumbnail."""
    root = current_app.config["UPLOAD_FOLDER"]
    name = os.path.basename(filename)
    paths = (
        os.path.join(root, name),
        os.path.join(root, f"{os.path.splitext(name)[0]}_thumb.jpg"),
    )
    for path in paths:
        try:
            os.remove(path)
        except FileNotFoundError:
            continue
        except OSError as exc:
            current_app.logger.warning("Could not remove image %s: %s", path, exc)