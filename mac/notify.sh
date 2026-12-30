#!/bin/bash
# 방송 알림을 아이폰으로 보냄 (iCloud). 할 일이 있는 것(⚠️ 경고, 🔗 조찬당회 링크)은 체크해야 사라지는 '미리 알림',
# 보고 넘기면 되는 소식(✅ 🔴 📁)은 '캘린더'. 캘린더에 못 넣으면 미리 알림으로 보냄. launchd가 10분마다 실행.
# 이 폴더에 push.py가 있으면 swing2app 푸시(테스터 대상)를 먼저 씀.
# 무엇을 언제 알릴지는 자동화(scripts/automate.py)가 정해서 alerts.txt에 적음. 여기서는
# 1) 처음 보는 알림을 한 번 보내고, 문제가 풀리면 그 경고를 미리 알림 목록에서 지움 (이미 간 푸시는 못 지움)
# 2) 할 일 시각에서 20분(다음 방송 설정 시각은 5분)이 지나도 자동화가 돌지 않았거나, 2시간 넘게 실행되지 않으면 경고
# 3) 조찬당회 전날(또는 당일)에 링크를 '메모' 앱에 한 번 저장
# 4) NAS가 캘린더에 넣은 ⚠️ 경고를 미리 알림으로 옮김. 옮긴 뒤 그 일정의 알람만 꺼서 두 번 울리지 않게 함.
#    맥이 꺼져 있으면 옮기지 못하므로 캘린더가 그대로 울림
# 5) 예배 준비와 방송 시간에는 30초마다, 나머지 시간에는 1분마다 1)을 되풀이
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
CAL="헬로 경고"         # NAS가 만든 iCloud 캘린더 (nas/alert-watch.sh, 헬로 점검). 소식도 여기에 넣음
news_make() {  # 제목, 내용 → 일정을 만들고 번호를 출력
  osascript - "$1" "$2" "$CAL" <<'AS'
on run {t, b, n}
  with timeout of 90 seconds
    tell application "Calendar"
      set c to first calendar whose name is n
      set d to (current date) + 180
      set e to make new event at end of events of c with properties {summary:t, description:b, start date:d, end date:d + 900}
      try
        tell e to make new display alarm at end of display alarms with properties {trigger interval:0}
      on error m
        delete e
        error m
      end try
      set i to uid of e
      reload calendars   -- 아이폰으로 바로 넘기려고
    end tell
  end timeout
  return i
end run
AS
}
news() {  # 제목, 내용 → 3분 뒤 한 번 울리는 일정 (2분은 아이폰에 제때 안 넘어간 적이 있음). 캘린더가 없거나 권한이 없으면 실패
  # 주소(url)는 넣지 않음: 아이폰에 주소와 열기 버튼이 보임. 지울 때 쓸 일정 번호는 news.tsv에 "만든 시각<탭>번호"로 기록
  local id
  id=$(news_make "$1" "$2") || return 1
  printf '%s\t%s\n' "$(date +%s)" "$id" >> "$DIR/news.tsv"
}
drop_news() {  # 하루 지난 소식 일정을 지움 (news.tsv에 적힌, 여기서 만든 것만)
  local at id cut; cut=$(( $(date +%s) - 86400 ))
  [ -s "$DIR/news.tsv" ] || return 0
  while IFS=$'\t' read -r at id; do
    if [ "$at" -lt "$cut" ] && osascript - "$id" "$CAL" <<'AS' >/dev/null 2>&1
on run {i, n}
  with timeout of 30 seconds
    tell application "Calendar" to delete (every event of (first calendar whose name is n) whose uid is i)
  end timeout
end run
AS
    then continue; fi
    printf '%s\t%s\n' "$at" "$id"
  done < "$DIR/news.tsv" > "$DIR/news.new"
  mv "$DIR/news.new" "$DIR/news.tsv"
}
PY="$HOME/Library/Application Support/Daily25Share/app/.venv/bin/python"
STOP="$HOME/Library/Application Support/SwingTestPush/stopped"   # 푸시가 3대 이상에 가면 push.py가 만듦. 있으면 푸시를 쓰지 않음
push() {  # 제목, 내용 → swing2app 푸시. 보낸 것이 확인됐을 때만 성공. 실패해도 다시 보내지 않음 (두 번 가지 않게)
  local body link
  link=$(printf '%s' "$2" | grep -oE 'https://[^[:space:]]+' | head -n1)
  body=$("$PY" -c 'import sys; print(" ".join(sys.argv[1].split())[:140] or "방송 자동화 알림")' "$(printf '%s' "${2:-방송 자동화 알림}" | sed -E 's#https://[^[:space:]]+##g')") || return 1   # 링크는 누르면 열리니 글에서는 뺌
  perl -e 'alarm 240; exec @ARGV' "$PY" "$DIR/push.py" -- "$1" "$body" "${link:-$BASE/}"   # 4분 넘게 멈춰 있으면 끊음
}
notify() {  # 제목, 내용 → (푸시가 있으면 푸시) 소식은 캘린더, 나머지는 미리 알림
  if [ -f "$DIR/push.py" ] && [ -x "$PY" ] && [ ! -e "$STOP" ]; then
    local rc=0
    push "$1" "$2" </dev/null || rc=$?
    case "$rc" in 0|5) return 0;; esac   # 5: 갔지만 3대 이상이라 멈춤 (경고는 warn_stop이 보냄)
    echo "push failed ($rc)"
  fi
  case "$1" in '✅'*|'🔴'*|'📁'*) news "$1" "$2" && return 0; echo "calendar failed";; esac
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
  remind "⚠️ 경고 시험" "급한 경고는 이렇게 미리 알림으로 와요. 체크하면 사라져요." && echo "test reminder"
  if news "✅ 소식 시험" "소식은 이렇게 캘린더로 와요. 넘기면 돼요."; then echo "test calendar"
  else remind "⚠️ 캘린더 연결 안 됨" "시스템 설정 → 개인정보 보호 및 보안 → 자동화에서 캘린더를 켜 주세요. 그때까지 소식도 미리 알림으로 와요."; fi
