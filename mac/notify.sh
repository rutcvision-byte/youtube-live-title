#!/bin/bash
# 방송 알림을 swing2app 푸시(테스터 대상)로 보내고, 푸시가 안 되면 맥 '미리 알림'으로 대신 보냄 (iCloud로 아이폰에서도 울림).
# 이 폴더에 push.py가 없으면 미리 알림만 씀. launchd가 10분마다 실행.
# 무엇을 언제 알릴지는 자동화(scripts/automate.py)가 정해서 alerts.txt에 적음. 여기서는
# 1) 처음 보는 알림을 한 번 보내고, 문제가 풀리면 그 경고를 미리 알림 목록에서 지움 (이미 간 푸시는 못 지움)
# 2) 할 일 시각에서 20분(다음 방송 설정 시각은 5분)이 지나도 자동화가 돌지 않았거나, 2시간 넘게 실행되지 않으면 경고
# 3) 조찬당회 전날(또는 당일)에 링크를 '메모' 앱에 한 번 저장
# 4) 토요일 22시대, 수·금 17~19시대, 매일 5시대와 23시대, 주일 6~9시대에는 1)을 30초마다 되풀이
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
PY="$HOME/Library/Application Support/Daily25Share/app/.venv/bin/python"
STOP="$HOME/Library/Application Support/SwingTestPush/stopped"   # 푸시가 3대 이상에 가면 push.py가 만듦. 있으면 푸시를 쓰지 않음
push() {  # 제목, 내용 → swing2app 푸시. 보낸 것이 확인됐을 때만 성공. 실패해도 다시 보내지 않음 (두 번 가지 않게)
  local body link
  link=$(printf '%s' "$2" | grep -oE 'https://[^[:space:]]+' | head -n1)
  body=$("$PY" -c 'import sys; print(" ".join(sys.argv[1].split())[:140] or "방송 자동화 알림")' "$(printf '%s' "${2:-방송 자동화 알림}" | sed -E 's#https://[^[:space:]]+##g')") || return 1   # 링크는 누르면 열리니 글에서는 뺌
  perl -e 'alarm 240; exec @ARGV' "$PY" "$DIR/push.py" -- "$1" "$body" "${link:-$BASE/}"   # 4분 넘게 멈춰 있으면 끊음
}
notify() {  # 제목, 내용 → 푸시, 안 되면 미리 알림
  if [ -f "$DIR/push.py" ] && [ -x "$PY" ] && [ ! -e "$STOP" ]; then
    local rc=0
    push "$1" "$2" </dev/null || rc=$?
    case "$rc" in 0|5) return 0;; esac   # 5: 갔지만 3대 이상이라 멈춤 (경고는 warn_stop이 보냄)
    echo "push failed ($rc)"
  fi
  remind "$1" "$2"
}
warn_stop() {  # 푸시가 멈췄으면 미리 알림으로 한 번 경고
  local why
  [ -e "$STOP" ] || { rm -f "$DIR/stop_warned"; return 0; }
  [ -f "$DIR/stop_warned" ] && return 0
  why=$(head -n1 "$STOP")
  remind "⚠️ 푸시 멈춤" "${why:-받은 기기 수를 확인하지 못함}
swing2app 발송이력보기에서 확인해 주세요. 이제 알림은 미리 알림으로만 와요. 푸시를 다시 켜려면 클로드에게 말해 주세요." && touch "$DIR/stop_warned" && echo "push stopped"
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
unremind() {  # 문제가 풀린 경고를 '방송 미리 알림' 목록에서 지움
  osascript - "$1" "$LIST" <<'AS' >/dev/null 2>&1
on run {t, n}
  tell application "Reminders"
    if exists list n then delete (every reminder of list n whose name is t)
  end tell
end run
AS
}
dstr() { echo "$(date -v+${1}d +%Y). $((10#$(date -v+${1}d +%m))). $((10#$(date -v+${1}d +%d)))."; }

if [ -f "$DIR/.test" ]; then
  rm -f "$DIR/.test"
  notify "방송 알림 켜짐" "이제 여기로 알려 드려요." && echo "test reminder"
fi
cleanup

# 1) alerts.txt: 한 줄에 "id<탭>제목<탭>내용". 보낸 것은 sent.tsv에 "id<탭>제목"으로 기록
SENT="$DIR/sent.tsv"; touch "$SENT"
TAB=$(printf '\t')
check_alerts() {
  if ALERTS=$(curl -fsSL "$BASE/alerts.txt?t=$(date +%s)" 2>/dev/null) && [ -n "$ALERTS" ]; then
    while IFS="$TAB" read -r ID TITLE BODY; do
      case "$ID" in ''|'#'*) continue;; esac
      cut -f1 "$SENT" | grep -qxF -- "$ID" && continue
      notify "$TITLE" "$(printf '%b' "$BODY")" </dev/null && printf '%s\t%s\n' "$ID" "$TITLE" >> "$SENT" && echo "sent $ID"
    done <<< "$ALERTS"
    while IFS="$TAB" read -r ID TITLE; do   # 풀린 문제(w-로 시작)는 지움
      case "$ID" in w-*) ;; *) continue;; esac
      echo "$ALERTS" | cut -f1 | grep -qxF -- "$ID" && continue
      unremind "$TITLE"
      grep -vF -- "$ID$TAB" "$SENT" > "$SENT.new"; mv "$SENT.new" "$SENT"; echo "cleared $ID"
    done <<< "$(cat "$SENT")"
    tail -n 200 "$SENT" > "$SENT.new" && mv "$SENT.new" "$SENT"
  fi
}
check_alerts

