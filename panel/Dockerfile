# Deponun kokunden derlenir (cekirdek almscore/ panel klasorunun disinda):
#   docker build -f panel/Dockerfile -t almsp-panel:latest .
FROM debian:bookworm-slim

ENV DEBIAN_FRONTEND=noninteractive \
    DISPLAY=:99 \
    LANG=C.UTF-8 \
    LC_ALL=C.UTF-8

RUN apt-get update && apt-get install -y --no-install-recommends \
    chromium \
    xvfb \
    x11vnc \
    novnc \
    websockify \
    openbox \
    pulseaudio \
    python3 \
    python3-aiohttp \
    ca-certificates \
    fonts-liberation \
    fonts-noto-core \
    procps \
    xdotool \
    wmctrl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
RUN mkdir -p /root/.config/openbox /app/static /data/profiles

COPY panel/openbox-rc.xml /root/.config/openbox/rc.xml
COPY panel/entrypoint.sh /app/entrypoint.sh
COPY almscore/ /app/almscore/
COPY panel/server.py panel/vds_player.py /app/
COPY panel/static/ /app/static/
COPY panel/ext/ /app/ext/
RUN sed -i 's/\r$//' /app/entrypoint.sh && chmod +x /app/entrypoint.sh

EXPOSE 6080 8090
CMD ["/app/entrypoint.sh"]
