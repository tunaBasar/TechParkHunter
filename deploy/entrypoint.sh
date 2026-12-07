#!/bin/sh
# Sanal ekranı başlat (görünür Chromium için), sonra komutu çalıştır.
set -e
rm -f /tmp/.X99-lock
Xvfb :99 -screen 0 1280x900x24 -nolisten tcp &
exec "$@"
