#!/bin/bash
# 토요일 밤 조찬당회 링크를 맥 '메시지' 앱으로 나에게 iMessage 보내기 (launchd가 실행)
# 받는 주소는 같은 폴더의 .notify_to 파일에만 있음 (레포에 올리지 않음)
DIR="$(cd "$(dirname "$0")" && pwd)"
URL="https://rutcvision-byte.github.io/youtube-live-title/jochan.txt"
TO=$(head -n1 "$DIR/.notify_to" 2>/dev/null)
[ -n "$TO" ] || { echo "no .notify_to"; exit 0; }

send() {
  osascript - "$TO" "$1" <<'AS'
on run {who, msg}
  tell application "Messages"
    set s to 1st account whose service type = iMessage
    send msg to participant who of s
  end tell
end run
AS
}

# 설치 때 한 번: 메시지 제어 허용 창을 띄우기 위한 시험 메시지
if [ -f "$DIR/.test" ]; then
  rm -f "$DIR/.test"
  send "✅ 조찬당회 링크 알림이 설정됐어요. 토요일 밤 10시에 부산 주일이면 링크를 보내 드려요." && echo "test sent"
  exit 0
fi

# 내일(주일) 날짜: "2026. 12. 20."
SUN="$(date -v+1d +%Y). $((10#$(date -v+1d +%m))). $((10#$(date -v+1d +%d)))."
MARK="$DIR/sent_$(date -v+1d +%Y%m%d)"
[ -f "$MARK" ] && { echo "already sent"; exit 0; }

TXT=$(curl -fsSL "$URL?t=$(date +%s)") || { echo "download failed"; exit 1; }
# 부산 주일이 아니거나, 이번 주 예약이 아니면 보내지 않음
echo "$TXT" | grep -q "youtube.com/live/" || { echo "no reservation"; exit 0; }
echo "$TXT" | head -n1 | grep -qF "$SUN" || { echo "link is not for $SUN"; exit 0; }

send "$TXT" && touch "$MARK" && echo "sent"
