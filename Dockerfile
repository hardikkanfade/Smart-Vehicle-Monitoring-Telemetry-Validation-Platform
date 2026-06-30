FROM python:3.11-slim

# Install system dependencies needed for MySQL client compiling (like gcc) and network tools
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    pkg-config \
    default-libmysqlclient-dev \
    netcat-openbsd \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Copy and install Python requirements
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy the entire project code
COPY . .

# Set the PYTHONPATH to the app directory so python -m imports work seamlessly
ENV PYTHONPATH=/app
ENV PYTHONUNBUFFERED=1

# FastAPI default port
EXPOSE 8000
