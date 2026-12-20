FROM python:3.13-slim

WORKDIR /app

COPY backend/requirements.txt ./backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt aiohttp

COPY backend/ ./backend/
COPY sovereign_core/ ./sovereign_core/
COPY sovereign/ ./sovereign/
COPY agents/ ./agents/
COPY event_bus/ ./event_bus/
COPY platform_connectors/ ./platform_connectors/
COPY plugin_sdk/ ./plugin_sdk/
COPY gateway/ ./gateway/

ENV PYTHONPATH=/app/backend:/app
ENV PLUGIN_SDK_DIR=/app/plugin_sdk
ENV GATEWAY_PORT=9001

EXPOSE 9001

CMD ["python", "-m", "gateway.main"]
