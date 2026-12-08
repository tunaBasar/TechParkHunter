#!/usr/bin/env bash
# Kullanım: TPH_SSH=ubuntu@IP TPH_SSH_KEY=~/.ssh/anahtar deploy/pull_backup.sh
# Sunucuda anlık yedek üretir, ~/TechParkHunter-yedek/sunucu/<tarih>/ altına çeker, son 14'ü tutar.
# Sırlar (setup_code, secret.key) yedeğe girmez. Çok kullanıcılı: data.tar.gz içinde
# shared.db ve users/<id>/tph.db çevrimiçi yedekleri bulunur.
set -euo pipefail

: "${TPH_SSH:?TPH_SSH gerekli (örn. ubuntu@1.2.3.4)}"
KEY="${TPH_SSH_KEY:-}"
KEY="${KEY/#\~/$HOME}"
SSH_OPTS=()
[ -n "$KEY" ] && SSH_OPTS=(-i "$KEY")
SSH=(ssh "${SSH_OPTS[@]}")

STAMP="$(date +%Y-%m-%d_%H%M%S)"
DEST="$HOME/TechParkHunter-yedek/sunucu"
mkdir -p "$DEST/$STAMP"

echo "==> Sunucuda yedek üretiliyor"
"${SSH[@]}" "$TPH_SSH" "cd ~/techparkhunter/deploy && docker compose exec -T api uv run --no-sync python -m app.platform.backup /app/data/backups/manual/$STAMP"

echo "==> Çekiliyor"
CID="$("${SSH[@]}" "$TPH_SSH" "cd ~/techparkhunter/deploy && docker compose ps -q api")"
for f in data.tar.gz; do  # shared.db ve users/*/tph.db arşivin içinde
  "${SSH[@]}" "$TPH_SSH" "docker cp $CID:/app/data/backups/manual/$STAMP/$f -" | tar -x -C "$DEST/$STAMP"
done
"${SSH[@]}" "$TPH_SSH" "cd ~/techparkhunter/deploy && docker compose exec -T api rm -rf /app/data/backups/manual/$STAMP"

# Son 14 yedek kalsın
ls -1d "$DEST"/*/ 2>/dev/null | sort | head -n -14 | xargs -r rm -rf --
echo "Tamam: $DEST/$STAMP"
