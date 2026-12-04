FROM python:3.15.2-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    # Port the server listens on inside the container
    PORT=8002 \
    # Address advertised in the agent card (where clients reach this agent).
    # Override when the container is reachable under another host/port.
    A2A_PUBLIC_HOST=localhost \
    A2A_PUBLIC_PORT=8002 \
    A2A_PUBLIC_PROTOCOL=http \
    # Use Gemini via Vertex AI. GOOGLE_CLOUD_PROJECT and credentials must be
    # passed at runtime; the location defaults to the same region as the main app.
    GOOGLE_GENAI_USE_ENTERPRISE=TRUE \
    GOOGLE_CLOUD_LOCATION=europe-west3

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY server.py ./

EXPOSE 8002

# Shell form so ${PORT} is expanded (Cloud Run / other hosts set PORT)
CMD uvicorn server:app --host 0.0.0.0 --port ${PORT}
