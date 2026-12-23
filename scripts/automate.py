#!/usr/bin/env python3
"""예배 라이브 자동화 (GitHub Actions에서 약 15분마다 실행). 2026-12-23 사용자 점검표로 확정한 일정.

시각은 모두 KST이고, 그 시각이 지난 뒤 첫 실행 때 한 번 함. 안 되면 실행할 때마다 다시 시도하고 1시간이 지나도 안 되면 한 번 알림.
알림은 푸시로 여기서 바로 보내고, 못 보낸 것만 alerts.txt에 적어 맥이 대신 보냄. (*) 표시는 앱의 "알림 설정"에서 끌 수 있고, 조찬당회 링크와 ⚠️ 경고는 항상 보냄.
1. 끝난 새벽기도 06:30, 수요예배 21:00, 금요기도회 22:30 → "새벽, 수요, 금요기도회" 재생목록 (성공 알림*)
2. 다음 방송 제목·썸네일 (장비가 만든 예정 방송만 바꿈, 새로 만들지 않음. 성공 알림*)
   - 수 06:30 수요예배, 금 06:30 금요기도회, 주일 06:30 구역공과: 직접 만든 예배 제목은 그대로 둠
   - 매일 23:00(금 제외) 다음 날 새벽기도: 직접 만든 제목도 덮어씀
3. 주일 생방송(구역공과·1부·2부)은 그날 모두 같은 "실시간" 썸네일
4. 주일 17:00 → 1부·2부 다시보기 제목, 썸네일, "주일 예배 다시보기" 재생목록 (성공 알림*)
5. 부산 주일 전날 토 22:00 → 조찬당회 예약 + 링크 알림, 당일 09:10 → 비공개 + "조찬당회 메시지" 재생목록 (성공 알림*)

결과 파일: next.txt·state.txt(앱 첫 화면), alerts.txt(푸시로 못 보내 맥이 보낼 알림), jochan.txt(맥 메모), auto_state.json(이미 한 일), monitor.json(앱 자동화 확인 화면)
필요한 비밀값: YT_CLIENT_ID, YT_CLIENT_SECRET, YT_REFRESH_TOKEN (교회 유튜브 계정으로 발급)
푸시용 비밀값: SWING_APP_ID, SWING_API_KEY, PUSH_APP_ID, PUSH_DEVICE_ID (받을 기기 1대). 없거나 OneSignal 키가 아니면 모든 알림을 맥이 보냄
DRY_RUN=1 이면 읽기만 하고 아무것도 바꾸지 않음.
"""
import glob, json, os, re, subprocess, sys, tempfile, unicodedata, urllib.parse, urllib.request, urllib.error, uuid
from datetime import date, datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))
API = 'https://www.googleapis.com/youtube/v3'
DRY = os.environ.get('DRY_RUN') == '1'
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WD = '월화수목금토일'  # datetime.weekday(): 월=0
REGULAR_PLAYLIST = os.environ.get('REGULAR_PLAYLIST', '새벽, 수요, 금요기도회')
JOCHAN_PLAYLIST = os.environ.get('JOCHAN_PLAYLIST', '조찬당회 메시지')
SUNDAY_PLAYLIST = os.environ.get('SUNDAY_PLAYLIST', '주일 예배 다시보기')
JOCHAN_PRIVACY = os.environ.get('JOCHAN_PRIVACY', 'unlisted')
REGULAR = ('주일 새벽기도', '새벽기도', '수요예배', '금요기도회')
PART1_RE = re.compile(r'구역공과|주일\s*1부')  # 구역공과 방송은 끊기지 않고 사용자가 제목을 주일 1부로 바꿈
PART2_RE = re.compile(r'주일\s*2부')  # 2부는 사용자가 제목을 바꾸고 직접 시작
MOVE_AT = {'새벽기도': (6, 30), '주일 새벽기도': (6, 30), '수요예배': (21, 0), '금요기도회': (22, 30)}
GRACE = timedelta(hours=1)  # 정한 시각에서 이만큼 지나도 안 되면 알림
IMG_DIR = '예배자동화'
NOW = datetime.now(timezone.utc)
TOKEN = None
STATE = {}
RESULTS = {}  # 이번 실행 결과: (날짜, 할 일 id) → [됐는지, 예외, 메모, 1시간 넘게 늦었는지]


class Pending(Exception):
    """아직 할 수 없음 (다음 실행 때 다시)"""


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


def playlists():
    tok = ''
    while True:
        d = api('GET', '/playlists?part=snippet&mine=true&maxResults=50' + (f'&pageToken={tok}' if tok else ''))
        yield from d.get('items', [])
        tok = d.get('nextPageToken')
        if not tok:
            return


def find_playlist(name):
    want = re.sub(r'[\s,]', '', name)
    for p in playlists():
        if re.sub(r'[\s,]', '', p['snippet']['title']) == want:
            return p['id']
    raise RuntimeError(f'재생목록 "{name}"을 찾지 못했어요.')


def add_to_playlist(pid, vid, title):
    """새로 넣었으면 True. 확인이 실패하면(가끔 404) 예외 → 중복을 막으려고 다음 실행 때 다시 시도"""
    if api('GET', f'/playlistItems?part=id&playlistId={pid}&videoId={vid}').get('items'):
        return False
    log('  재생목록에 추가:', title)
    write('POST', '/playlistItems?part=snippet', {'snippet': {'playlistId': pid, 'resourceId': {'kind': 'youtube#video', 'videoId': vid}}})
    return True


