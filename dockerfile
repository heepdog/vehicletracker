FROM python:3.14-slim

# Install system dependencies for Pillow (image processing) and libheif (iPhone HEIC)
RUN apt-get update && apt-get install -y \
    libheif-dev \
    gcc \
    python3-dev \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Expose the port Gunicorn will run on
EXPOSE 5000

# Start Gunicorn with 1 worker (for APScheduler) and 4 threads (for speed)
CMD ["gunicorn", "-w", "1", "--threads", "4", "-b", "0.0.0.0:5000", "app:app"]
