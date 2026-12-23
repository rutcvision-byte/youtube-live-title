#!/usr/bin/env python3
"""예배 라이브 자동화 (GitHub Actions에서 30분마다 실행).

1. 끝난 새벽/수요/금요/주일 새벽 방송 → "새벽, 수요, 금요기도회" 재생목록에 넣기
   끝난 구역공과·주일 1부, 주일 2부 → "날짜 구역공과, 주일 1부 다시보기" / "날짜 주일 2부 다시보기"로 제목 바꾸고 "주일 예배 다시보기" 재생목록에 넣기
2. 끝난 조찬당회 → 종료 15분 뒤 비공개 + "조찬당회 메시지" 재생목록에 넣기
3. 다음 정규 예배 (주일 새벽기도 뒤에는 구역공과) → 장비가 쓰는 예정 방송의 제목·썸네일만 바꾸고 (새로 만들지 않음) 날짜 제목과 썸네일 넣기
4. 그 주 주일이 부산(임마누엘교회)이면 조찬당회 방송 예약 → jochan.txt 에 링크 저장

필요한 비밀값: YT_CLIENT_ID, YT_CLIENT_SECRET, YT_REFRESH_TOKEN
(교회 유튜브 계정으로 발급, 권한: youtube + calendar.readonly)
DRY_RUN=1 이면 읽기만 하고 아무것도 바꾸지 않음.
"""
import glob, json, os, re, subprocess, sys, tempfile, urllib.parse, urllib.request, urllib.error
from datetime import datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))
API = 'https://www.googleapis.com/youtube/v3'
DRY = os.environ.get('DRY_RUN') == '1'
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WD = '월화수목금토일'  # datetime.weekday(): 월=0
REGULAR_PLAYLIST = os.environ.get('REGULAR_PLAYLIST', '새벽, 수요, 금요기도회')
JOCHAN_PLAYLIST = os.environ.get('JOCHAN_PLAYLIST', '조찬당회 메시지')
JOCHAN_PRIVACY = os.environ.get('JOCHAN_PRIVACY', 'unlisted')  # 지난 방송은 비공개로 바뀌므로 복사하지 않음
REGULAR_RE = re.compile(r'새벽기도|수요예배|금요기도회')
SUNDAY_RE = re.compile(r'구역공과|주일\s*1부')  # 구역공과 방송은 끊기지 않고 사용자가 제목을 주일 1부로 바꿈
SUNDAY_PLAYLIST = os.environ.get('SUNDAY_PLAYLIST', '주일 예배 다시보기')  # 끝나면 제목 "날짜 구역공과, 주일 1부 다시보기"
SUNDAY2_RE = re.compile(r'주일\s*2부')  # 오후 주일 2부: 끝나면 제목 "날짜 주일 2부 다시보기", 같은 재생목록
THUMB_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), '예배자동화')
NOW = datetime.now(timezone.utc)
TOKEN = None


def log(*a):
    print(*a, flush=True)


