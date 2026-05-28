FROM python:3.11-slim

WORKDIR /app

# Install system dependencies for whisper (ffmpeg is REQUIRED)
RUN apt-get update && apt-get install -y \
    ffmpeg \
    && rm -rf /var/lib/apt/lists/*

# Install uv
RUN pip install uv

# Copy pyproject.toml first (better caching)
COPY pyproject.toml .

# Install dependencies (this will install torch, whisper, etc.)
RUN uv pip install --system .

# Copy the rest of the application
COPY . .

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--reload"]