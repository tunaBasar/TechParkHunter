#!/usr/bin/env bash
# TechParkHunter yerel kurulum (Linux). Kullanım: scripts/local/install.sh [--dry-run]
# --dry-run: hiçbir şey değiştirmez, yapılacak komutları yazar.
set -euo pipefail
umask 077

DRY=0
for a in "$@"; do
  case "$a" in
    --dry-run|-n) DRY=1 ;;
    -h|--help) sed -n '2,3p' "$0"; exit 0 ;;
    *) echo "Bilinmeyen seçenek: $a" >&2; exit 2 ;;
  esac
done

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
LAUNCHER="$ROOT/scripts/local/techparkhunter"
ICON="$ROOT/web/assets/icon.png"
APPS_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
DESKTOP_DIR="$(command -v xdg-user-dir >/dev/null 2>&1 && xdg-user-dir DESKTOP 2>/dev/null || echo "$HOME/Desktop")"

run() {
  echo "+ $*"
  if [ "$DRY" -eq 0 ]; then "$@"; fi
}

need() {
  if ! command -v "$1" >/dev/null 2>&1; then
    if [ "$DRY" -eq 1 ]; then echo "UYARI: '$1' bulunamadı. $2"; else echo "HATA: '$1' bulunamadı. $2" >&2; exit 1; fi
  fi
}

echo "TechParkHunter kurulumu: $ROOT"
[ "$DRY" -eq 1 ] && echo "(kuru çalıştırma: hiçbir şey değişmeyecek)"

need uv "Kur: curl -LsSf https://astral.sh/uv/install.sh | sh  (sonra terminali yeniden aç)"
need npm "Node.js 20+ kur (https://nodejs.org ya da paket yöneticin)."

echo "== 1/4 Arka uç bağımlılıkları"
run bash -c "cd '$ROOT/backend' && uv sync"
run bash -c "cd '$ROOT/backend' && uv run playwright install chromium"

echo "== 2/4 Web arayüzü derlemesi (web/dist)"
run bash -c "cd '$ROOT/web' && npm ci && npx expo export -p web"

echo "== 3/4 Motor bağımlılıkları ve eklenti (extension/.output/*-chrome.zip)"
run bash -c "cd '$ROOT/engine' && npm ci"
run bash -c "cd '$ROOT/extension' && npm ci && npm run zip"

echo "== 4/4 Kısayol"
run chmod +x "$LAUNCHER"
ENTRY="[Desktop Entry]
Type=Application
Name=TechParkHunter
Comment=İş arama ve başvuru asistanı
Exec=\"$LAUNCHER\"
Icon=$ICON
Terminal=false
Categories=Office;Utility;
StartupWMClass=techparkhunter"
write_entry() {
  echo "+ yaz $1"
  if [ "$DRY" -eq 0 ]; then
    mkdir -p "$(dirname "$1")"
    printf '%s\n' "$ENTRY" > "$1"
    chmod +x "$1"
  fi
}
write_entry "$APPS_DIR/techparkhunter.desktop"
if [ -d "$DESKTOP_DIR" ]; then
  write_entry "$DESKTOP_DIR/techparkhunter.desktop"
  if [ "$DRY" -eq 0 ] && command -v gio >/dev/null 2>&1; then
    gio set "$DESKTOP_DIR/techparkhunter.desktop" metadata::trusted true 2>/dev/null || true
  fi
fi
command -v update-desktop-database >/dev/null 2>&1 && run update-desktop-database "$APPS_DIR" || true

echo "Tamam. Uygulama menüsünden ya da masaüstünden TechParkHunter'ı aç (ya da: make run-local)."
