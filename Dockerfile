FROM python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 MALLOC_ARENA_MAX=2 \
    PRIME_LOW_MEMORY=1 PRIME_RENDER=1 P1_NEURAL_ENABLE=0
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates ffmpeg libcairo2 libharfbuzz0b libfribidi0 fontconfig \
    fonts-noto-core fonts-noto-extra fonts-noto-cjk fonts-noto-color-emoji \
    libopus0 tzdata && rm -rf /var/lib/apt/lists/* \
    && useradd -m prime
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && pip check \
    && python -c "import discord, davey, cairosvg, PIL, asyncpg, aiosqlite, fontstack" \
    && ffmpeg -version && fc-match :lang=ar
COPY --chown=prime:prime . .
RUN chown prime:prime /app
USER prime
RUN DB_PATH=/tmp/build-check.db DISCORD_TOKEN=build-check python -c "import main"
CMD ["python", "main.py"]
