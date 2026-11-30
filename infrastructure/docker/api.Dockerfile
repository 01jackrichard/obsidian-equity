FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY services/api/requirements.txt services/api/requirements.lock ./
RUN pip install --no-cache-dir -r requirements.txt -c requirements.lock && useradd --uid 10001 --create-home hermes
COPY services/api/ .
COPY services/local-execution-agent/ ./local-execution-agent/
USER hermes
EXPOSE 8000
CMD ["sh", "-c", "exec python -m uvicorn app.main:app --host 0.0.0.0 --port \"${PORT:-8000}\" --proxy-headers --forwarded-allow-ips=\"${FORWARDED_ALLOW_IPS:-127.0.0.1}\" --no-access-log --no-server-header"]
