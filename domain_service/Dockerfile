FROM python:3.11-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1

COPY domain_service/requirements.txt ./domain_service/requirements.txt
RUN pip install -r domain_service/requirements.txt

COPY domain_service/ ./domain_service/

EXPOSE 8001
CMD ["uvicorn", "domain_service.main:app", "--host", "0.0.0.0", "--port", "8001"]