def set_privacy(vid, title, privacy):
    v = api('GET', f'/videos?part=status&id={vid}')['items'][0]['status']
    log(f'  공개 범위를 {privacy}로:', title)
    write('PUT', '/videos?part=status', {'id': vid, 'status': {
        'privacyStatus': privacy, 'embeddable': v.get('embeddable', True), 'license': v.get('license', 'youtube'),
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


# ---------- 공통 ----------
def broadcasts(status, n=50):
    return api('GET', f'/liveBroadcasts?part=snippet,status,contentDetails&broadcastStatus={status}&broadcastType=all&maxResults={n}').get('items', [])


def title_of(b):
    return b['snippet']['title']


def sid_of(b):
    return b['contentDetails'].get('boundStreamId')


def ended(b):
    return parse_t(b['snippet'].get('actualEndTime'))


def day_of(b):
    """방송을 시작한 날(KST)"""
    t = parse_t(b['snippet'].get('actualStartTime')) or ended(b)
    return t.astimezone(KST).date()


def at(d, h, m=0):
    return datetime(d.year, d.month, d.day, h, m, tzinfo=KST)


def date_str(d):  # 2026. 12. 17.
    return f'{d.year}. {d.month}. {d.day}.'


def jochan_ids():
    """자동화가 만든 조찬당회 방송 id"""
    p = os.path.join(ROOT, 'jochan_ids.txt')
    return set(open(p, encoding='utf-8').read().split()) if os.path.exists(p) else set()


def mine(b):
    """일부 공개 방송은 사용자가 따로 만든 것이라 건드리지 않음 (자동화가 만든 조찬당회만 예외)"""
    return b['status']['privacyStatus'] != 'unlisted' or b['id'] in jochan_ids()


def regular_of(t):
    return next((s for s in REGULAR if t.rstrip().endswith(s)), None)


def regular_sid(done):
    """정규 예배가 쓰는 스트림 키 (가장 최근에 끝난 새벽·수요·금요 방송 기준)"""
    for b in done:
        if mine(b) and regular_of(title_of(b)) and sid_of(b):
            return sid_of(b)
    raise Pending('지난 정규 방송을 찾지 못함')


def rename(vid, title):
    v = api('GET', f'/videos?part=snippet&id={vid}')['items'][0]['snippet']
    if v['title'] == title:
        return
    log('  제목 바꾸기:', v['title'], '→', title)
    sn = {'title': title, 'description': v.get('description', ''), 'categoryId': v['categoryId']}
    for k in ('tags', 'defaultLanguage'):
        if v.get(k):
            sn[k] = v[k]
    write('PUT', '/videos?part=snippet', {'id': vid, 'snippet': sn})


# ---------- 썸네일 ----------
def images(name, year):
    """예배자동화 폴더의 "2027 <이름> 01.png" 들을 번호 순서로. 그 해 그림이 없으면 그 전 해 것, 연도 없는 파일은 2026년 것"""
    found = {}
    for p in glob.glob(os.path.join(ROOT, IMG_DIR, '*')):
        m = re.fullmatch(r'(?:(\d{4}) )?(.+?)(?: (\d+))?\.(?:png|jpe?g)', unicodedata.normalize('NFC', os.path.basename(p)), re.I)
        if m and m.group(2) == name and int(m.group(1) or 2026) <= year:
            found.setdefault(int(m.group(1) or 2026), []).append((int(m.group(3) or 0), p))
    return [p for _, p in sorted(found[max(found)])] if found else []


def weekly_image(name, d):
    """주일마다 차례로 (2027-01-03 주일이 첫 번째)"""
    fs = images(name, d.year)
    return fs[(d - date(2027, 1, 3)).days // 7 % len(fs)] if fs else None


def put_thumb(vid, path):
    """같은 방송에 같은 그림은 한 번만 올림"""
    key = unicodedata.normalize('NFC', os.path.basename(path))
    if STATE['thumbs'].get(vid) == key:
        return
    log('  썸네일:', key)
    set_thumb(vid, shrink(path))
    STATE['thumbs'][vid] = key


def service_thumb(vid, svc, d, done):
    if svc == '구역공과':
        p = weekly_image('실시간', d)
    else:
        p = next(iter(images({'새벽기도': '새벽기도회', '주일 새벽기도': '새벽기도회'}.get(svc, svc), d.year)), None)
    if p:
        return put_thumb(vid, p)
    base = svc.replace('주일 ', '')
    if STATE['thumbs'].get(vid) == '지난 ' + base:
        return
    # 폴더에 그림이 없으면 같은 예배의 지난 방송 썸네일을 다시 씀
    for b in done:
        if (regular_of(title_of(b)) or '').replace('주일 ', '') == base:
            th = b['snippet'].get('thumbnails', {})
            k = next((k for k in ('maxres', 'standard', 'high') if k in th), None)
            if k:
                set_thumb(vid, http('GET', th[k]['url'], raw=True))
                STATE['thumbs'][vid] = '지난 ' + base
                return
    raise Pending(f'{svc} 썸네일 이미지가 없음')


# ---------- 알림 ----------
def muted(kind):
    """앱의 "알림 설정"에서 끈 알림인지. 앱이 비공개 재생목록 설명에 "notify-off=setup,move"처럼 적어 둠. 못 읽으면 켜진 것으로 봄"""
    try:
        for p in playlists():
            m = re.search(r'^notify-off=([\w,]*)', p['snippet'].get('description', ''), re.M)
            if m:
                return kind in m.group(1).split(',')
    except Exception as e:
        log('  알림 설정을 읽지 못함:', str(e)[:200])
    return False


def event(key, title, body='', kind=None):
    """한 번 보내는 알림. kind(setup / move / replay)가 있으면 앱에서 끌 수 있음"""
    if key in STATE['events']:
        return
    if kind and muted(kind):
        return log('  꺼 둔 알림이라 보내지 않음:', title)
    STATE['events'].setdefault(key, {'t': NOW.isoformat(), 'title': title, 'body': body})


def attempt(key, due, label, fn, task=None):
    """fn을 해 보고, due에서 1시간이 지나도 안 되면 알림. 되면 그 알림을 거둠. task=(날짜, 할 일 id)는 확인 화면용"""
    log(f'[{label}]')
    try:
        fn()
    except Exception as e:
        why = str(e)[:200]
        log('  아직 안 됨:' if isinstance(e, Pending) else '  실패:', why)
        if NOW >= due + GRACE:
            STATE['problems'].setdefault(key, {'t': NOW.isoformat(), 'title': f'⚠️ {label} 안 됨'})['body'] = f'이유: {why}'
        if task:
            RESULTS[task] = [False, e, '', NOW >= due + GRACE]
        return False
    STATE['problems'].pop(key, None)
    if task:
        RESULTS.setdefault(task, [True, None, '', False])  # 같은 일에 방송이 둘이면 하나라도 안 된 쪽을 남김
    return True


# ---------- 1. 정규 예배 재생목록 ----------
def move_regular(done, live):
    pl = []

    def move(b, svc):
        pl[:] = pl or [find_playlist(REGULAR_PLAYLIST)]
        if add_to_playlist(pl[0], b['id'], title_of(b)):
            event('moved-' + b['id'], f'{svc} 재생목록 이동 완료', kind='move')
    for b in done:
        svc, end = regular_of(title_of(b)), ended(b)
        if not svc or not mine(b) or not end or NOW - end > timedelta(days=3):
            continue
        due = max(end, at(end.astimezone(KST).date(), *MOVE_AT[svc]))
        if NOW >= due:
            attempt('move-' + b['id'], due, f'{svc} 재생목록 이동', lambda: move(b, svc), (day_of(b), 'move' if '새벽' in svc else 'move-evening'))
    for b in live:
        svc = regular_of(title_of(b))
        if svc and mine(b):
            due = at(day_of(b), *MOVE_AT[svc])

            def wait():
                raise Pending('방송이 아직 끝나지 않음')
            if NOW >= due:
                attempt('move-' + b['id'], due, f'{svc} 재생목록 이동', wait, (day_of(b), 'move' if '새벽' in svc else 'move-evening'))


# ---------- 2. 다음 방송 제목·썸네일 ----------
def slots(today):
    """(설정 시각, 끝, 예배, 방송 날짜, 직접 만든 제목도 덮어쓸지)"""
    out = []
    for i in range(-1, 4):
        d = today + timedelta(days=i)
        if d.weekday() != 4:  # 금요일 밤은 없음 (토요일은 새벽기도 없음)
            n = d + timedelta(days=1)
            out.append((at(d, 23), at(n, 5, 10), '주일 새벽기도' if n.weekday() == 6 else '새벽기도', n, True))
        day = {2: ('수요예배', (19, 30)), 4: ('금요기도회', (20, 0)), 6: ('구역공과', (10, 0))}.get(d.weekday())
        if day:
            out.append((at(d, 6, 30), at(d, *day[1]), day[0], d, False))
    return sorted(out)


def title_for(svc, d):
    if svc == '구역공과':
        loc = sunday_loc(d)
        if not loc:
            raise Pending('전도협회 달력에서 서울·부산을 알 수 없음')
        return f'[4K LIVE] {date_str(d)} 임마누엘교회({loc}) - 구역공과'
    if svc == '새벽기도':
        return f'{date_str(d)} ({WD[d.weekday()]}) {svc}'
    return f'{date_str(d)} {svc}'


def set_next(slot, done, live, up):
    due, _, svc, d, overwrite = slot
    key, title, sid = f'{d}-{svc}', title_for(svc, d), regular_sid(done)
    now_live = [b for b in live if sid_of(b) == sid]
    if now_live:
        if key in STATE['slots'] or title_of(now_live[0]) == title:
            return title_of(now_live[0])
        raise Pending('방송 중이라 기다림: ' + title_of(now_live[0])[:60])
    limit = at(d, 5, 10) + GRACE if overwrite else at(d, 23)
    same = [b for b in up if sid_of(b) == sid]
    for b in up:
        if b not in same or not mine(b):
            log('  건너뜀:', title_of(b), b['status']['privacyStatus'], '' if b in same else '(다른 스트림 키)')
    ok = [b for b in same if mine(b) and (not b['snippet'].get('scheduledStartTime') or parse_t(b['snippet']['scheduledStartTime']) <= limit)]
    if not ok:
        if key in STATE['slots']:
            return title  # 이미 설정했고 방송까지 끝남
        why = '예정 방송이 없어요. 확인해 주세요.'
        if up:
            why += ' (건너뛴 예정 방송: ' + ', '.join(f'{title_of(b)[:40]} {"일부 공개" if b["status"]["privacyStatus"] == "unlisted" else "다른 스트림 키 또는 나중 일정"}' for b in up[:3]) + ')'
        raise Pending(why)
    # 제목이 이미 맞는 것 → 장비가 만든 것(예약 시각 없음) → 가장 최근 예약
    ok.sort(key=lambda b: b['snippet'].get('scheduledStartTime') or '9', reverse=True)
    b = next((b for b in ok if title_of(b) == title), ok[0])
    if STATE['slots'].get(key) == b['id']:  # 한 번 설정한 뒤에 사용자가 바꾼 것은 그대로 둠
        return title_of(b)
    old = title_of(b)
    dated = re.findall(r'(\d{4})\.\s*(\d+)\.\s*(\d+)\.', old)
    stale = dated and (str(d.year), str(d.month), str(d.day)) not in dated  # 지난 방송 제목이 남아 있는 것
    if not overwrite and old != title and not regular_of(old) and not stale:
        log('  직접 만든 제목이라 그대로 둠:', old)
        return old
    if old != title:
        rename(b['id'], title)
        b['snippet']['title'] = title
    if b['status']['privacyStatus'] != 'public':
        set_privacy(b['id'], title, 'public')
    service_thumb(b['id'], svc, d, done)
    STATE['slots'][key] = b['id']
    event('set-' + key, f'{WD[d.weekday()] + "요일 " if svc == "새벽기도" else ""}{svc} 제목·썸네일 설정 완료', title, 'setup')
    return title


def prepare_next(done, live, up):
    now = NOW.astimezone(KST)
    all_slots = slots(now.date())
    plain = lambda s: title_for(s[2], s[3]) if s[2] != '구역공과' else f'{date_str(s[3])} 구역공과'
    cur = [s for s in all_slots if s[0] <= NOW < s[1]]
    if cur:
        s, got = cur[-1], []
        task = (s[0].date(), 'next' if s[4] else 'service')
        if attempt(f'next-{s[3]}-{s[2]}', s[0], f'{date_str(s[3])} {s[2]} 제목·썸네일 설정', lambda: got.append(set_next(s, done, live, up)), task):
            if got[0] != title_for(s[2], s[3]):
                RESULTS[task][2] = '직접 만든 제목은 그대로 두었어요'
            return show(got[0], 'ok', '')
        return show(plain(s), 'waiting', '다음 방송은 준비되는 대로 설정')
    s = next(s for s in all_slots if s[0] > NOW)
    gap = (s[0].date() - now.date()).days
    when = ('오늘', '내일')[gap] if gap < 2 else WD[s[0].weekday()] + '요일'
    show(plain(s), 'waiting', f'다음 방송은 {when} {s[0]:%H:%M}에 설정')


def show(title, kind, why):
    """앱 첫 화면의 자동 설정 상태"""
    write_file('next.txt', title + '\n')
    write_file('state.txt', f'{kind}\n{why}\n')


# ---------- 3, 4. 주일 ----------
def sunday_live_thumb(live, up, done):
    today = NOW.astimezone(KST).date()
    p = weekly_image('실시간', today)
    if not p:
        raise Pending('실시간 썸네일 이미지가 없음')
    for b in live + up:
        t = title_of(b)
        if mine(b) and '다시보기' not in t and (PART1_RE.search(t) or PART2_RE.search(t)) and (b in live or sid_of(b) == regular_sid(done)):
            put_thumb(b['id'], p)


def sunday_replay(done, live):
    pl, seen = [], {}

    def finish(b, d, part):
        name = '구역공과, 주일 1부 다시보기' if part == 1 else '주일 2부 다시보기'
        rename(b['id'], f'{date_str(d)} {name}')
        pl[:] = pl or [find_playlist(SUNDAY_PLAYLIST)]
        if add_to_playlist(pl[0], b['id'], name):
            event('moved-' + b['id'], f'주일 {part}부 다시보기 재생목록 이동 완료', kind='replay')
        if NOW - ended(b) < timedelta(days=2):  # 지난주 영상의 썸네일은 그대로 둠
            p = weekly_image('구역-1부 다시보기' if part == 1 else '2부 다시보기', d)
            if not p:
                raise Pending(f'{name} 썸네일 이미지가 없음')
            put_thumb(b['id'], p)

    def twice():
        raise Pending('같은 제목의 방송이 두 개라 2부인지 알 수 없음. 제목에 "주일 2부"를 넣어 주세요')
    for b in sorted((b for b in done if ended(b)), key=ended):
        t = title_of(b)
        part = 2 if PART2_RE.search(t) else 1 if PART1_RE.search(t) else 0
        if not part or not mine(b) or NOW - ended(b) > timedelta(days=8):
            continue
        d = day_of(b)
        start = parse_t(b['snippet'].get('actualStartTime'))
        if d.weekday() != 6 or NOW < at(d, 17) or (start and ended(b) - start < timedelta(minutes=30)):  # 짧은 시험 방송은 뺌
            continue
        again = (d, part) in seen
        seen[d, part] = 1
        attempt('replay-' + b['id'], at(d, 17), f'주일 {part}부 다시보기 정리', twice if again else lambda: finish(b, d, part), (d, 'replay-2' if again else f'replay-{part}'))
    for b in live:
        d = day_of(b)

        def wait():
            raise Pending('방송이 아직 끝나지 않음')
        if mine(b) and d.weekday() == 6 and NOW >= at(d, 17) and (PART1_RE.search(title_of(b)) or PART2_RE.search(title_of(b))):
            attempt('replay-' + b['id'], at(d, 17), '주일 다시보기 정리', wait, (d, 'replay-2' if PART2_RE.search(title_of(b)) else 'replay-1'))


# ---------- 5. 조찬당회 ----------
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
        log(f'  {name} 갱신:', text.replace('\n', ' / ')[:300])
        if DRY:
            return
        open(p, 'w', encoding='utf-8').write(text)


def is_jochan_on(b, d):
    t = title_of(b)
    return '조찬' in t and re.search(rf'{d.year}\s*[.년]\s*{d.month}\s*[.월]\s*{d.day}\s*[.일]', t)


def book_jochan(sun, done, live, up):
    """예약은 날짜마다 한 번만. 만든 뒤에 사용자가 지우거나 제목을 바꿔도 다시 만들지 않음"""
    title, key = f'{date_str(sun)} 조찬당회', str(sun)
    if key in STATE['jochan']:
        return
    old = next((b for b in live + up + done if is_jochan_on(b, sun)), None)
    if old:
        vid = old['id']
        log('  같은 날짜 예약이 이미 있음:', title_of(old))
        if vid in jochan_ids() and old in up:
            rename(vid, title)
    else:
        reg = regular_sid(done)  # 조찬당회는 전용 스트림 키. 정규 예배 키와 같은 방송은 본보기로 쓰지 않음
        prev = [b for b in done if '조찬' in title_of(b) and sid_of(b) and sid_of(b) != reg]
        if not prev:
            raise Pending('조찬당회 전용 스트림 키를 쓴 지난 방송을 찾지 못함')
        last = prev[0]
        cd = last['contentDetails']
        pt = parse_t(last['snippet'].get('scheduledStartTime') or last['snippet']['actualStartTime']).astimezone(KST)
        log('  조찬당회 예약 만들기:', title, pt.strftime('%H:%M'))
        nb = write('POST', '/liveBroadcasts?part=snippet,status,contentDetails', {
            'snippet': {'title': title, 'description': last['snippet'].get('description', ''),
                        'scheduledStartTime': at(sun, pt.hour, pt.minute).astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')},
            'status': {'privacyStatus': JOCHAN_PRIVACY, 'selfDeclaredMadeForKids': False},
            'contentDetails': {'enableAutoStart': bool(cd.get('enableAutoStart')), 'enableAutoStop': bool(cd.get('enableAutoStop')),
                               'enableDvr': bool(cd.get('enableDvr')), 'latencyPreference': cd.get('latencyPreference', 'normal'),
                               'monitorStream': {'enableMonitorStream': False}}})
        vid = nb['id']
        STATE['jochan'][key] = vid  # 아래가 실패해도 두 번 만들지 않게 먼저 기록
        if not DRY:
            with open(os.path.join(ROOT, 'jochan_ids.txt'), 'a', encoding='utf-8') as f:
                f.write(vid + '\n')
        write('POST', f'/liveBroadcasts/bind?id={vid}&part=id,contentDetails&streamId={cd["boundStreamId"]}')
    STATE['jochan'][key] = vid
    link = f'https://youtube.com/live/{vid}'
    write_file('jochan.txt', f'{title}\n{link}\n')
    event('jochan-' + key, '조찬당회 링크 카톡 예약 (07:10)', f'{title}\n{link}')


def jochan_thumb(sun):
    p = next(iter(images('조찬당회', sun.year)), os.path.join(ROOT, 'thumbs', 'jochan.jpg'))
    put_thumb(STATE['jochan'][str(sun)], p)


def jochan(done, live, up):
    now = NOW.astimezone(KST)
    sun = now.date() + timedelta(days=(6 - now.weekday()) % 7)
    due = at(sun - timedelta(days=1), 22)
    if due <= NOW < at(sun, 8) and sunday_loc(sun) == '부산':
        if attempt(f'jochan-{sun}', due, f'{date_str(sun)} 조찬당회 예약', lambda: book_jochan(sun, done, live, up), (due.date(), 'jochan-book')):
            attempt(f'jochan-thumb-{sun}', due, f'{date_str(sun)} 조찬당회 썸네일', lambda: jochan_thumb(sun), (due.date(), 'jochan-thumb'))
    ids = jochan_ids()

    def finish(b):
        if b['status']['privacyStatus'] != 'private':
            set_privacy(b['id'], title_of(b), 'private')
        if add_to_playlist(find_playlist(JOCHAN_PLAYLIST), b['id'], title_of(b)):
            event('moved-' + b['id'], '조찬당회 재생목록 이동 완료', kind='replay')

    def wait():
        raise Pending('방송이 아직 끝나지 않음')
    for b in done + live:
        if b['id'] not in ids or not b['snippet'].get('actualStartTime') or (ended(b) and NOW - ended(b) > timedelta(days=3)):
            continue
        due = at(day_of(b), 9, 10)
        if NOW >= due:
            attempt('jochan-end-' + b['id'], due, '조찬당회 비공개·재생목록 정리', (lambda: finish(b)) if ended(b) else wait, (day_of(b), 'jochan-end'))


def reset_next(done, up):
    """(수동 실행용) 장비 예정 방송 제목·썸네일을 지난 정규 방송 것으로 되돌림"""
    sid = regular_sid(done)
    last = next(b for b in done if mine(b) and regular_of(title_of(b)) and sid_of(b) == sid)
    for b in up:
        if sid_of(b) == sid and mine(b):
            rename(b['id'], title_of(last))
            STATE['thumbs'].pop(b['id'], None)
            service_thumb(b['id'], regular_of(title_of(last)), day_of(last), done)


# ---------- 확인 화면 (monitor.json) ----------
# 누구나 볼 수 있는 파일이라 방송 id, 링크, 사용자가 만든 방송 제목, 오류 원문은 넣지 않음
MONITOR_DAYS = 14


def plan(d):
    """그날 할 일: {id: (시각, 이름)}"""
    w, sat, sun = d.weekday(), d.weekday() == 5, d.weekday() == 6
    out = {}
    svc = {2: '수요예배', 4: '금요기도회'}.get(w)
    if not sat:
        out['move'] = ('06:30', '새벽기도 재생목록 이동')
    if svc or sun:
        out['service'] = ('06:30', f'{svc or "구역공과"} 제목·썸네일 설정')
    if svc:
        out['move-evening'] = ('%02d:%02d' % MOVE_AT[svc], f'{svc} 재생목록 이동')
    if sun:
        out['live-thumb'] = ('06:30', '주일 생방송 썸네일')
        if sunday_loc(d) == '부산':
            out['jochan-end'] = ('09:10', '조찬당회 비공개·재생목록 정리')
        out['replay-1'] = ('17:00', '주일 1부 다시보기 정리')
        out['replay-2'] = ('17:00', '주일 2부 다시보기 정리')
    if sat and sunday_loc(d + timedelta(days=1)) == '부산':
        out['jochan-book'] = ('22:00', '조찬당회 예약·링크 알림')
        out['jochan-thumb'] = ('22:00', '조찬당회 썸네일')
    if w != 4:
        out['next'] = ('23:00', '다음 날 새벽기도 제목·썸네일 설정')
    return out


def public_why(e):
    """공개해도 되는 이유만 남김 (방송 제목과 API 응답은 뺌)"""
    s = str(e)
    if isinstance(e, Pending):
        return re.split(r': | \(건너뛴', s)[0]
    m = re.search(r' → (\d{3}): ', s)
    if m:
        return f'유튜브가 요청을 거절했어요 (오류 {m.group(1)})'
    if isinstance(e, urllib.error.HTTPError):
        return f'유튜브 로그인 키를 확인해 주세요 (오류 {e.code})'
    if isinstance(e, OSError):
        return '인터넷 연결에 실패했어요'
    if s.startswith(('재생목록 "', '썸네일이 2MB')):
        return s
    return '예상하지 못한 오류예요. 실행 기록을 확인해 주세요'


def save_monitor(ok):
    """날마다 할 일과 결과를 모아 둠. s: wait(예정) / retry(다시 시도 중) / fail / done / none(해당 방송이 없음)"""
    p = os.path.join(ROOT, 'monitor.json')
    first = not os.path.exists(p)
    days = {} if first else json.load(open(p, encoding='utf-8'))['days']
    now = NOW.astimezone(KST)
    today, stamp = now.date(), now.strftime('%Y-%m-%dT%H:%M')
    for d in (today, today + timedelta(days=1)):
        old = days.get(str(d), {})
        new = {i: {**old.get(i, {'s': 'wait'}), 'at': a, 'label': l} for i, (a, l) in plan(d).items()}
        days[str(d)] = {**{i: v for i, v in old.items() if v['s'] != 'wait'}, **new}  # 달력이 바뀌어 없어진 예정은 뺌
    for (d, i), (good, e, note, late) in RESULTS.items():
        v = days.get(str(d), {}).get(i)
        if v is None:
            continue
        if good:
            if v['s'] != 'done':
                v.update(s='done', t='' if first else stamp)  # 화면이 생기기 전에 한 일은 시각을 모름
                if note:
                    v['note'] = note
                if not v.get('failed'):
                    v.pop('why', None)
        elif v['s'] != 'done' or isinstance(e, Pending):  # 이미 끝낸 일을 다시 확인하다 난 일시 오류는 무시
            v.update(s='fail' if late else 'retry', why=public_why(e))
            v.pop('t', None)
            if late:
                v.setdefault('failed', stamp)
    if ok:
        for d, items in days.items():
            for v in items.values():
                if v['s'] == 'wait' and NOW >= at(date.fromisoformat(d), *map(int, v['at'].split(':'))) + GRACE:
                    v['s'] = 'none'
        for v in (items['login'] for items in days.values() if 'login' in items):
            if v['s'] == 'fail':
                v.update(s='done', t=stamp)
    elif NOW - datetime.fromisoformat(STATE['failed_since']) >= GRACE and not any(
            items.get('login', {}).get('s') == 'fail' for items in days.values()):
        since = datetime.fromisoformat(STATE['failed_since']).astimezone(KST)
        days[str(today)]['login'] = {'s': 'fail', 'at': since.strftime('%H:%M'), 'label': '유튜브 연결',
                                     'why': '유튜브에 연결하지 못했어요. 실행 기록을 확인해 주세요', 'failed': stamp}
    keep = str(today - timedelta(days=MONITOR_DAYS - 1))
    days = {d: days[d] for d in sorted(days) if d >= keep}
    write_file('monitor.json', json.dumps({'days': days}, ensure_ascii=False, indent=1, sort_keys=True) + '\n')


# ---------- 푸시 ----------
# swing2app 앱의 푸시는 OneSignal로 나가는 것으로 보임 (push=check로 확인). 회원 로그인이 없어도 기기 번호(subscription id) 하나를 지정해 보낼 수 있음.
# 문서: https://documentation.onesignal.com/reference/push-notification
# 레포와 로그가 공개라서 키, 기기 번호, 응답 원문, 회원 이름은 로그에 남기지 않음
ONESIGNAL = 'https://api.onesignal.com'
APP_URL = 'https://rutcvision-byte.github.io/youtube-live-title/'
UUID_RE = re.compile(r'[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}', re.I)


def secret(name):
    return os.environ.get(name, '').strip()


def onesignal_key():
    """OneSignal 키일 때만 돌려줌. swing2app 키를 다른 회사(OneSignal)로 보내지 않게 앞부분으로 구분"""
    return secret('SWING_API_KEY') if secret('SWING_API_KEY').startswith('os_v2_app_') else None


def push_ids():
    """앱 번호와 받을 기기 번호 하나. 둘 다 UUID 하나가 아니면 멈춤 (전체나 여러 대로 갈 수 없게)"""
    ids = secret('PUSH_APP_ID'), secret('PUSH_DEVICE_ID')
    for name, v in zip(('PUSH_APP_ID', 'PUSH_DEVICE_ID'), ids):
        if not UUID_RE.fullmatch(v):
            raise RuntimeError(f'{name}가 비어 있거나 번호 하나의 모양이 아님')
    return ids


def push_http(url, data=None, headers=None):
    """(상태 코드, 응답). 오류 글에 번호가 섞일 수 있어 원문은 밖으로 내보내지 않음"""
    req = urllib.request.Request(url, data=data, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            code, raw = r.status, r.read()
    except urllib.error.HTTPError as e:
        code, raw = e.code, b''
    try:
        d = json.loads(raw)
    except ValueError:
        d = None
    return code, d if isinstance(d, dict) else {}


def send_push(title, body, key):
    """기기 1대에 보냄. key가 같으면 OneSignal이 두 번 보내지 않으므로 연결이 끊긴 때는 한 번 더 시도"""
    app, device = push_ids()
    link = re.search(r'https://\S+', body)
    text = ' '.join(body.split())[:200] or '방송 자동화 알림'
    data = json.dumps({'app_id': app, 'include_subscription_ids': [device], 'target_channel': 'push',
                       'headings': {'en': title}, 'contents': {'en': text}, 'url': link.group() if link else APP_URL,
                       'idempotency_key': str(uuid.uuid5(uuid.NAMESPACE_URL, APP_URL + key))}).encode()
    head = {'Authorization': 'Key ' + onesignal_key(), 'Content-Type': 'application/json'}
    for last in (False, True):
        try:
            code, d = push_http(ONESIGNAL + '/notifications?c=push', data, head)
        except OSError as e:
            if last:
                raise RuntimeError(f'연결 안 됨 ({type(e).__name__})') from None
            continue
        if code < 500 or last:
            break
    if code != 200:
        raise RuntimeError(f'OneSignal 응답 {code}')
    if not d.get('id') or d.get('errors'):
        raise RuntimeError('OneSignal이 이 기기로 보내지 못함 (앱을 지웠거나 알림이 꺼져 있을 수 있음)')


def push_alerts():
    """이번 실행에서 새로 생긴 알림을 푸시로 보냄. 보낸 것은 alerts.txt에서 빠져 맥이 또 보내지 않음.
    못 보내면 맥에 맡김 (갔는데 응답만 못 받은 때는 맥 알림도 올 수 있음)"""
    if DRY or not onesignal_key():
        return
    for k in ('events', 'problems'):
        for i, v in STATE[k].items():
            if v['t'] != NOW.isoformat() or v.get('pushed'):
                continue
            try:
                send_push(v['title'], v['body'], i if k == 'events' else f'{i} {v["t"]}')
                v['pushed'] = True
                log('푸시 보냄:', v['title'])
            except Exception as e:
                log('푸시 못 보냄, 맥이 대신 보냄:', v['title'], '-', str(e)[:200])


def push_check():
    """아무것도 보내지 않고 비밀값이 맞는지만 확인"""
    app, device = push_ids()
    log('앱 번호와 기기 번호의 모양: 맞음')
    log('받은 app_id와 기기 상세정보의 app_id:', '같음' if secret('SWING_APP_ID').lower() == app.lower() else '다름')
    if onesignal_key():
        log('키 종류: OneSignal')
        code, _ = push_http(f'{ONESIGNAL}/apps/{app}/subscriptions/{device}/user/identity', headers={'Authorization': 'Key ' + onesignal_key()})
        if code == 200:
            return log('확인됨: 이 키로 이 기기를 찾음. 푸시를 보낼 수 있음')
        raise RuntimeError({400: '기기 번호나 앱 번호가 맞지 않음', 401: '키가 맞지 않음', 403: '키가 이 앱의 것이 아님',
                            404: '이 기기를 찾지 못함'}.get(code, 'OneSignal 확인 실패') + f' ({code})')
    log('키 종류: OneSignal 키가 아님 (os_v2_app_으로 시작하지 않음)')
    form = {'app_id': secret('SWING_APP_ID'), 'app_api_key': secret('SWING_API_KEY'), 'page': 1, 'pageSize': 1000}
    code, d = push_http('https://www.swing2app.com/swapi/get-user_list', urllib.parse.urlencode(form).encode())
    ok = str(d.get('result')).lower() in ('true', '1')
    log('swing2app 키로 회원 목록 읽기:', '됨' if ok else f'안 됨 ({code})')
    if ok:
        users = d.get('list') or []
        log('첫 1000명 안에 이 기기 번호가 회원으로 있는지:', '있음' if any(device in (u.get('userStringId'), str(u.get('userId'))) for u in users) else '없음')
    raise RuntimeError('이 키로는 기기 1대에 보내는 방법이 확인되지 않아 푸시를 보내지 않음. 알림은 맥이 보냄')


def swing_once():
    """기기 번호를 swing2app API의 받을 사람 칸에 넣어 딱 1건 보내 보는 시험. 재시도 없음, 다시 실행(re-run)도 막음"""
    if DRY or os.environ.get('GITHUB_RUN_ATTEMPT', '1') != '1':
        raise RuntimeError('다시 실행이거나 읽기 전용이라 보내지 않음')
    _, device = push_ids()  # 비었거나 -1이거나 쉼표가 있으면 여기서 멈춤
    form = {'app_id': secret('SWING_APP_ID'), 'app_api_key': secret('SWING_API_KEY'), 'send_target_list': device,
            'send_type': 'push', 'message_title': '알림 시험', 'message_content': '알림 시험이에요.'}
    try:
        code, d = push_http('https://www.swing2app.com/swapi/push_api_send_message', urllib.parse.urlencode(form).encode())
    except OSError as e:
        raise RuntimeError(f'보냈는지 알 수 없음, 다시 보내지 않음 ({type(e).__name__})') from None
    n = d.get('userCount')
    log(f'swing2app 응답 {code}, result:', str(d.get('result')).lower() in ('true', '1'), '/ userCount:', n if isinstance(n, int) else '없음')


def push_tool(mode):
    """Actions에서 직접 실행. check: 보내지 않고 확인만, test: 확인한 뒤 시험 푸시 1건, swing: swing2app API 시험 1건"""
    if mode == 'swing':
        return swing_once()
    if mode not in ('check', 'test'):
        raise RuntimeError('push에는 check, test, swing만 쓸 수 있음')
    push_check()
    if mode == 'test':
        send_push('방송 알림 시험', '맥이 꺼져 있어도 이 알림이 와요.', 'test ' + NOW.isoformat())
        log('시험 푸시 보냄')


# ---------- 실행 ----------
def load_state():
    p = os.path.join(ROOT, 'auto_state.json')
    STATE.clear()
    STATE.update(json.load(open(p, encoding='utf-8')) if os.path.exists(p) else {})
    for k in ('slots', 'thumbs', 'jochan', 'events', 'problems'):
        STATE.setdefault(k, {})


def save_state():
    """alerts.txt: 한 줄에 "id<탭>제목<탭>내용". 푸시로 이미 보낸 것은 뺌. 맥은 처음 보는 id만 알리고, 사라진 w- 알림(풀린 문제)은 지움"""
    for k in ('events', 'problems'):
        STATE[k] = {i: v for i, v in STATE[k].items() if NOW - datetime.fromisoformat(v['t']) < timedelta(days=1)}
    for k in ('slots', 'thumbs', 'jochan'):
        STATE[k] = dict(list(STATE[k].items())[-60:])
    rows = [(i, v) for i, v in STATE['events'].items()] + [('w-' + i, v) for i, v in STATE['problems'].items()]
    clean = lambda s: s.replace('\t', ' ').replace('\\', '/').replace('\n', '\\n')
    write_file('alerts.txt', '# 맥 미리 알림용\n' + ''.join(f'{i}\t{clean(v["title"])}\t{clean(v["body"])}\n' for i, v in rows if not v.get('pushed')))
    write_file('auto_state.json', json.dumps(STATE, ensure_ascii=False, indent=1) + '\n')


def run():
    auth()
    done = sorted(broadcasts('completed'), key=lambda b: b['snippet'].get('actualEndTime', ''), reverse=True)
    live, up = broadcasts('active', 10), broadcasts('upcoming')
    if os.environ.get('RESET_NEXT') == '1':
        return reset_next(done, up)
    move_regular(done, live)
    prepare_next(done, live, up)
    now = NOW.astimezone(KST)
    if now.weekday() == 6 and at(now.date(), 6, 30) <= NOW < at(now.date(), 17):
        attempt(f'live-thumb-{now.date()}', at(now.date(), 6, 30), '주일 생방송 썸네일', lambda: sunday_live_thumb(live, up, done), (now.date(), 'live-thumb'))
    sunday_replay(done, live)
    jochan(done, live, up)


def main():
    if os.environ.get('PUSH'):
        try:
            return push_tool(os.environ['PUSH'])
        except RuntimeError as e:
            sys.exit(f'안 됨: {e}')
    if not os.environ.get('YT_REFRESH_TOKEN'):
        return log('비밀값(YT_REFRESH_TOKEN)이 아직 없어서 건너뜀. docs/automation-setup.md 참고')
    load_state()
    failed = STATE.pop('failed_since', None)
    ok = attempt('login', datetime.fromisoformat(failed) if failed else NOW, '유튜브 연결', run)
    if not ok:
        STATE['failed_since'] = failed or NOW.isoformat()
    push_alerts()
    save_state()
    try:
        if os.environ.get('RESET_NEXT') != '1':
            save_monitor(ok)
    except Exception as e:  # 확인 화면 때문에 자동화가 실패로 끝나지 않게
        log('monitor.json 저장 실패:', e)
    sys.exit(0 if ok else 1)


if __name__ == '__main__':
    main()
