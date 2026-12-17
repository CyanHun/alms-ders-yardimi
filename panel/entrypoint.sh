#!/bin/bash
set -e

rm -f /tmp/.X99-lock /tmp/.X11-unix/X99

# Sanal ses karti (Perculus HTML5 AudioContext saatinin takilmamasi icin)
pulseaudio -D --exit-idle-time=-1 2>/dev/null || true
pactl load-module module-null-sink sink_name=DummyOutput sink_properties=device.description="Dummy_Output" 2>/dev/null || true
pactl set-default-sink DummyOutput 2>/dev/null || true

# 1920x1080 sanal ekran (2x2 bolunmus 960x540 ders penceresi icin)
Xvfb :99 -screen 0 1920x1080x24 -ac +extension GLX +render -noreset &
sleep 1

export DISPLAY=:99
openbox &
sleep 1

# VNC ve noVNC WebSocket yayini
x11vnc -display :99 -forever -shared -nopw -listen 127.0.0.1 -rfbport 5900 -xkb -noxdamage &
sleep 1

websockify --web=/usr/share/novnc 0.0.0.0:6080 127.0.0.1:5900 &

exec python3 /app/server.py
