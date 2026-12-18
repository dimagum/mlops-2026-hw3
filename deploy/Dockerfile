FROM python:3.12-slim

RUN pip install --no-cache-dir uv==0.13.10

WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-install-project
COPY nimbus ./nimbus
COPY conf ./conf
COPY prompts ./prompts
COPY data ./data
RUN uv sync --locked
ENV PATH="/app/.venv/bin:$PATH"
CMD ["uvicorn", "nimbus.api.agent:app", "--host", "0.0.0.0", "--port", "8000"]
