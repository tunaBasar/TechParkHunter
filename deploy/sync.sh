#!/usr/bin/env bash
# Kullanım: TPH_SSH=ubuntu@IP TPH_SSH_KEY=~/.ssh/anahtar deploy/sync.sh
# Commit'lenmiş HEAD'i + derlenmiş arayüzü sunucuya gönderir ve compose'u günceller.
set -euo pipefail

: "${TPH_SSH:?TPH_SSH gerekli (örn. ubuntu@1.2.3.4)}"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
KEY="${TPH_SSH_KEY:-}"
KEY="${KEY/#\~/$HOME}"
SSH_OPTS=()
[ -n "$KEY" ] && SSH_OPTS=(-i "$KEY")
SSH=(ssh "${SSH_OPTS[@]}")

if [ -n "$(git status --porcelain)" ]; then
  echo "UYARI: çalışma ağacı kirli. Yalnızca commit'lenmiş HEAD gönderilir; commit edilmemiş değişiklikler gitmez." >&2
fi

echo "==> Arayüz derleniyor (VITE_API_BASE ve VITE_USE_MOCKS boş)"
# Çalışma ağacından değil HEAD'den derlenir (commit'siz değişiklikler yayına girmez).
[ -d frontend/node_modules ] || (cd frontend && npm ci)
BUILD_TMP="$(mktemp -d)"
trap 'rm -rf "$BUILD_TMP"' EXIT
git archive --format=tar HEAD frontend | tar -x -C "$BUILD_TMP"
ln -s "$ROOT/frontend/node_modules" "$BUILD_TMP/frontend/node_modules"
(
  cd "$BUILD_TMP/frontend"
  VITE_API_BASE= VITE_USE_MOCKS= npm run build
)
DIST="$BUILD_TMP/frontend/dist"

echo "==> Kaynak gönderiliyor (git archive HEAD)"
git archive --format=tar HEAD | "${SSH[@]}" "$TPH_SSH" 'mkdir -p ~/techparkhunter && tar -x -C ~/techparkhunter'

echo "==> PWA gönderiliyor (rsync)"
"${SSH[@]}" "$TPH_SSH" 'mkdir -p ~/techparkhunter/deploy/pwa'
rsync -az --delete -e "${SSH[*]}" "$DIST/" "$TPH_SSH:techparkhunter/deploy/pwa/"

echo "==> docker compose up -d --build"
"${SSH[@]}" "$TPH_SSH" 'cd ~/techparkhunter/deploy && docker compose up -d --build && docker compose ps'

echo "==> Sağlık kontrolü"
DOMAIN="$("${SSH[@]}" "$TPH_SSH" "grep -E '^DOMAIN=' ~/techparkhunter/deploy/.env | head -1 | cut -d= -f2-" | tr -d '\r"' || true)"
if [ -n "$DOMAIN" ]; then
  for i in 1 2 3 4 5 6; do
    if curl -fsS "https://$DOMAIN/health"; then echo; echo "Tamam: https://$DOMAIN"; exit 0; fi
    sleep 10
  done
  echo "Sağlık kontrolü başarısız: sunucuda 'docker compose logs caddy api' bak." >&2
  exit 1
else
  echo "deploy/.env içinde DOMAIN bulunamadı; docker compose ps çıktısına bak." >&2
fi