fi
cleanup
drop_news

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

# NAS가 캘린더에 넣은 ⚠️ 경고. 캘린더 앱에서는 NAS가 붙인 이름(live-, helo-)이 안 보이고 맥이 붙인 번호만 보여서 제목으로 구분함.
# sent.tsv에 h-번호(미리 알림으로 옮김), s-번호(그대로 둠)로 기록
cal_list() {  # 하루 안의 ⚠️ 일정: 번호<탭>시작한 지 몇 초<탭>제목<탭>내용
  osascript - "$CAL" <<'AS' 2>/dev/null
on run {n}
  set out to ""
  with timeout of 30 seconds
    tell application "Calendar"
      set c to first calendar whose name is n
      set cut to (current date) - 86400
      repeat with e in (get every event of c whose start date > cut)
        if summary of e starts with "⚠️" then
          set b to description of e
          if b is missing value then set b to ""
          set out to out & (uid of e) & tab & (((current date) - (start date of e)) as integer) & tab & (summary of e) & tab & b & linefeed
        end if
      end repeat
    end tell
  end timeout
  return out
end run
AS
}
hush() {  # 일정은 두고 알람만 30일 전으로 옮겨 울리지 않게 함 (알람 지우기는 캘린더 앱에서 오류 -10000이 남)
  osascript - "$1" "$CAL" <<'AS' >/dev/null 2>&1
on run {i, n}
  with timeout of 30 seconds
    tell application "Calendar"
      set e to first event of (first calendar whose name is n) whose uid is i
      repeat with k from 1 to count of display alarms of e
        set trigger interval of display alarm k of e to -43200
      end repeat
      repeat with k from 1 to count of sound alarms of e
        set trigger interval of sound alarm k of e to -43200
      end repeat
      reload calendars
    end tell
  end timeout
end run
AS
}
check_cal() {
  local EVENTS ID AGE TITLE BODY
  EVENTS=$(cal_list) || return 0   # 못 읽으면 아무것도 바꾸지 않음 (캘린더가 그대로 울림)
  while IFS="$TAB" read -r ID AGE TITLE BODY; do
    [ -n "$ID" ] || continue
    cut -f1 "$SENT" | grep -qxF -e "h-$ID" -e "s-$ID" && continue
    if grep '^w-' "$SENT" | cut -f2 | grep -qxF -- "$TITLE"; then   # 미리 알림으로 이미 보낸 자동화 경고면 알람만 끔
      hush "$ID" </dev/null && printf 's-%s\t%s\n' "$ID" "$TITLE" >> "$SENT" && echo "hushed $TITLE"
      continue
    fi
    case "$TITLE" in *헬로*|'⚠️ 방송 중 '*|'⚠️ 방송 시작 안 됨'|'⚠️ 방송이 일찍 멈춤') ;; *) continue;; esac   # 헬로 경고(helo-watch.sh, helo-log.sh의 제목)만 옮김
    if [ "$AGE" -gt 600 ]; then printf 's-%s\t%s\n' "$ID" "$TITLE" >> "$SENT"; continue; fi   # 캘린더로 울린 지 오래된 것
    remind "$TITLE" "$BODY" </dev/null || continue
    printf 'h-%s\t%s\n' "$ID" "$TITLE" >> "$SENT"; echo "moved $TITLE"
    hush "$ID" </dev/null || echo "hush failed $TITLE"
  done <<< "$EVENTS"
  while IFS="$TAB" read -r ID TITLE; do   # 풀려서 NAS가 일정을 지운 헬로 경고는 미리 알림에서도 지움
    case "$ID" in h-*) ;; *) continue;; esac
    echo "$EVENTS" | cut -f1 | grep -qxF -- "${ID#h-}" && continue
    unremind "$TITLE" </dev/null
    grep -vF -- "$ID$TAB" "$SENT" > "$SENT.new"; mv "$SENT.new" "$SENT"; echo "cleared $ID"
  done <<< "$(cat "$SENT")"
}
onair() {  # 헬로를 지켜보는 시간: 매일 4~6시대, 수 18~20시대, 금 19~21시대, 주일 7~12시대
  case "$(TZ=Asia/Seoul date +%u%H)" in ?04|?05|?06|318|319|320|519|520|521|707|708|709|710|711|712) return 0;; esac
  return 1
}
# 캘린더 앱은 필요할 때만 씀: 헬로를 지켜보는 시간, 풀리지 않은 경고가 있을 때, 이미 열려 있을 때
maybe_cal() { if onair || grep -q '^[wh]-' "$SENT" || { [ -n "$1" ] && pgrep -x Calendar >/dev/null; }; then check_cal; fi; }
maybe_cal open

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
  local OKRUN R DAY CUT AT DUE M=20
  case "$(TZ=Asia/Seoul date +%u%H)" in 317|517|706|?23) M=5;; esac
  # 성공했거나 돌고 있는(준비될 때까지 40분씩 돎) 실행 중 가장 새것. &status= 로 거른 목록은 옛 결과가 올 때가 있어(12/30 헛경고) 전체 목록에서 직접 고름
  R=$(curl -fsSL "${RUNS%1}10" 2>/dev/null | awk -F'"' '$2 == "status" { s = $4 } $2 == "conclusion" { c = $4 }
    $2 == "created_at" && !t && (s == "in_progress" || c == "success") { t = $4 } END { print t }')
  OKRUN=; [ -n "$R" ] && OKRUN=$(date -j -u -f "%Y-%m-%dT%H:%M:%SZ" "$R" +%s)
  if [ -n "$OKRUN" ]; then
    DAY=$(TZ=Asia/Seoul date -v-${M}M +%Y-%m-%d); CUT=$(TZ=Asia/Seoul date -v-${M}M +%H:%M)   # 몇 분 전 기준이라 23:50 같은 시각도 자정을 넘겨 확인됨
    AT=$(curl -fsSL "$BASE/monitor.json?t=$(date +%s)" 2>/dev/null | awk -F'"' -v d="$DAY" -v c="$CUT" '
      /^  "[0-9]/ { on = ($2 == d) }
      $2 == "at" { a = $4 }   # 이미 끝났거나 결과가 나온 일은 늦은 것이 아님. 아직 예정(wait)인 것만 봄
      on && $2 == "s" && $4 == "wait" && a <= c && a > m { m = a }
      END { print m }')
    DUE=0; [ -n "$AT" ] && DUE=$(TZ=Asia/Seoul date -j -f "%Y-%m-%d %H:%M:%S" "$DAY $AT:00" +%s)
    if [ -f "$DIR/late" ] && [ "$OKRUN" -ge "$(cat "$DIR/late")" ]; then unremind "$LATE"; rm -f "$DIR/late"; echo "late cleared"; fi
    if [ "$OKRUN" -lt "$DUE" ] && [ ! -f "$DIR/late" ]; then
      notify "$LATE" "$AT 할 일이 아직 안 돌았음" && echo "$DUE" > "$DIR/late" && echo "late $AT (지금 $(TZ=Asia/Seoul date +%H:%M:%S), 마지막 실행 $R)"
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

# 5) 9분 동안 알림만 다시 확인. 조찬당회 예약(토 22시대), 수·금 저녁 예배(17~19시대), 다음 날 새벽기도(23시대), 주일 6~9시대, 헬로를 지켜보는 시간에는 30초마다.
#    나머지 시간의 1분마다는 NAS 일정이 울리기 전에(2분) 미리 알림으로 먼저 보내려는 것
LATED=
while [ "$SECONDS" -lt 530 ]; do
  FAST=
  case "$(TZ=Asia/Seoul date +%u%H)" in 622|317|318|319|517|518|519|706|707|708|709|?05|?23) FAST=1;; esac
  if [ -n "$FAST" ] || onair; then sleep 30; else sleep 60; fi
  check_alerts; maybe_cal
  if [ -n "$FAST" ] && [ -z "$LATED" ] && [ "$SECONDS" -ge 270 ]; then LATED=1; check_late; fi
done
exit 0
