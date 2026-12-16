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

# 내일 방송 날짜 (금요일 밤이면 토요일은 방송이 없으니 주일)
if [ "$(date +%u)" = 5 ]; then ADD=2; else ADD=1; fi
TMR="$(date -v+${ADD}d +%Y). $((10#$(date -v+${ADD}d +%m))). $((10#$(date -v+${ADD}d +%d)))."

# 1-2) 밤 11시 이후에도 다음 방송 설정이 안 돼 있으면 경고 (하루 한 번. 금·토 밤은 주일 새벽이라 아래 토요일 22시 알림에서 확인)
if [ "$(date +%H)" -ge 23 ] && [ "$(date +%u)" != 5 ] && [ "$(date +%u)" != 6 ]; then
  WMARK="$DIR/warn_$(date -v+${ADD}d +%Y%m%d)"
  if [ ! -f "$WMARK" ] && ! echo "$NEXT" | head -n1 | grep -qF "$TMR"; then
    remind "⚠️ $TMR 새벽 라이브 스트리밍 설정 안 됨" "유튜브 스튜디오에서 방송 제목과 썸네일을 확인해 주세요." && touch "$WMARK" && echo "not-ready warned"
  fi
fi

# 2) 토요일 22시 이후: 주일 준비 알림 한 번 (주일 새벽기도 설정 확인 + 부산 주일이면 조찬당회 링크)
if [ "$(date +%u)" = 6 ] && [ "$(date +%H)" -ge 22 ]; then
  MARK="$DIR/sent_$(date -v+1d +%Y%m%d)"
  if [ ! -f "$MARK" ]; then
    if echo "$NEXT" | head -n1 | grep -qF "$TMR"; then SAE="✅ $(echo "$NEXT" | head -n1) 설정 완료"
    else SAE="⚠️ $TMR 주일 새벽기도 설정 안 됨 (스튜디오 확인 필요)"; fi
    TXT=$(curl -fsSL "$BASE/jochan.txt?t=$(date +%s)" 2>/dev/null)
    if echo "$TXT" | grep -q "youtube.com/live/" && echo "$TXT" | head -n1 | grep -qF "$TMR"; then
      remind "📌 조찬당회 링크 카톡 예약 (07:10)" "$TXT
$SAE" && touch "$MARK" && echo "sunday notified (jochan)"
    else
      remind "$SAE" "이번 주일은 조찬당회 예약이 없어요." && touch "$MARK" && echo "sunday notified"
    fi
  fi
fi
exit 0
