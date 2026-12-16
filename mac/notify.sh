#!/bin/bash
# 맥 '미리 알림'으로 알림 만들기 (iCloud로 아이폰에서도 울림). launchd가 매시 정각에 실행.
# 1) 다음 방송 제목/썸네일 설정이 끝나면 "설정 완료" 알림
# 2) 토요일 22시 이후, 내일이 부산 주일이고 조찬당회 예약이 있으면 링크 알림 (주마다 한 번)
DIR="$(cd "$(dirname "$0")" && pwd)"
BASE="https://rutcvision-byte.github.io/youtube-live-title"

remind() {  # 제목, 메모 → 1분 뒤 울리는 미리 알림
  osascript - "$1" "$2" <<'AS'
on run {t, b}
  set d to (current date) + 60
  tell application "Reminders"
    make new reminder with properties {name:t, body:b, remind me date:d}
  end tell
end run
AS
}

if [ -f "$DIR/.test" ]; then
  rm -f "$DIR/.test"
  remind "✅ 방송 알림 설정 완료" "다음 방송 설정이 끝나면, 그리고 부산 주일 전날 밤 10시에 조찬당회 링크를 알려 드려요." && echo "test reminder"
fi

# 1) 다음 방송 설정 완료
NEXT=$(curl -fsSL "$BASE/next.txt?t=$(date +%s)" 2>/dev/null)
if [ -n "$NEXT" ] && [ "$NEXT" != "$(cat "$DIR/last_next" 2>/dev/null)" ]; then
  T=$(echo "$NEXT" | head -n1)
  if echo "$NEXT" | grep -q "썸네일 없음"; then MSG="⚠️ $T 라이브 스트리밍 제목 설정 완료, 썸네일 확인 필요"
  else MSG="✅ $T 라이브 스트리밍 제목과 썸네일 설정 완료"; fi
  remind "$MSG" "" && printf '%s' "$NEXT" > "$DIR/last_next" && echo "next notified"
fi

# 1-2) 밤 11시 이후에도 내일 방송 설정이 안 돼 있으면 경고 (하루 한 번)
if [ "$(date +%H)" -ge 23 ]; then
  TMR="$(date -v+1d +%Y). $((10#$(date -v+1d +%m))). $((10#$(date -v+1d +%d)))."
  WMARK="$DIR/warn_$(date -v+1d +%Y%m%d)"
  if [ ! -f "$WMARK" ] && ! echo "$NEXT" | head -n1 | grep -qF "$TMR"; then
    remind "⚠️ $TMR 새벽 라이브 스트리밍 설정 안 됨" "유튜브 스튜디오에서 내일 방송 제목과 썸네일을 확인해 주세요." && touch "$WMARK" && echo "not-ready warned"
  fi
fi

# 2) 토요일 22시 이후 조찬당회 링크
if [ "$(date +%u)" = 6 ] && [ "$(date +%H)" -ge 22 ]; then
  SUN="$(date -v+1d +%Y). $((10#$(date -v+1d +%m))). $((10#$(date -v+1d +%d)))."
  MARK="$DIR/sent_$(date -v+1d +%Y%m%d)"
  if [ ! -f "$MARK" ]; then
    TXT=$(curl -fsSL "$BASE/jochan.txt?t=$(date +%s)" 2>/dev/null)
    if echo "$TXT" | grep -q "youtube.com/live/" && echo "$TXT" | head -n1 | grep -qF "$SUN"; then
      remind "📌 조찬당회 링크 카톡 예약 (07:10)" "$TXT" && touch "$MARK" && echo "jochan notified"
    else
      echo "no jochan for $SUN"
    fi
  fi
fi
exit 0
