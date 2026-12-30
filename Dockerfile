FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py main.py storage.py mailing.py salon.py catalog.json max-root.pem ./
COPY public/ public/
RUN chmod 755 /app /app/public && chmod 644 /app/*.py /app/catalog.json /app/max-root.pem /app/public/*
ENV REQUIRE_POSTGRES=1 ADMIN_MODE=owners PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
USER 10001
CMD ["python", "main.py"]