def http(method, url, body=None, headers=None, raw=False):
    h = dict(headers or {})
    data = None
    if body is not None:
        if isinstance(body, (bytes, bytearray)):
            data = bytes(body)
        else:
            data = json.dumps(body).encode()
            h.setdefault('Content-Type', 'application/json')
    req = urllib.request.Request(url, data=data, method=method, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            b = r.read()
            return b if raw else (json.loads(b) if b else {})
    except urllib.error.HTTPError as e:
        raise RuntimeError(f'{method} {url.split("?")[0]} → {e.code}: {e.read()[:400].decode("utf-8", "replace")}')


def auth():
    global TOKEN
    d = urllib.parse.urlencode({
        'client_id': os.environ['YT_CLIENT_ID'], 'client_secret': os.environ['YT_CLIENT_SECRET'],
        'refresh_token': os.environ['YT_REFRESH_TOKEN'], 'grant_type': 'refresh_token'}).encode()
    TOKEN = json.loads(urllib.request.urlopen('https://oauth2.googleapis.com/token', d, timeout=30).read())['access_token']


def api(method, path, body=None, base=API):
    return http(method, base + path, body, {'Authorization': 'Bearer ' + TOKEN})


def write(method, path, body=None):
    if DRY:
        log('  [DRY] ', method, path.split('?')[0], json.dumps(body, ensure_ascii=False)[:200] if body else '')
        return {'id': 'DRY'}
    return api(method, path, body)


def parse_t(s):
    return datetime.fromisoformat(s.replace('Z', '+00:00')) if s else None


def load_jochan_ids():
    """자동화가 만든 조찬당회 방송 id (jochan_ids.txt + jochan.txt 링크)"""
    ids = set()
    for name in ('jochan_ids.txt', 'jochan.txt'):
        p = os.path.join(ROOT, name)
        if os.path.exists(p):
            ids |= set(re.findall(r'(?:live/|^)([A-Za-z0-9_-]{11})\s*$', open(p, encoding='utf-8').read(), re.M))
    return ids


JOCHAN_IDS = load_jochan_ids()


def mine(b):
    """일부 공개 방송은 사용자가 따로 만든 것이라 건드리지 않음 (자동화가 만든 조찬당회만 예외, 사용자 요청 2026-12-20)"""
    return b['status']['privacyStatus'] != 'unlisted' or b['id'] in JOCHAN_IDS


def broadcasts(status, n=50, all=False):
    items = api('GET', f'/liveBroadcasts?part=snippet,status,contentDetails&broadcastStatus={status}&broadcastType=all&maxResults={n}').get('items', [])
    return items if all else [b for b in items if mine(b)]


def find_playlist(name):
    want = re.sub(r'[\s,]', '', name)
    tok = ''
    while True:
        d = api('GET', '/playlists?part=snippet&mine=true&maxResults=50' + (f'&pageToken={tok}' if tok else ''))
        for p in d.get('items', []):
            if re.sub(r'[\s,]', '', p['snippet']['title']) == want:
                return p['id']
        tok = d.get('nextPageToken')
        if not tok:
            raise RuntimeError(f'재생목록 "{name}"을 찾지 못했어요.')


def add_to_playlist(pid, vid, title):
    try:
        if api('GET', f'/playlistItems?part=id&playlistId={pid}&videoId={vid}').get('items'):
            return
    except RuntimeError as e:  # 가끔 404가 남. 중복 방지를 위해 이번엔 건너뛰고 다음 실행 때 다시 시도
        return log('  재생목록 확인 실패, 다음에 다시:', title, str(e)[:80])
    log('  재생목록에 추가:', title)
    write('POST', '/playlistItems?part=snippet', {'snippet': {'playlistId': pid, 'resourceId': {'kind': 'youtube#video', 'videoId': vid}}})


def make_public(vid, title):
    v = api('GET', f'/videos?part=status&id={vid}')['items'][0]['status']
    log('  공개로 바꾸기:', title)
    write('PUT', '/videos?part=status', {'id': vid, 'status': {
        'privacyStatus': 'public', 'embeddable': v.get('embeddable', True), 'license': v.get('license', 'youtube'),
        'publicStatsViewable': v.get('publicStatsViewable', True), 'selfDeclaredMadeForKids': v.get('madeForKids', False)}})


def set_thumb(vid, jpg):
    log('  썸네일 올리기', len(jpg), 'bytes')
    if DRY:
        return
    ct = 'image/png' if jpg[:4] == b'\x89PNG' else 'image/jpeg'
    http('POST', f'https://www.googleapis.com/upload/youtube/v3/thumbnails/set?uploadType=media&videoId={vid}',
         jpg, {'Authorization': 'Bearer ' + TOKEN, 'Content-Type': ct})


def shrink(path):
    """유튜브 썸네일은 2MB까지라 크면 JPG로 줄임 (ImageMagick)"""
    b = open(path, 'rb').read()
    if len(b) <= 2_000_000:
        return b
    out = os.path.join(tempfile.gettempdir(), 'thumb.jpg')
    for cmd in ('magick', 'convert'):
        try:
            subprocess.run([cmd, path, '-resize', '1920x1080>', '-quality', '85', out], check=True, capture_output=True)
            return open(out, 'rb').read()
        except Exception:
            continue
    raise RuntimeError(f'썸네일이 2MB보다 커요: {os.path.basename(path)}')


def rotation_thumb():
    """예배자동화/실시간 01.png, 실시간 02.png … 를 차례로 돌려 씀. 쓴 번호는 thumb_rotation.txt에 기록"""
    files = sorted((f for f in glob.glob(os.path.join(THUMB_DIR, '실시간*'))
                    if re.search(r'실시간\s*(\d+)\.(png|jpe?g)$', f, re.I)),
                   key=lambda f: int(re.search(r'(\d+)\.\w+$', f).group(1)))
    if not files:
        return None
    p = os.path.join(ROOT, 'thumb_rotation.txt')
    last = open(p, encoding='utf-8').readline().strip() if os.path.exists(p) else ''
    names = [os.path.basename(f) for f in files]
    f = files[(names.index(last) + 1) % len(files)] if last in names else files[0]
    log('  기본 썸네일:', os.path.basename(f))
    if not DRY:
        write_file('thumb_rotation.txt', os.path.basename(f) + '\n')
    return shrink(f)


def date_str(d):  # 2026. 12. 17.
    return f'{d.year}. {d.month}. {d.day}.'


def service_for(start_kst):
    """캘린더 일정 시작 시각 → 예배 이름"""
    w = start_kst.weekday()
    if start_kst.hour < 12:
        return '주일 새벽기도' if w == 6 else '새벽기도'
    return {2: '수요예배', 4: '금요기도회'}.get(w)


def title_for(svc, d):
    if svc == '구역공과':
        return f'[4K LIVE] {date_str(d)} 임마누엘교회(부산) - 구역공과'
    if svc in ('수요예배', '금요기도회', '주일 새벽기도'):
        return f'{date_str(d)} {svc}'
    return f'{date_str(d)} ({WD[d.weekday()]}) {svc}'


def svc_of_title(t):
    for s in ('주일 새벽기도', '새벽기도', '수요예배', '금요기도회', '구역공과'):
        if t.rstrip().endswith(s):
            return s
    return '구역공과' if SUNDAY_RE.search(t) else None  # 주일 1부로 바뀐 제목도 같은 방송


def recent(b, days=3):
    end = parse_t(b['snippet'].get('actualEndTime'))
    return end and NOW - end < timedelta(days=days)


# ---------- 1, 2. 끝난 방송 정리 ----------
MOVE_AT = {'새벽기도': (6, 50), '주일 새벽기도': (6, 50), '수요예배': (21, 0), '금요기도회': (22, 30)}  # 재생목록 옮기는 시각(KST)


def move_time_passed(b, t):
    """방송이 끝난 날 정해진 시각(KST)이 지났는지"""
    hm = MOVE_AT.get(svc_of_title(t))
    end = parse_t(b['snippet'].get('actualEndTime'))
    if not hm or not end:
        return True
    e = end.astimezone(KST)
    return NOW >= max(end, e.replace(hour=hm[0], minute=hm[1], second=0, microsecond=0))


def rename(vid, old, new):
    if old == new:
        return
    log('  제목 바꾸기:', old, '→', new)
    v = api('GET', f'/videos?part=snippet&id={vid}')['items'][0]['snippet']
    sn = {'title': new, 'description': v.get('description', ''), 'categoryId': v['categoryId']}
    for k in ('tags', 'defaultLanguage'):
        if v.get(k):
            sn[k] = v[k]
    write('PUT', '/videos?part=snippet', {'id': vid, 'snippet': sn})


def sunday_replay_title(b, t):
    """끝난 주일 방송의 다시보기 제목 (날짜는 방송한 주일, 사용자 요청 2026-12-20)"""
    d = parse_t(b['snippet'].get('actualStartTime') or b['snippet']['actualEndTime']).astimezone(KST)
    return f'{date_str(d)} 주일 2부 다시보기' if SUNDAY2_RE.search(t) else f'{date_str(d)} 구역공과, 주일 1부 다시보기'


def finish_completed(done):
    reg_pl = jo_pl = sun_pl = None
    for b in done:
        t, vid = b['snippet']['title'], b['id']
        is_sun = SUNDAY_RE.search(t) or SUNDAY2_RE.search(t)
        if not recent(b, days=8 if is_sun else 3):  # 주일 방송은 놓친 제목도 고치도록 한 주 동안 확인
            continue
        if '조찬' in t:
            if vid not in JOCHAN_IDS:  # 자동화가 만든 조찬당회만 처리
                continue
            end = parse_t(b['snippet']['actualEndTime'])
            if NOW - end < timedelta(minutes=15):
                continue
            if b['status']['privacyStatus'] != 'private':
                v = api('GET', f'/videos?part=status&id={vid}')['items'][0]['status']
                log('  비공개로 바꾸기:', t)
                write('PUT', '/videos?part=status', {'id': vid, 'status': {
                    'privacyStatus': 'private', 'embeddable': v.get('embeddable', True), 'license': v.get('license', 'youtube'),
                    'publicStatsViewable': v.get('publicStatsViewable', True), 'selfDeclaredMadeForKids': v.get('madeForKids', False)}})
            jo_pl = jo_pl or find_playlist(JOCHAN_PLAYLIST)
            add_to_playlist(jo_pl, vid, t)
        elif is_sun:  # 구역공과·주일 1부, 주일 2부: 끝나면 다시보기 제목으로 바꾸고 재생목록 이동
            if not SUNDAY_PLAYLIST:
                log('  주일 예배 재생목록이 아직 정해지지 않아 건너뜀:', t)
                continue
            rename(vid, t, sunday_replay_title(b, t))
            sun_pl = sun_pl or find_playlist(SUNDAY_PLAYLIST)
            add_to_playlist(sun_pl, vid, t)
        elif REGULAR_RE.search(t):
            if not move_time_passed(b, t):
                continue
            reg_pl = reg_pl or find_playlist(REGULAR_PLAYLIST)
            add_to_playlist(reg_pl, vid, t)


# ---------- 3. 다음 방송 ----------
def next_event(done):
    """다음 정규 예배 시각. 새벽은 월~금과 주일(토요일 없음), 수요/금요는 저녁.
    (교회 계정 캘린더는 채널(브랜드 계정) 로그인으로 읽을 수 없어서 고정 일정 + 지난 방송 시각을 씀.
    방송은 장비가 송출을 시작할 때 자동 시작되므로 예약 시각이 몇 분 달라도 괜찮음)"""
    def tod(svc, default):
        for b in done:
            if (svc_of_title(b['snippet']['title']) or '').replace('주일 ', '') == svc:
                t = parse_t(b['snippet'].get('scheduledStartTime') or b['snippet'].get('actualStartTime'))
                if t:
                    t = t.astimezone(KST)
                    return t.hour, t.minute
        return default
    times = {'새벽기도': tod('새벽기도', (5, 10)), '수요예배': tod('수요예배', (19, 30)), '금요기도회': tod('금요기도회', (20, 0))}
    now = NOW.astimezone(KST)
    cands = []
    for i in range(3):
        d = (now + timedelta(days=i)).date()
        for svc, (h, m) in times.items():
            if svc == '수요예배' and d.weekday() != 2 or svc == '금요기도회' and d.weekday() != 4:
                continue
            if svc == '새벽기도' and d.weekday() == 5:  # 토요일은 방송 없음
                continue
            t = datetime(d.year, d.month, d.day, h, m, tzinfo=KST)
            if t > now:
                cands.append(t)
    return min(cands)


def thumb_for(svc, done):
    svc = '새벽기도' if svc == '주일 새벽기도' else svc  # 새벽과 주일 새벽은 같은 썸네일
    f = os.path.join(ROOT, 'thumbs', svc.replace(' ', '_') + '.jpg')
    if os.path.exists(f):
        return open(f, 'rb').read()
    for b in done:  # 같은 예배의 지난 방송 썸네일을 그대로 다시 씀
        if (svc_of_title(b['snippet']['title']) or '').replace('주일 ', '') == svc:
            th = b['snippet'].get('thumbnails', {})
            for k in ('maxres', 'standard', 'high'):
                if k in th:
                    return http('GET', th[k]['url'], raw=True)
            return None
    return None


def prepare_next(done):
    regular = [b for b in done if svc_of_title(b['snippet']['title']) and b['contentDetails'].get('boundStreamId')]  # 구역공과 포함
    if not regular:
        return log('  지난 정규 방송을 못 찾아서 건너뜀')
    last = regular[0]
    if not move_time_passed(last, last['snippet']['title']):  # 재생목록 이동 시각 뒤에 제목 변경
        return log('  지난 방송 재생목록 이동 시각 전이라 제목 변경은 나중에:', last['snippet']['title'])
    nk = NOW.astimezone(KST)
    end = parse_t(last['snippet'].get('actualEndTime'))
    if svc_of_title(last['snippet']['title']) == '주일 새벽기도' and end and end.astimezone(KST).date() == nk.date():
        sk = nk  # 주일 새벽기도 끝나면 그날 구역공과 (사용자 요청 2026-12-20)
    else:
        start = next_event(done)
        if not start:
            return log('  캘린더에 다음 일정이 없음')
        sk = start.astimezone(KST)
    if sk.weekday() == 6 and NOW < datetime.combine(sk.date() - timedelta(days=1), datetime.min.time(), KST).replace(hour=21):
        set_state('waiting', '주일 새벽기도는 토요일 21:00에 설정')  # 토요일 행사 때는 사용자가 직접 만듦
        return log('  주일 새벽기도는 토요일 21:00 이후에 설정함')
    if sk.weekday() == 0 and sk.hour < 12 and NOW < datetime.combine(sk.date() - timedelta(days=1), datetime.min.time(), KST).replace(hour=23):
        set_state('waiting', '월요일 새벽기도는 주일 23:00에 설정')  # 그 전 돌발 방송은 사용자가 직접 (사용자 요청 2026-12-20)
        return log('  월요일 새벽기도는 주일 23:00 이후에 설정함')
    sid = last['contentDetails']['boundStreamId']
    live = [b for b in broadcasts('active', 10) if b['contentDetails'].get('boundStreamId') == sid]
    if live and svc_of_title(live[0]['snippet']['title']) == '구역공과':  # 구역공과·주일 1부 방송 중: 끝나면 재생목록 이동 후 월요 새벽 설정
        set_state('waiting', '구역공과·주일 1부 방송 중')
        return log('  구역공과·주일 1부 방송 중')
    if live:  # 방송 중에는 못 바꿈: 알리고 15분마다 다시 시도(워크플로의 retry 실행)
        why = '실시간 방송 중이라 자동화가 늦어짐 (끝나면 이어서 진행): ' + live[0]['snippet']['title'][:60]
        set_state('retry', why)
        notice(why)
        return log('  지금 방송 중이라 다음 방송은 나중에 만듦')
    svc = '구역공과' if sk is nk else service_for(sk)
    if not svc:
        return log('  예배를 알 수 없는 일정:', sk)
    title = title_for(svc, sk)
    up = [b for b in broadcasts('upcoming') if b['contentDetails'].get('boundStreamId') == sid]
    for b in up:
        log('  예정 방송:', b['id'], b['snippet']['title'], b['snippet'].get('scheduledStartTime', ''), b['status']['privacyStatus'])
    if up:
        b = min(up, key=lambda x: x['snippet'].get('scheduledStartTime', ''))
        if date_str(sk) in b['snippet']['title'] and svc_of_title(b['snippet']['title']) == svc:  # 이미 그 날짜·예배 제목이면 그대로 둠
            set_state('ok', '')
            log('  다음 방송 이미 준비됨:', b['snippet']['title'])
            if b['status']['privacyStatus'] != 'public':
                make_public(b['id'], b['snippet']['title'])
            p = os.path.join(ROOT, 'next.txt')
            if not (os.path.exists(p) and open(p, encoding='utf-8').readline().strip() == b['snippet']['title']):
                write_file('next.txt', b['snippet']['title'] + '\n' + f'moved: {last["snippet"]["title"]}\n')
            return
        if not svc_of_title(b['snippet']['title']):  # 직접 만든 제목이어도 알리고 그대로 진행(사용자 요청 2026-12-19)
            notice(f'예정 방송 제목이 정규 예배가 아니었음: {b["snippet"]["title"][:60]} → {title}로 바꿈')
        log('  예정 방송 제목 바꾸기:', b['snippet']['title'], '→', title)
        v = api('GET', f'/videos?part=snippet&id={b["id"]}')['items'][0]['snippet']
        sn = {'title': title, 'description': v.get('description', ''), 'categoryId': v['categoryId']}
        for k in ('tags', 'defaultLanguage'):
            if v.get(k):
                sn[k] = v[k]
        write('PUT', '/videos?part=snippet', {'id': b['id'], 'snippet': sn})
        vid = b['id']
        if b['status']['privacyStatus'] != 'public':
            make_public(vid, title)
    else:  # 정규 예배는 새로 만들지 않음: 장비가 쓰는 다음 방송이 생기면 다음 실행에서 제목만 바꿈
        set_state('retry', '장비 다음 방송(예정 방송)이 아직 안 생김')
        notice(f'예정 방송이 없어서 {title} 설정이 늦어짐 (생기면 이어서 진행)')
        return log('  예정 방송이 아직 없어서 다음 실행 때 다시 확인')
    jpg = rotation_thumb() if svc == '구역공과' else thumb_for(svc, done)  # 구역공과는 기본 썸네일을 차례로
    if jpg:
        set_thumb(vid, jpg)
    elif svc == '구역공과':
        log('  기본 썸네일이 없음 (예배자동화 폴더에 실시간 01.png 넣기)')
    else:
        log('  썸네일을 찾지 못함 (thumbs/ 폴더에 넣으면 그걸 씀)')
    if not DRY:  # 맥 알림용: 다음 방송 제목과 링크
        write_file('next.txt', title + '\n' + f'moved: {last["snippet"]["title"]}\n' + ('' if jpg else '(썸네일 없음)\n'))
        set_state('ok', '')


# ---------- 4. 조찬당회 ----------
def sunday_loc(day):
    """calendar.ics(전도협회 일정)에서 그 주일이 서울/부산인지. 앱의 calLoc과 같은 규칙."""
    p = os.path.join(ROOT, 'calendar.ics')
    if not os.path.exists(p):
        return ''
    s = open(p, encoding='utf-8').read().replace('\r\n ', '').replace('\r\n\t', '').replace('\r', '')
    d = day.strftime('%Y%m%d')
    hits = {'서울': 0, '부산': 0}
    for e in s.split('BEGIN:VEVENT')[1:]:
        def g(k):
            m = re.search(r'\n' + k + r'([^:\n]*):(.*)', e)
            return m.group(2).strip() if m else ''
        st, en = g('DTSTART'), g('DTEND')
        def to_day(v):
            if re.search(r'T\d{6}Z$', v):
                return (datetime.strptime(v, '%Y%m%dT%H%M%SZ') + timedelta(hours=9)).strftime('%Y%m%d')
            return v[:8]
        sd = to_day(st)
        ed = to_day(en) if en else sd
        all_day = 'T' not in st
        if not (sd == d or (sd <= d and (d < ed if all_day else d <= ed))):
            continue
        sm = g('SUMMARY')
        m = re.search(r'(서울|부산)\s*예배', sm)
        if m and all_day:
            return m.group(1)
        for k in hits:
            if k in sm:
                hits[k] += 1
    if hits['부산'] and not hits['서울']:
        return '부산'
    if hits['서울'] and not hits['부산']:
        return '서울'
    return ''


def write_file(name, text):
    p = os.path.join(ROOT, name)
    old = open(p, encoding='utf-8').read() if os.path.exists(p) else None
    if old != text:
        log(f'  {name} 갱신:', text.replace('\n', ' / '))
        open(p, 'w', encoding='utf-8').write(text)


def set_state(kind, why):
    if not DRY:
        write_file('state.txt', f'{kind}\n{why}\n')


def notice(msg):
    """맥 미리 알림으로 한 번 알릴 내용 (notice.txt가 바뀌면 맥이 알림)"""
    if not DRY:
        write_file('notice.txt', msg + '\n')


def write_link(text):
    p = os.path.join(ROOT, 'jochan.txt')
    old = open(p, encoding='utf-8').read() if os.path.exists(p) else None
    if old != text:
        log('  jochan.txt 갱신:', text.replace('\n', ' / '))
        open(p, 'w', encoding='utf-8').write(text)


def jochan(done):
    """다음 부산 주일 조찬당회를 미리 예약 (지난 조찬당회가 끝나면 바로 다음 것, 사용자 요청 2026-12-20)"""
    now = NOW.astimezone(KST)
    today = now.date()
    if any('조찬' in b['snippet']['title'] for b in broadcasts('active', 10, all=True)):
        return log('  조찬당회 방송 중이라 다음 예약은 끝난 뒤에')
    sun = today + timedelta(days=(6 - today.weekday()) % 7)
    done_all = broadcasts('completed', all=True)
    if sun == today and (now.hour >= 12 or any('조찬' in b['snippet']['title'] and date_str(today) in b['snippet']['title'] for b in done_all)):
        sun += timedelta(days=7)  # 오늘 조찬당회는 끝남
    for _ in range(12):
        if sunday_loc(sun) == '부산':
            break
        sun += timedelta(days=7)
    else:
        return write_link('앞으로 12주 안에 부산(임마누엘교회) 주일 일정이 없어서 조찬당회 예약이 없어요.\n')
    ds = date_str(sun)
    for b in broadcasts('upcoming', all=True):  # 같은 날짜 예약이 있으면 새로 만들지 않음
        if '조찬' in b['snippet']['title'] and ds in b['snippet']['title']:
            return write_link(f'{b["snippet"]["title"]}\nhttps://youtube.com/live/{b["id"]}\n')
    done = done + sorted(done_all, key=lambda b: b['snippet'].get('actualEndTime', ''), reverse=True)  # 기록에 없으면 다른 조찬당회를 본보기로
    prev = [b for b in done if '조찬' in b['snippet']['title'] and b['contentDetails'].get('boundStreamId')]
    if not prev:
        return log('  지난 조찬당회 방송을 못 찾아 예약하지 못함')
    last = prev[0]
    title = re.sub(r'\d{4}\.\s*\d{1,2}\.\s*\d{1,2}\.', ds, last['snippet']['title'], count=1)
    if title == last['snippet']['title'] and ds not in title:
        title = f'{ds} {title}'
    pt = parse_t(last['snippet'].get('scheduledStartTime') or last['snippet']['actualStartTime']).astimezone(KST)
    start = datetime(sun.year, sun.month, sun.day, pt.hour, pt.minute, tzinfo=KST)
    v = api('GET', f'/videos?part=snippet,status&id={last["id"]}')['items']
    v = v[0] if v else None
    cd = last['contentDetails']
    log('  조찬당회 예약 만들기:', title, start.strftime('%H:%M'))
    nb = write('POST', '/liveBroadcasts?part=snippet,status,contentDetails', {
        'snippet': {'title': title, 'description': (v or last)['snippet'].get('description', ''),
                    'scheduledStartTime': start.astimezone(timezone.utc).isoformat().replace('+00:00', 'Z')},
        'status': {'privacyStatus': JOCHAN_PRIVACY,
                   'selfDeclaredMadeForKids': bool(v and v['status'].get('madeForKids'))},
        'contentDetails': {'enableAutoStart': bool(cd.get('enableAutoStart')), 'enableAutoStop': bool(cd.get('enableAutoStop')),
                           'enableDvr': bool(cd.get('enableDvr')), 'latencyPreference': cd.get('latencyPreference', 'normal'),
                           'monitorStream': {'enableMonitorStream': False}}})
    vid = nb['id']
    write('POST', f'/liveBroadcasts/bind?id={vid}&part=id,contentDetails&streamId={cd["boundStreamId"]}')
    if v:
        sn = {'title': title, 'description': v['snippet'].get('description', ''), 'categoryId': v['snippet']['categoryId']}
        for k in ('tags', 'defaultLanguage'):
            if v['snippet'].get(k):
                sn[k] = v['snippet'][k]
        try:
            write('PUT', '/videos?part=snippet', {'id': vid, 'snippet': sn})
        except RuntimeError as e:
            log('  (카테고리/태그 복사 실패, 무시)', e)
    set_thumb(vid, open(os.path.join(ROOT, 'thumbs', 'jochan.jpg'), 'rb').read())
    if not DRY:
        write_link(f'{title}\nhttps://youtube.com/live/{vid}\n')
        with open(os.path.join(ROOT, 'jochan_ids.txt'), 'a', encoding='utf-8') as f:
            f.write(vid + '\n')


def reset_next(done):
    """(수동 실행용) 장비 예정 방송 제목·썸네일을 지난 정규 방송 것으로 되돌림. next.txt는 그대로."""
    last = [b for b in done if REGULAR_RE.search(b['snippet']['title']) and b['contentDetails'].get('boundStreamId')][0]
    sid, title = last['contentDetails']['boundStreamId'], last['snippet']['title']
    for b in broadcasts('upcoming'):
        if b['contentDetails'].get('boundStreamId') != sid:
            continue
        log('  되돌리기:', b['snippet']['title'], '→', title)
        v = api('GET', f'/videos?part=snippet&id={b["id"]}')['items'][0]['snippet']
        sn = {'title': title, 'description': v.get('description', ''), 'categoryId': v['categoryId']}
        for k in ('tags', 'defaultLanguage'):
            if v.get(k):
                sn[k] = v[k]
        write('PUT', '/videos?part=snippet', {'id': b['id'], 'snippet': sn})
        jpg = thumb_for(svc_of_title(title), done)
        if jpg:
            set_thumb(b['id'], jpg)


def main():
    if not os.environ.get('YT_REFRESH_TOKEN'):
        return log('비밀값(YT_REFRESH_TOKEN)이 아직 없어서 건너뜀. docs/automation-setup.md 참고')
    auth()
    done = sorted(broadcasts('completed'), key=lambda b: b['snippet'].get('actualEndTime', ''), reverse=True)
    if os.environ.get('RESET_NEXT') == '1':
        return reset_next(done)
    failed = False
    steps = [('끝난 방송 정리', finish_completed), ('다음 방송 준비', prepare_next), ('조찬당회', jochan)]
    for name, fn in steps:
        log(f'[{name}]')
        try:
            fn(done)
        except Exception as e:  # 한 단계가 실패해도 나머지는 계속
            failed = True
            log('  실패:', e)
            if name == '다음 방송 준비' and not DRY:
                set_state('error', str(e)[:150])
    sys.exit(1 if failed else 0)


if __name__ == '__main__':
    main()