# 2) 자동화가 멈췄는지 (GitHub 실행 기록)
last_run() {  # 마지막 실행 시각(초). 인자는 조회 조건
  local t
  t=$(curl -fsSL "$RUNS$1" 2>/dev/null | grep -m1 '"created_at"' | sed 's/.*"\([0-9T:-]*\)Z".*/\1/')
  [ -n "$t" ] && date -j -u -f "%Y-%m-%dT%H:%M:%S" "$t" +%s
}
LAST=$(last_run)
if [ -n "$LAST" ]; then
  AGE=$(( ( $(date -u +%s) - LAST ) / 60 ))
  STALL="⚠️ 자동화 멈춤"
  if [ "$AGE" -gt 120 ]; then
    [ -f "$DIR/stalled" ] || { notify "$STALL" "마지막 실행: ${AGE}분 전" && touch "$DIR/stalled" && echo "stalled"; }
  elif [ -f "$DIR/stalled" ]; then unremind "$STALL"; rm -f "$DIR/stalled"; fi
fi

# 할 일 시각(monitor.json)에서 20분(다음 방송을 설정하는 시간대는 5분)이 지나도 그 뒤에 끝났거나 돌고 있는 실행이 없으면 경고. 실행이 돌면 지움. 돌았는데도 안 된 일은 alerts.txt가 알림
LATE="⚠️ 자동화 늦어짐"
check_late() {
  local OKRUN NOWRUN DAY CUT AT DUE M=20
  case "$(TZ=Asia/Seoul date +%u%H)" in 317|517|706|?23) M=5;; esac
  OKRUN=$(last_run "&status=success")
  NOWRUN=$(last_run "&status=in_progress")   # 준비될 때까지 40분씩 도는 실행은 늦은 것이 아님
  [ -n "$NOWRUN" ] && [ "$NOWRUN" -gt "${OKRUN:-0}" ] && OKRUN=$NOWRUN
  if [ -n "$OKRUN" ]; then
    DAY=$(TZ=Asia/Seoul date -v-${M}M +%Y-%m-%d); CUT=$(TZ=Asia/Seoul date -v-${M}M +%H:%M)   # 몇 분 전 기준이라 23:50 같은 시각도 자정을 넘겨 확인됨
    AT=$(curl -fsSL "$BASE/monitor.json?t=$(date +%s)" 2>/dev/null | awk -F'"' -v d="$DAY" -v c="$CUT" '
      /^  "[0-9]/ { on = ($2 == d) }
      on && $2 == "at" && $4 <= c && $4 > m { m = $4 }
      END { print m }')
    DUE=0; [ -n "$AT" ] && DUE=$(TZ=Asia/Seoul date -j -f "%Y-%m-%d %H:%M:%S" "$DAY $AT:00" +%s)
    if [ -f "$DIR/late" ] && [ "$OKRUN" -ge "$(cat "$DIR/late")" ]; then unremind "$LATE"; rm -f "$DIR/late"; echo "late cleared"; fi
    if [ "$OKRUN" -lt "$DUE" ] && [ ! -f "$DIR/late" ]; then
      notify "$LATE" "$AT 할 일이 아직 안 돌았음" && echo "$DUE" > "$DIR/late" && echo "late $AT"
    fi
  fi
}
check_late

# 3) 조찬당회 링크를 '메모' 앱에 저장: 제목 "2026. 12. 20. 부산 조찬당회 링크" + 링크 한 줄, 둘 다 큰 제목 글씨 (같은 제목 있으면 건너뜀)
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

warn_stop

# 4) 조찬당회 예약(토 22시대), 수·금 저녁 예배(17~19시대), 다음 날 새벽기도(23시대), 구역공과(주일 6시대) 준비 시간과 새벽기도(5시대), 조찬당회(주일 7~8시대), 구역공과(주일 9시대) 시작 무렵에는 끝나지 않고 9분 동안 30초마다 알림만 다시 확인 (실패와 방송 시작을 빨리 알리려고)
case "$(TZ=Asia/Seoul date +%u%H)" in 622|317|318|319|517|518|519|706|707|708|709|?05|?23)
  for N in $(seq 18); do sleep 30; check_alerts; [ "$N" = 9 ] && check_late; done;;
esac
exit 0
