FROM python:3.12-slim

RUN useradd --create-home --uid 1000 appuser

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY jobs ./jobs
COPY db ./db
COPY templates ./templates
COPY prompts ./prompts
COPY seeds.yaml .

RUN mkdir -p /data && chown -R appuser:appuser /data /app
USER appuser

EXPOSE 8080

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080"]
