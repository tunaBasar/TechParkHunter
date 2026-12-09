#!/usr/bin/env bash
# Kullanım: TPH_SSH=ubuntu@IP TPH_SSH_KEY=~/.ssh/anahtar deploy/publish_apk.sh <apk_yolu> <sürüm> "<notlar>" [bildirimli_apk_yolu]
#        TPH_SSH=... deploy/publish_apk.sh --notify-only <bildirimli_apk> <sürüm> "<notlar>"
# APK'yı sunucuda deploy/apk/ altına koyar, latest.json yazar, en fazla 3 eski sürüm tutar.
set -euo pipefail

: "${TPH_SSH:?TPH_SSH gerekli (örn. ubuntu@1.2.3.4)}"
NOTIFY_ONLY=""
if [ "${1:-}" = "--notify-only" ]; then NOTIFY_ONLY=1; shift; fi
[ $# -ge 2 ] || { echo "Kullanım: $0 <apk_yolu> <sürüm> \"<notlar>\"" >&2; exit 2; }
APK="$1"; VERSION="$2"; NOTES="${3:-}"; NAPK="${4:-}"
if [ -n "$NOTIFY_ONLY" ]; then NAPK="$APK"; APK=""; fi
[ -z "$APK" ] || [ -f "$APK" ] || { echo "APK bulunamadı: $APK" >&2; exit 1; }
[ -z "$NAPK" ] || [ -f "$NAPK" ] || { echo "Bildirimli APK bulunamadı: $NAPK" >&2; exit 1; }
[[ "$VERSION" =~ ^[0-9A-Za-z._-]+$ ]] || { echo "Geçersiz sürüm: $VERSION" >&2; exit 1; }

KEY="${TPH_SSH_KEY:-}"
KEY="${KEY/#\~/$HOME}"
SSH_OPTS=()
[ -n "$KEY" ] && SSH_OPTS=(-i "$KEY")
SSH=(ssh "${SSH_OPTS[@]}")
NAME="techparkhunter-$VERSION.apk"
NNAME="bildirimli-$VERSION.apk"

"${SSH[@]}" "$TPH_SSH" 'mkdir -p ~/techparkhunter/deploy/apk'

if [ -n "$NOTIFY_ONLY" ]; then
  [ -n "$NAPK" ] || { echo "Bildirimli APK gerekli" >&2; exit 1; }
  rsync -az -e "${SSH[*]}" "$NAPK" "$TPH_SSH:techparkhunter/deploy/apk/$NNAME"
  # yalnız notify bloğu ve apk_url_notify güncellenir, standart alanlara dokunulmaz
  printf '%s' "$NOTES" | "${SSH[@]}" "$TPH_SSH" "cd ~/techparkhunter/deploy/apk && python3 -c '
import json, sys, datetime, os
v = sys.argv[1]
if not os.path.exists(\"latest.json\"):
    sys.exit(\"latest.json yok, önce standart sürümü yayınla\")
d = json.load(open(\"latest.json\", encoding=\"utf-8\"))
if not isinstance(d, dict) or not d.get(\"version\"):
    sys.exit(\"latest.json geçersiz\")
url = \"/indir/bildirimli-\" + v + \".apk\"
d[\"notify\"] = {\"version\": v, \"apk_url\": url, \"notes\": sys.stdin.read()}
d[\"apk_url_notify\"] = url
json.dump(d, open(\"latest.json.tmp\", \"w\", encoding=\"utf-8\"), ensure_ascii=False)
os.replace(\"latest.json.tmp\", \"latest.json\")
' '$VERSION' && ln -sfn '$NNAME' bildirimli.apk && ls -1t bildirimli-*.apk | tail -n +4 | xargs -r rm -f --"
  echo "Bildirimli yayınlandı: /indir/$NNAME (sürüm $VERSION), sabit adres: /indir/bildirimli.apk"
  exit 0
fi

rsync -az -e "${SSH[*]}" "$APK" "$TPH_SSH:techparkhunter/deploy/apk/$NAME"
[ -z "$NAPK" ] || rsync -az -e "${SSH[*]}" "$NAPK" "$TPH_SSH:techparkhunter/deploy/apk/$NNAME"

NAPK_FLAG=""; [ -z "$NAPK" ] || NAPK_FLAG=1
printf '%s' "$NOTES" | "${SSH[@]}" "$TPH_SSH" "cd ~/techparkhunter/deploy/apk && python3 -c '
import json, sys, datetime
v = sys.argv[1]
notes = sys.stdin.read()
d = {\"version\": v, \"apk_url\": \"/indir/techparkhunter-\" + v + \".apk\", \"notes\": notes,
     \"published_at\": datetime.datetime.now(datetime.timezone.utc).isoformat()}
if sys.argv[2]:
    u = \"/indir/bildirimli-\" + v + \".apk\"
    d[\"apk_url_notify\"] = u
    d[\"notify\"] = {\"version\": v, \"apk_url\": u, \"notes\": notes}
json.dump(d, open(\"latest.json\", \"w\"), ensure_ascii=False)
' '$VERSION' '$NAPK_FLAG' && ln -sfn '$NAME' techparkhunter.apk && ls -1t techparkhunter-*.apk | tail -n +5 | xargs -r rm -f -- && if [ -n '$NAPK_FLAG' ]; then ln -sfn '$NNAME' bildirimli.apk && ls -1t bildirimli-*.apk | tail -n +4 | xargs -r rm -f --; fi"

echo "Yayınlandı: /indir/$NAME (sürüm $VERSION), sabit adres: /indir/techparkhunter.apk"
