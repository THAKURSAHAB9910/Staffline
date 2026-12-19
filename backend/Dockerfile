FROM python:3.12-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

RUN groupadd --system staffline && useradd --system --gid staffline --create-home staffline

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY --chown=staffline:staffline . .

RUN mkdir -p /var/lib/staffline/uploads && chown -R staffline:staffline /var/lib/staffline/uploads && chmod 700 /var/lib/staffline/uploads

USER staffline

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
