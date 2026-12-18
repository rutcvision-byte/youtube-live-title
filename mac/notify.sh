#!/bin/bash
# 맥 '미리 알림'으로 방송 알림 (iCloud로 아이폰·아이패드에서도 울림). launchd가 10분마다 실행.
# 1) 재생목록 지정 + 다음 방송 설정이 끝나면 완료 알림
# 2) 기준 시각 + 40분(새벽 07:30, 수요 21:40, 금요 23:10)까지 안 끝나면 경고
# 3) 토요일 22시: 주일 준비 알림 (부산 주일이면 조찬당회 링크)
DIR="$(cd "$(dirname "$0")" && pwd)"
BASE="https://rutcvision-byte.github.io/youtube-live-title"
RUNS="https://api.github.com/repos/rutcvision-byte/youtube-live-title/actions/workflows/live-automation.yml/runs?per_page=1"

remind() {  # 제목, 메모 → 1분 뒤 울리는 미리 알림 (만든 것은 기록해 두고 하루 뒤 삭제)
  local id
  id=$(osascript - "$1" "$2" <<'AS'
on run {t, b}
  set d to (current date) + 60
  tell application "Reminders"
    set r to make new reminder with properties {name:t, body:b, remind me date:d}
    return id of r
  end tell
end run
AS
) || return 1
  [ -n "$id" ] && echo "$(date +%s) $id" >> "$DIR/made"
  return 0
}
cleanup() {  # 하루(24시간) 지난 미리 알림 삭제
  [ -f "$DIR/made" ] || return 0
  local now keep="" ts id
  now=$(date +%s)
  while read -r ts id; do
    [ -z "$id" ] && continue
    if [ $((now - ts)) -ge 86400 ]; then
      osascript - "$id" <<'AS' >/dev/null 2>&1
on run {i}
  tell application "Reminders"
    try
      delete (first reminder whose id is i)
    end try
  end tell
end run
AS
    else keep="$keep$ts $id
"; fi
  done < "$DIR/made"
  printf '%s' "$keep" > "$DIR/made"
}
nodate() { echo "$1" | sed -E 's/^[0-9]{4}\. *[0-9]+\. *[0-9]+\. *//; s/^\([^)]*\) *//'; }  # 날짜·요일 빼기
tight() { echo "$1" | sed -E 's/([0-9])\. ([0-9])/\1.\2/g'; }  # 2026. 12. 18. → 2026.12.18.
dstr() { echo "$(date -v+${1}d +%Y). $((10#$(date -v+${1}d +%m))). $((10#$(date -v+${1}d +%d)))."; }

if [ -f "$DIR/.test" ]; then
  rm -f "$DIR/.test"
  remind "방송 알림 설정 완료" "재생목록 지정과 다음 방송 설정이 끝나면, 늦어지면, 그리고 토요일 밤 10시에 알려 드려요." && echo "test reminder"
fi
cleanup

NEXT=$(curl -fsSL "$BASE/next.txt?t=$(date +%s)" 2>/dev/null)
T=$(echo "$NEXT" | head -n1)

# 1) 완료 알림 (next.txt가 바뀌면)
if [ -n "$NEXT" ] && [ "$NEXT" != "$(cat "$DIR/last_next" 2>/dev/null)" ]; then
  M=$(echo "$NEXT" | sed -n 's/^moved: //p')
  [ -n "$M" ] && remind "$(nodate "$M") 재생목록 지정" ""
  TT=$(tight "$T")
  if echo "$NEXT" | grep -q "썸네일 없음"; then MSG="⚠️ $TT 라이브 스트리밍 제목 설정 완료, 썸네일 확인 필요"
  else MSG="$TT 라이브 스트리밍 제목 / 썸네일 설정 완료"; fi
  remind "$MSG" "" && printf '%s' "$NEXT" > "$DIR/last_next" && echo "done notified"
fi

# 2) 지연·실패 경고: 기준 시각이 지났는데 다음 방송 제목이 기대와 다르면 (기준 시각부터 4시간 안에 한 번)
DOW=$(date +%u); HM=$((10#$(date +%H)*60 + 10#$(date +%M))); EXP=""; KEY=""
if [ "$DOW" != 6 ] && [ $HM -ge 450 ] && [ $HM -lt 690 ]; then          # 07:30~11:30, 토요일 제외
  case $DOW in 3) EXP="$(dstr 0) 수요예배";; 5) EXP="$(dstr 0) 금요기도회";; *) EXP="$(dstr 1)";; esac
  KEY="dawn"
elif [ "$DOW" = 3 ] && [ $HM -ge 1300 ]; then EXP="$(dstr 1)"; KEY="wed"   # 수 21:40~
elif [ "$DOW" = 5 ] && [ $HM -ge 1390 ]; then EXP="$(dstr 2)"; KEY="fri"   # 금 23:10~
fi
if [ -n "$EXP" ]; then
  WMARK="$DIR/warn_$(date +%Y%m%d)_$KEY"
  if [ ! -f "$WMARK" ] && ! echo "$T" | grep -qF "$EXP"; then
    ST=$(curl -fsSL "$BASE/state.txt?t=$(date +%s)" 2>/dev/null)
    WHY=$(echo "$ST" | sed -n 2p)
    LAST=$(curl -fsSL "$RUNS" 2>/dev/null | grep -m1 '"created_at"' | sed 's/.*"\([0-9T:-]*\)Z".*/\1/')
    if [ -n "$LAST" ]; then
      AGE=$(( ( $(date -u +%s) - $(date -j -u -f "%Y-%m-%dT%H:%M:%S" "$LAST" +%s) ) / 60 ))
      [ $AGE -gt 40 ] && WHY="자동화가 ${AGE}분째 실행되지 않음"
    fi
    [ -z "$WHY" ] && WHY="원인 확인 필요"
    remind "⚠️ $(tight "$EXP") 라이브 스트리밍 아직 설정 안 됨" "이유: $WHY
지금 다음 방송 제목: $T" && touch "$WMARK" && echo "late warned"
  fi
fi

# 3) 토요일 22시 이후: 주일 준비 알림 한 번
if [ "$DOW" = 6 ] && [ "$(date +%H)" -ge 22 ]; then
  SUN="$(dstr 1)"
  MARK="$DIR/sent_$(date -v+1d +%Y%m%d)"
  if [ ! -f "$MARK" ]; then
    if echo "$T" | grep -qF "$SUN"; then SAE="$(tight "$T") 설정 완료"
    else SAE="⚠️ $(tight "$SUN") 주일 새벽기도 설정 안 됨 (스튜디오 확인 필요)"; fi
    TXT=$(curl -fsSL "$BASE/jochan.txt?t=$(date +%s)" 2>/dev/null)
    if echo "$TXT" | grep -q "youtube.com/live/" && echo "$TXT" | head -n1 | grep -qF "$SUN"; then
      remind "📌 조찬당회 링크 카톡 예약 (07:10)" "$TXT
$SAE" && touch "$MARK" && echo "sunday notified (jochan)"
    else
      remind "$SAE" "이번 주일은 조찬당회 예약이 없어요." && touch "$MARK" && echo "sunday notified"
    fi
  fi
fi
exit 0
