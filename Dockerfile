FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 RUNIN_DATA_DIR=/data
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir --disable-pip-version-check -r requirements.txt
COPY runin/ runin/
COPY tests/ tests/
USER 1000:1000
EXPOSE 8000
CMD ["python", "-m", "uvicorn", "runin.app:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
