FROM python:3.11-slim

WORKDIR /app

# Install dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application code
COPY execution/ /app/execution/
COPY directives/ /app/directives/

WORKDIR /app/execution

EXPOSE 8000

CMD ["python", "chat_webhook.py"]
