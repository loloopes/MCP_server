# Trino MCP server (SSE) for the LLM API container
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    MCP_TRANSPORT=sse \
    MCP_HOST=0.0.0.0 \
    MCP_PORT=8765

WORKDIR /app

RUN pip install --no-cache-dir \
    "mcp[cli]==1.9.2" \
    "click==8.1.7" \
    "python-dotenv==1.1.0" \
    "trino" \
    "uvicorn>=0.30.0"

COPY trino_mcp.py .

EXPOSE 8765

CMD ["python", "trino_mcp.py", "--transport", "sse", "--host", "0.0.0.0", "--port", "8765"]
