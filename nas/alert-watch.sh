APPLE_ID='여기에_애플_계정'
APP_PW='여기에_앱_암호'
TEST='예'
# 위 세 줄만 바꿔요. 애플 계정과 앱 암호는 HeloCheck 작업에 넣은 것과 같아요. 값에 작은따옴표(')가 있으면 안 돼요.
# TEST가 '예'면 시험 알림을 한 번 보내요. 확인이 끝나면 TEST='' 로 바꿔요.

# 방송 자동화의 ⚠️ 경고를 맥 없이 아이폰으로 보냄 (iCloud "헬로 경고" 캘린더). 시놀로지 작업 스케줄러에서 5분마다 실행.
# 경고 하나에 일정 하나를 만들고, 문제가 풀리면 그 일정을 지움. 이미 보낸 경고는 일정 이름으로 알아보므로 두 번 보내지 않음.
# 끝난 상태 번호: 0 정상, 5 알림을 못 보냄, 6 경고 목록을 읽지 못함

umask 077
export LC_ALL=C TZ=KST-9
W=$(mktemp -d) || exit 5
trap 'rm -rf "$W"' EXIT
esc() { printf '%s' "$1" | sed 's/[\\"]/\\&/g'; }
say() { echo "$(date '+%F %T') $*"; }
ALERTS=https://rutcvision-byte.github.io/youtube-live-title/alerts.txt

# ---- 아이폰 알림: iCloud 캘린더에 일정을 넣고 지움
printf 'user = "%s:%s"\n' "$(esc "$APPLE_ID")" "$(esc "$APP_PW")" > "$W/auth"
dav() { curl -s -m 30 -K "$W/auth" -o "$W/out" -w '%{http_code}' "$@"; }
ROOT=https://caldav.icloud.com
CAL=
full() { case "$1" in http*) printf '%s' "$1";; *) printf '%s%s' "$ROOT" "$1";; esac; }
ask() {  # 주소, 찾을 항목 → 그 안의 href
  C=$(dav -X PROPFIND -H 'Depth: 0' -H 'Content-Type: application/xml; charset=utf-8' --data-binary \
    "<?xml version=\"1.0\"?><d:propfind xmlns:d=\"DAV:\" xmlns:c=\"urn:ietf:params:xml:ns:caldav\"><d:prop><$2/></d:prop></d:propfind>" "$1")
  R=$(tr -d '\r\n' < "$W/out" | sed -n "s/.*${2#*:}[^>]*>[^<]*<[^>]*href[^>]*>\([^<]*\)<.*/\1/p")
  [ "$C" = 207 ] && [ -n "$R" ] || { say "[iCloud] 실패 ($C)"; return 1; }
}
open_cal() {
  [ -z "$CAL" ] || return 0
  ask "$ROOT/" d:current-user-principal || return 1
  ask "$(full "$R")" c:calendar-home-set || return 1
  R=$(full "$R"); CAL="${R%/}/helo-alert"
  dav -X MKCALENDAR -H 'Content-Type: application/xml; charset=utf-8' --data-binary \
    '<?xml version="1.0" encoding="utf-8"?><c:mkcalendar xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav"><d:set><d:prop><d:displayname>헬로 경고</d:displayname><c:supported-calendar-component-set><c:comp name="VEVENT"/></c:supported-calendar-component-set></d:prop></d:set></c:mkcalendar>' "$CAL/" > /dev/null
}
utc() { date -u -d "@$1" +%Y%m%dT%H%M%SZ; }
ical() { printf '%s' "$1" | sed 's/\\/\\\\/g; s/;/\\;/g; s/,/\\,/g'; }
put() {  # 이름, 제목, 내용 → 2분 뒤에 울리고 3분 뒤 한 번 더 울리는 일정
  local n t b; n=$(date +%s); t=$(ical "$2"); b=$(ical "$3")
  printf '%s\r\n' BEGIN:VCALENDAR VERSION:2.0 'PRODID:-//live-alert//KO' BEGIN:VEVENT "UID:$1-$n" \
    "DTSTAMP:$(utc "$n")" "DTSTART:$(utc $((n + 120)))" "DTEND:$(utc $((n + 1020)))" \
    "SUMMARY:$t" "DESCRIPTION:$b" TRANSP:TRANSPARENT \
    BEGIN:VALARM ACTION:DISPLAY "DESCRIPTION:$t" TRIGGER:PT0S END:VALARM \
    BEGIN:VALARM ACTION:DISPLAY "DESCRIPTION:$t" TRIGGER:PT3M END:VALARM \
    END:VEVENT END:VCALENDAR > "$W/event.ics"
  C=$(dav -X PUT -H 'Content-Type: text/calendar; charset=utf-8' -H 'If-None-Match: *' --data-binary "@$W/event.ics" "$CAL/$1.ics")
  case "$C" in 201|204) say "[알림] $2";; 412) ;; *) say "[알림] 못 보냄 ($C)"; return 1;; esac   # 412: 이미 보낸 경고
}

if [ "$TEST" = '예' ]; then
  open_cal && put "live-test-$(date +%s)" '⚠️ 방송 알림 시험' '시험 알림이에요. 맥이 꺼져 있어도 와요.' || exit 5
  exit 0
fi
curl -fsS -m 30 --retry 2 -o "$W/alerts" "$ALERTS?t=$(date +%s)" && head -n 1 "$W/alerts" | grep -q '^#' || { say '경고 목록을 읽지 못함'; exit 6; }
open_cal || exit 5

# 지금 있는 경고(w-)와 주일 1부 제목 바꿈 알림(part1-) 보내기. 한 줄: id<탭>제목<탭>내용
RC=0; : > "$W/keep"
TAB=$(printf '\t')
while IFS="$TAB" read -r id title body; do
  case "$id" in w-*|part1-*) ;; *) continue;; esac
  name="live-$(printf '%s' "$id" | md5sum | cut -c1-16)"
  echo "$name" >> "$W/keep"
  put "$name" "$title" "$body" || RC=5
done < "$W/alerts"

# 풀린 경고의 일정 지우기 (이 스크립트가 만든 live- 일정만)
C=$(dav -X PROPFIND -H 'Depth: 1' -H 'Content-Type: application/xml; charset=utf-8' --data-binary \
  '<?xml version="1.0"?><d:propfind xmlns:d="DAV:"><d:prop><d:getetag/></d:prop></d:propfind>' "$CAL/")
[ "$C" = 207 ] || { say "[iCloud] 목록 실패 ($C)"; exit 5; }
tr '<' '\n' < "$W/out" | sed -n 's/^[^>]*href[^>]*>.*\/\(live-[0-9a-f]\{16\}\)\.ics.*/\1/p' | sort -u > "$W/have"
while read -r name; do
  grep -qx -- "$name" "$W/keep" && continue
  dav -X DELETE "$CAL/$name.ics" > /dev/null; say "[풀림] $name"
done < "$W/have"
exit "$RC"
