#!/bin/sh
# Sanal ekranı başlat (görünür Chromium için), sonra komutu çalıştır.
set -e
rm -f /tmp/.X99-lock
rm -f "${DATA_DIR:-/app/data}"/browser_profile/SingletonLock \
      "${DATA_DIR:-/app/data}"/browser_profile/SingletonCookie \
      "${DATA_DIR:-/app/data}"/browser_profile/SingletonSocket \
      "${DATA_DIR:-/app/data}"/users/*/browser_profile/SingletonLock \
      "${DATA_DIR:-/app/data}"/users/*/browser_profile/SingletonCookie \
      "${DATA_DIR:-/app/data}"/users/*/browser_profile/SingletonSocket
Xvfb :99 -screen 0 1280x900x24 -nolisten tcp &
exec "$@"
