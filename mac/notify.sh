#!/bin/bash
# 맥 '미리 알림'으로 방송 알림 (iCloud로 아이폰·아이패드에서도 울림). launchd가 10분마다 실행.
# 1) 재생목록 지정 + 다음 방송 설정이 끝나면 완료 알림
# 2) 기준 시각 + 40분(새벽 07:30, 수요 21:40)까지 안 끝나면 경고 (금요 뒤 주일 새벽은 토요일 21시에 설정)
# 3) 토요일 22시: 주일 새벽기도 설정 여부 알림 (부산 주일이면 조찬당회 링크)
# 4) 조찬당회 전날(또는 당일)에 링크를 '메모' 앱에 한 번 저장
DIR="$(cd "$(dirname "$0")" && pwd)"
BASE="https://rutcvision-byte.github.io/youtube-live-title"
RUNS="https://api.github.com/repos/rutcvision-byte/youtube-live-title/actions/workflows/live-automation.yml/runs?per_page=1"

LIST="방송 미리 알림"   # 이 목록에만 넣고, 이 목록 안에서만 지움
remind() {  # 제목, 메모 → 1분 뒤 울리는 미리 알림 ('방송 미리 알림' 목록, 없으면 만듦)
  osascript - "$1" "$2" "$LIST" <<'AS'
on run {t, b, n}
  set d to (current date) + 60
  tell application "Reminders"
    if not (exists list n) then make new list with properties {name:n}
    make new reminder at end of list n with properties {name:t, body:b, remind me date:d}
  end tell
end run
AS
}
cleanup() {  # '방송 미리 알림' 목록에서 만든 지 하루(24시간) 지난 것만 삭제
  osascript - "$LIST" <<'AS' >/dev/null 2>&1
on run {n}
  tell application "Reminders"
    if not (exists list n) then return
    set cut to (current date) - 86400
    delete (every reminder of list n whose creation date < cut)
  end tell
end run
AS
  rm -f "$DIR/made"   # 이전 방식 기록 파일 정리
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

# 1-1) 자동화 알림: 예정 방송 문제·방송 중 지연 등 (notice.txt가 바뀌면 한 번)
NOTE=$(curl -fsSL "$BASE/notice.txt?t=$(date +%s)" 2>/dev/null)
if [ -n "$NOTE" ] && [ "$NOTE" != "$(cat "$DIR/last_notice" 2>/dev/null)" ]; then
  remind "⚠️ $(echo "$NOTE" | head -n1)" "" && printf '%s' "$NOTE" > "$DIR/last_notice" && echo "notice notified"
fi

# 1-2) 조찬당회 링크를 '메모' 앱에 저장: 제목 "2026. 12. 20. 부산 조찬당회 링크" + 링크 한 줄, 둘 다 큰 제목 글씨 (같은 제목 있으면 건너뜀)
JC=$(curl -fsSL "$BASE/jochan.txt?t=$(date +%s)" 2>/dev/null)
JURL=$(echo "$JC" | grep -oE 'https://youtube\.com/live/[A-Za-z0-9_-]+' | head -n1)
JD=$(echo "$JC" | head -n1 | grep -oE '^[0-9]{4}\. *[0-9]+\. *[0-9]+\.')
if [ -n "$JURL" ] && [ -n "$JD" ] && { [ "$JD" = "$(dstr 1)" ] || [ "$JD" = "$(dstr 0)" ]; } && [ ! -f "$DIR/memo2_${JURL##*/}" ]; then  # 미리 만든 예약은 전날부터 저장
  osascript - "$JD 부산 조찬당회 링크" "$JURL" <<'AS' && touch "$DIR/memo2_${JURL##*/}" && echo "memo saved"
on run {t, u}
  tell application "Notes"
    if (count of (notes whose name is t)) > 0 then return
    make new note with properties {body:"<h1>" & t & "</h1><h1><a href=\"" & u & "\">" & u & "</a></h1>"}
  end tell
end run
AS
fi

# 2) 지연·실패 경고: 기준 시각이 지났는데 다음 방송 제목이 기대와 다르면 (기준 시각부터 4시간 안에 한 번)
DOW=$(date +%u); HM=$((10#$(date +%H)*60 + 10#$(date +%M))); EXP=""; KEY=""
if [ "$DOW" != 6 ] && [ $HM -ge 450 ] && [ $HM -lt 690 ]; then          # 07:30~11:30, 토요일 제외
  case $DOW in 3) EXP="$(dstr 0) 수요예배";; 5) EXP="$(dstr 0) 금요기도회";; 7) EXP="$(dstr 0) 임마누엘교회(부산) - 구역공과";; *) EXP="$(dstr 1)";; esac
  KEY="dawn"
elif [ "$DOW" = 3 ] && [ $HM -ge 1300 ]; then EXP="$(dstr 1)"; KEY="wed"   # 수 21:40~
elif [ "$DOW" = 7 ] && [ $HM -ge 1420 ]; then EXP="$(dstr 1)"; KEY="sun"   # 주일 23:40~ 월요 새벽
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
    else SAE="⚠️ $(tight "$SUN") 주일 새벽기도 설정 안 됨 (토요 행사 방송이면 직접 만들어 주세요)"
      WHY=$(curl -fsSL "$BASE/state.txt?t=$(date +%s)" 2>/dev/null | sed -n 2p); [ -n "$WHY" ] && SAE="$SAE
이유: $WHY"; fi
    TXT=$(curl -fsSL "$BASE/jochan.txt?t=$(date +%s)" 2>/dev/null)
    if echo "$TXT" | grep -q "youtube.com/live/" && echo "$TXT" | head -n1 | grep -qF "$SUN"; then
      remind "조찬당회 링크 카톡 예약 (07:10)" "$TXT
$SAE" && touch "$MARK" && echo "sunday notified (jochan)"
    else
      remind "$SAE" "이번 주일은 조찬당회 예약이 없어요." && touch "$MARK" && echo "sunday notified"
    fi
  fi
fi
exit 0
