FROM python:3.13-slim
COPY --from=ghcr.io/astral-sh/uv:0.11 /uv /bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev
ENV PATH="/app/.venv/bin:$PATH"
COPY recall_tracker recall_tracker
COPY data data
RUN useradd --create-home app && mkdir outbox && chown app outbox
USER app
EXPOSE 8000
CMD ["uvicorn", "recall_tracker.app:app", "--host", "0.0.0.0", "--port", "8000"]
