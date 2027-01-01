#!/usr/bin/env python3
"""예배 라이브 자동화 (GitHub Actions에서 약 15분마다 실행). 2026-12-23 사용자 점검표로 확정한 일정.

시각은 모두 KST이고, 그 시각이 지난 뒤 첫 실행 때 한 번 함. 안 되면 실행할 때마다 다시 시도하고 1시간이 지나도 안 되면 한 번 알림.
알림은 맥이 보냄(mac/notify.sh): ✅ 📁 소식은 캘린더, ⚠️ 경고와 🔗 링크는 미리 알림. 제목 맨 앞 그림으로 나누므로 바꾸지 말 것. (*) 표시는 앱의 "알림 설정"에서 끌 수 있고, 조찬당회 링크와 ⚠️ 경고는 항상 보냄.
1. 끝난 새벽기도 06:30, 수요예배 21:00, 금요기도회 22:30 → "새벽, 수요, 금요기도회" 재생목록 (성공 알림*)
2. 다음 방송 제목·썸네일 (이미 있는 예정 방송을 바꿈. 성공 알림*)
   - 예정 방송이 없으면 새로 만들지 않고(예약 시각이 보이므로) 생길 때까지 다시 확인. 안 되면 3분(구역공과는 15분, 예정 방송이 없을 때는 1시간) 뒤 알림. 임시 예배는 시작 2시간 전부터, 앞 방송이 끝난 지 3시간이 안 됐으면 더 기다렸다가 알림(warn_from). 끝난 방송이 그대로 복사된 예정 방송은 일부 공개라도 바꿔 씀
   - 시작 전에 제목·공개 범위가 바뀌었거나(방송 중에 바꾼 제목은 알리지 않음) 같은 스트림 키에 예정 방송이 둘이면 알림. 시작 시각 4분 뒤에도 송출이 없으면 알림 (송출 시작은 유튜브가 알려 주므로 알리지 않음)
   - 수 17:00 수요예배, 금 17:00 금요기도회, 주일 06:30 구역공과: 직접 만든 예배 제목은 그대로 둠 (끝난 방송 제목이 그대로 넘어온 것은 바꿈)
   - 매일 23:00(금 제외) 다음 날 새벽기도: 직접 만든 제목도 덮어씀
   - 앱에서 등록한 임시 예배(공개): 그날 앞 예배가 끝난 뒤 예정 방송에 제목·썸네일을 넣고 재생목록에 먼저 넣음. 등록 내용은 유튜브의 비공개 예약에 있고, 옮긴 뒤 그 예약은 지움
   - 앱에서 등록한 임시 예배(일부 공개·비공개): 시작 4시간 전에 자동 시작을 켬 (조찬당회 키를 같이 쓰므로 미리 켜 두면 조찬당회 때 함께 시작될 수 있음)
   - skip.txt에 적은 쉬는 예배는 설정도 경고도 하지 않음
3. 주일 생방송(구역공과·1부·2부)은 그날 모두 같은 "실시간" 썸네일
4. 주일 17:00 → 1부·2부 다시보기 제목, 썸네일, "예배 실황 다시보기" 재생목록 (성공 알림*)
5. 부산 주일 전날 토 22:00 → 조찬당회 예약 + 스트림 키 연결 + 링크 알림(안 되면 20초마다 다시 하고 3분 넘으면 알림), 당일 09:10 → 비공개 + "조찬당회 메시지" 재생목록 (성공 알림*)

결과 파일: next.txt·state.txt(앱 첫 화면), alerts.txt(맥 미리 알림), jochan.txt(맥 메모), auto_state.json(이미 한 일), monitor.json(앱 자동화 현황판)
필요한 비밀값: YT_CLIENT_ID, YT_CLIENT_SECRET, YT_REFRESH_TOKEN (교회 유튜브 계정으로 발급)
DRY_RUN=1 이면 읽기만 하고 아무것도 바꾸지 않음.
"""
import glob, hashlib, json, os, re, subprocess, sys, tempfile, unicodedata, urllib.parse, urllib.request, urllib.error
from datetime import date, datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))
API = 'https://www.googleapis.com/youtube/v3'
DRY = os.environ.get('DRY_RUN') == '1'
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WD = '월화수목금토일'  # datetime.weekday(): 월=0
REGULAR_PLAYLIST = os.environ.get('REGULAR_PLAYLIST', '새벽, 수요, 금요기도회')
JOCHAN_PLAYLIST = os.environ.get('JOCHAN_PLAYLIST', '조찬당회 메시지')
SUNDAY_PLAYLIST = os.environ.get('SUNDAY_PLAYLIST', '예배 실황 다시보기')
JOCHAN_PRIVACY = os.environ.get('JOCHAN_PRIVACY', 'unlisted')
REGULAR = ('주일 새벽기도', '새벽기도', '수요예배', '금요기도회')
PART1_RE = re.compile(r'구역공과|주일\s*1부')  # 구역공과 방송은 끊기지 않고 사용자가 제목을 주일 1부로 바꿈
PART2_RE = re.compile(r'주일\s*2부')  # 2부는 사용자가 제목을 바꾸고 직접 시작
MOVE_AT = {'새벽기도': (6, 30), '주일 새벽기도': (6, 30), '수요예배': (21, 0), '금요기도회': (22, 30)}
SET_AT = {'수요예배': (17, 0), '금요기도회': (17, 0), '구역공과': (6, 30)}  # 그날 예배 제목·썸네일
START_AT = {'새벽기도': (5, 10), '주일 새벽기도': (5, 10), '구역공과': (9, 1), '수요예배': (19, 3), '금요기도회': (19, 40)}  # 송출을 시작하는 시각
COPY_WAIT = timedelta(hours=1)  # 구역공과는 유튜브가 새벽기도를 복사해 다음 방송을 만들 때까지 설정 시각부터 이만큼 기다린 뒤에 알림
COPY_MAX = timedelta(hours=3)  # 앞 방송이 끝난 뒤 유튜브가 다음 방송을 만들 때까지 기다려 주는 시간
EVENING = ('수요예배', '금요기도회')
CHECK_BEFORE = timedelta(minutes=40)  # 저녁 예배는 시작 이만큼 전부터 제목·공개 범위가 바뀌었는지 확인
WATCH_BEFORE = timedelta(minutes=15)  # 이때부터 송출이 시작될 때까지 1분마다 확인
START_GRACE = timedelta(minutes=4)  # 시작 시각에서 이만큼 지나도 송출이 없으면 알림
MANUAL_GRACE = {'구역공과': timedelta(minutes=9)}  # AJA HELO가 아니라 사람이 직접 눌러 시작하는 예배: 09:10까지 없으면 알림
GRACE = timedelta(hours=1)  # 정한 시각에서 이만큼 지나도 안 되면 알림
URGENT_GRACE = timedelta(minutes=3)  # 조찬당회 예약·스트림 키 연결과 다음 방송 설정은 처음 실패한 때부터 이만큼 지나면 알림
BLIP = timedelta(minutes=2)  # 유튜브 연결이 잠깐 끊긴 것은 이만큼 이어질 때만 알림 (1분 뒤 다시 확인)
JOCHAN_RETRY = timedelta(minutes=30)  # 이때까지는 같은 실행 안에서 계속 다시 하고, 그 뒤에는 실행할 때마다 다시 함 (유튜브 하루 사용량 때문)
IMG_DIR = '예배자동화'
NOW = datetime.now(timezone.utc)
TOKEN = None
STATE = {}
SPECIAL = {}  # 앱에서 등록한 공개 임시 예배: "임시 예배 19:00 (31일)" → {title, start, pl, thumb, box(등록 내용을 담은 비공개 예약)}
BOX = '[임시 예배 등록]'  # 앱이 비공개 예약 설명 첫 줄에 적는 표시. 뒤에 {"pl": 재생목록 id, "thumb": 1}
REG = '[특별 방송 등록]'  # 앱이 공개 특별 방송의 등록 내용을 담는 비공개 재생목록의 설명 첫 줄. 뒤에 {"t": 예배 시각, "nt": 시각 미정이면 1, "pl", "thumb", "made": 앱에서 만든 방송 id, "vid": 자동화가 내용을 넣은 방송 id}. 방송이 끝나면 지움(그 전까지는 앱에서 시각을 고칠 수 있음). 유튜브 예약은 만들지 않음 (2026-12-31 사용자 결정)
EXTRA_TAG = '임시예배등록'  # 앱이 만든 일부 공개·비공개 예약의 태그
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
    t = parse_t(b['snippet'].get('actualStartTime')) or ended(b) or NOW  # 막 시작하는 방송은 시작 시각이 아직 없을 수 있음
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


def public_title(b):
    """실행 기록은 누구나 볼 수 있어 공개가 아닌 방송의 제목은 적지 않음"""
    return title_of(b) if b['status']['privacyStatus'] == 'public' else '(공개 아닌 방송)'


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
    if v['title'] == title and v.get('defaultAudioLanguage') == 'ko':
        return
    log('  제목 바꾸기:' if v['title'] != title else '  영상 언어를 한국어로:', v['title'], '→', title)
    # 영상 언어는 꼭 함께 보냄. 빠지면 유튜브가 영어(en-US)로 바꿔서 한국어 제목까지 번역 대상이 될 수 있음. 앞 방송을 복사한 방송은 이미 영어일 수 있어 받은 값을 쓰지 않음
    sn = {'title': title, 'description': v.get('description', ''), 'categoryId': v['categoryId'], 'defaultAudioLanguage': 'ko'}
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


# 아이폰 잠금 화면에서 제목 한 줄, 내용 한 줄로 잘리지 않게 짧게 씀. 자세한 이유는 앱의 "자동화 현황판"에 나옴
def short(svc):
    if SPECIAL.get(svc, {}).get('nt'):
        return f"특별 방송 ({SPECIAL[svc]['start'].day}일)"  # 안에 적힌 시각은 순서를 정하려고 넣은 것이라 알림에 쓰지 않음
    return svc.replace('주일 새벽기도', '주일 새벽')


def md(d):  # 12. 24. (목)
    return f'{d.month}. {d.day}. ({WD[d.weekday()]})'


SHORT_WHY = (('방송이 아직 끝나지', '방송이 아직 안 끝남'), ('방송 중이라', '방송 중이라 기다림'), ('지난 정규 방송', '지난 방송을 못 찾음'),
             ('송출이 시작되지', '송출이 아직 없음'), ('제목이 바뀌었', '제목이 예배와 다름'), ('공개 방송이 아님', '공개 방송이 아님'), ('예정 방송이 둘', '예정 방송이 2개'),
             ('1부인지 2부인지', '제목에 1부·2부 없음'), ('NAS 신호', 'NAS 확인 필요'),
             ('이미지가 없음', '썸네일 이미지 없음'), ('서울·부산', '달력에서 지역 모름'), ('같은 제목의 방송', '같은 제목 방송이 2개'),
             ('스트림 키', '전용 스트림 키 없음'), ('바꿀 수 있는 예정', '일부 공개 등 다른 방송뿐'), ('예정 방송이 없', '예정된 방송이 없음'), ('재생목록 "', '재생목록을 못 찾음'), ('2MB', '썸네일이 2MB보다 큼'))


def short_why(e):
    s = str(e)
    m = re.search(r' → (\d{3}): ', s)
    if m:
        return f'유튜브 오류 {m.group(1)}'
    if isinstance(e, urllib.error.HTTPError):
        return f'로그인 키 오류 {e.code}'
    if isinstance(e, OSError):
        return '인터넷 연결 안 됨'
    return next((v for k, v in SHORT_WHY if k in s), '앱에서 이유 확인')


class Waiting(Pending):
    """정해진 동안 기다리는 중이라 알리지 않음"""


def blip(key, e):
    """유튜브 연결 오류나 방송 확인(check-) 문제가 방금 처음 났는지. 한 번 끊기거나 제목을 바꾸는 사이에 본 것으로 잘못 알리지 않게 함"""
    if not key.startswith('check-') and not isinstance(e, OSError) and not re.search(r' → (5\d\d|429): ', str(e)):
        STATE['blips'].pop(key, None)
        return False
    return NOW - datetime.fromisoformat(STATE['blips'].setdefault(key, NOW.isoformat())) < BLIP


def attempt(key, due, label, fn, task=None, name=None, grace=GRACE, suffix='안 됨'):
    """fn을 해 보고, due에서 grace(보통 1시간)가 지나도 안 되면 알림. 되면 그 알림을 거둠. task=(날짜, 할 일 id)는 확인 화면용, name은 알림에 쓰는 짧은 이름"""
    log(f'[{label}]')
    try:
        fn()
    except Exception as e:
        why = str(e)[:200]
        log('  아직 안 됨:' if isinstance(e, Pending) else '  실패:', why)
        if key in STATE['settled']:  # 이미 끝낸 일을 다시 살펴보다 난 오류. 예배에 영향이 없으므로 알리지도, 실패로 적지도 않음
            STATE['problems'].pop(key, None)
            STATE['blips'].pop(key, None)
            return False
        late = not blip(key, e) and not isinstance(e, Waiting) and NOW >= due + grace
        if late:
            title = f'⚠️ {name or label} {suffix}'
            if any(k != key and v['title'] == title for k, v in STATE['problems'].items()):  # 맥은 제목으로 지우므로 겹치면 날짜로 구분
                title += f' ({due.astimezone(KST).day}일)'
            STATE['problems'].setdefault(key, {'t': NOW.isoformat(), 'title': title})['body'] = short_why(e)
        if task:
            RESULTS[task] = [False, e, '', late]
        return False
    STATE['problems'].pop(key, None)
    STATE['blips'].pop(key, None)
    if key.startswith(('move-', 'replay-', 'jochan-end-')):  # 방송마다 한 번이면 끝나는 정리
        STATE['settled'][key] = NOW.isoformat()
    if task:
        RESULTS.setdefault(task, [True, None, '', False])  # 같은 일에 방송이 둘이면 하나라도 안 된 쪽을 남김
    return True


# ---------- 1. 정규 예배 재생목록 ----------
def move_regular(done, live):
    pl = []

    def move(b, svc):
        pl[:] = pl or [find_playlist(REGULAR_PLAYLIST)]
        if add_to_playlist(pl[0], b['id'], title_of(b)):
            event('moved-' + b['id'], f'📁 {short(svc)} 이동 완료', f'{md(day_of(b))} 재생목록에 넣음', 'move')
    for b in done:
        svc, end = regular_of(title_of(b)), ended(b)
        if not svc or not mine(b) or not end or NOW - end > timedelta(days=3):
            continue
        due = max(end, at(end.astimezone(KST).date(), *MOVE_AT[svc]))
        if NOW >= due:
            attempt('move-' + b['id'], due, f'{svc} 재생목록 이동', lambda: move(b, svc), (day_of(b), 'move' if '새벽' in svc else 'move-evening'), f'{short(svc)} 이동')
    for b in live:
        svc = regular_of(title_of(b))
        if svc and mine(b):
            due = at(day_of(b), *MOVE_AT[svc])

            def wait():
                raise Pending('방송이 아직 끝나지 않음')
            if NOW >= due:
                attempt('move-' + b['id'], due, f'{svc} 재생목록 이동', wait, (day_of(b), 'move' if '새벽' in svc else 'move-evening'), f'{short(svc)} 이동')


# ---------- 2. 다음 방송 제목·썸네일 ----------
def skipped():
    """쉬는 예배 (skip.txt, 한 줄에 "2027-01-01 금요기도회"). 제목 설정, 송출 확인, 경고를 모두 건너뜀"""
    p = os.path.join(ROOT, 'skip.txt')
    return {' '.join(l.split()) for l in open(p, encoding='utf-8')} if os.path.exists(p) else set()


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
            out.append((at(d, *SET_AT[day[0]]), at(d, *day[1]), day[0], d, False))
    for name, e in SPECIAL.items():
        if abs((e['start'].date() - today).days) <= 1:
            out.append((special_due(name), special_end(name), name, e['start'].date(), True))
    off = skipped()
    return sorted(s for s in out if f'{s[3]} {s[2]}' not in off)


# ---------- 임시 예배 (앱에서 등록) ----------
def registered():
    """앱이 등록 내용을 담아 둔 비공개 재생목록들. 옛 방식(비공개 예약)과 같은 모양으로 바꿔 줌"""
    for p in playlists():
        sn = p['snippet']
        first = sn.get('description', '').split('\n')[0]
        if not first.startswith(REG):
            continue
        try:
            o = json.loads(first[len(REG):])
            start = datetime.fromisoformat(o['t'])
        except (ValueError, KeyError, TypeError):
            log('  읽을 수 없는 특별 방송 등록이 있음')
            continue
        yield {'title': sn['title'].strip(), 'start': start.astimezone(KST), 'nt': bool(o.get('nt')), 'pl': o.get('pl') or '', 'thumb': bool(o.get('thumb')), 'made': o.get('made') or '', 'vid': o.get('vid') or '',
               'box': {'id': p['id'], 'reg': o, 'snippet': sn}}


def load_special(up):
    """등록된 공개 임시 예배를 읽음. 앱은 비공개 재생목록에 제목, 예배 시각(안 정했으면 순서만), 썸네일을 담아 둠. 전에 비공개 예약(스트림 키 없음)에 담은 것도 읽음"""
    SPECIAL.clear()
    found = []
    for e in STATE['special'].values():
        found.append({**e, 'start': datetime.fromisoformat(e['start']), 'box': None})
    for b in up:
        first = (b['snippet'].get('description') or '').split('\n')[0]
        start = parse_t(b['snippet'].get('scheduledStartTime'))
        if b['id'] in STATE['boxes'] and sid_of(b) and b['status']['privacyStatus'] == 'public' and start and b['id'] not in STATE['made_sp']:
            # 앱의 "방송 만들기"로 등록용 예약이 그대로 방송이 된 것. 제목과 썸네일이 이미 들어 있으므로 준비가 끝난 것으로 적음
            start = start.astimezone(KST)
            key = f'{start.date()}-{special_name(start)}'
            log('  앱에서 만든 방송:', title_of(b))
            STATE['made_sp'][b['id']] = start.isoformat()
            STATE['slots'][key] = b['id']
            STATE['special'][key] = {'title': title_of(b), 'start': start.isoformat(), 'pl': '', 'thumb': False}
            found.append({**STATE['special'][key], 'start': start, 'box': None})
            continue
        if b['status']['privacyStatus'] != 'private' or not first.startswith(BOX) or not start or sid_of(b):
            continue
        try:
            o = json.loads(first[len(BOX):] or '{}')
        except ValueError:
            o = {}
        STATE['boxes'][b['id']] = start.isoformat()
        e = {'title': title_of(b), 'start': start.astimezone(KST), 'pl': o.get('pl') or '', 'thumb': bool(o.get('thumb')), 'box': b}
        found = [x for x in found if (x['title'], x['start']) != (e['title'], e['start'])] + [e]
    for e in registered():
        rid, key = e['box']['id'], f"{e['start'].date()}-{special_name(e['start'])}"
        was = STATE['regs'].get(rid)
        if was and was != key:  # 앱에서 날짜나 시각을 고침. 이미 한 일의 기록을 새 이름으로 옮김
            for s in (STATE['slots'], STATE['started']):
                if was in s:
                    s[key] = s.pop(was)
            for k in ('next-', 'check-', 'start-', 'special-'):
                STATE['problems'].pop(k + was, None)
                STATE['blips'].pop(k + was, None)
        STATE['regs'][rid] = key
        found = [x for x in found if (x['title'], x['start']) != (e['title'], e['start'])] + [e]
    for e in found:
        name = special_name(e['start'])  # 다른 날 같은 시각의 예배와 구분
        if abs(e['start'] - NOW) > timedelta(days=PLAN_DAYS + 1) or name in SPECIAL:
            continue
        SPECIAL[name] = e
        START_AT[name] = (e['start'].hour, e['start'].minute)
        MANUAL_GRACE[name] = timedelta(minutes=5)  # 4K 장비로 직접 시작
    for name, e in SPECIAL.items():
        made = e.get('made')
        if made and (made in STATE['made_sp'] or any(b['id'] == made for b in up)):  # 앱의 "방송 만들기"로 만든 것. 제목은 들어 있고 썸네일은 finish_special이 넣음
            if made not in STATE['made_sp']:
                log('  앱에서 만든 방송:', e['title'])
                STATE['slots'][f"{e['start'].date()}-{name}"] = made
            STATE['made_sp'][made] = (special_end(name) - timedelta(hours=3) if e['nt'] else e['start']).isoformat()  # hold_copies는 이 시각 3시간 뒤까지 기다림


def special_name(start):
    return f'임시 예배 {start:%H:%M} ({start.day}일)'


def set_auto_start(b, on):
    cd = b['contentDetails']
    keep = {k: cd[k] for k in ('enableAutoStop', 'enableDvr', 'enableEmbed', 'recordFromStart', 'enableClosedCaptions', 'latencyPreference', 'projection') if k in cd}
    mon = cd.get('monitorStream', {})
    write('PUT', '/liveBroadcasts?part=id,contentDetails', {'id': b['id'], 'contentDetails': {**keep, 'enableAutoStart': on,
          'monitorStream': {'enableMonitorStream': bool(mon.get('enableMonitorStream')), 'broadcastStreamDelayMs': mon.get('broadcastStreamDelayMs', 0)}}})
    cd['enableAutoStart'] = on


def hold_copies(done, live, up):
    """앱에서 만든 특별 방송이 나갈 때까지, 나중에 유튜브가 같은 스트림 키에 만든 다음 방송은 자동 시작을 잠시 끔(둘이 함께 시작되지 않게). 특별 방송이 끝나면 다시 켬"""
    ids = {b['id'] for b in done if ended(b)}
    wait = {v for v, t in STATE['made_sp'].items() if v not in ids and (any(b['id'] == v for b in live) or NOW < datetime.fromisoformat(t) + timedelta(hours=3))}
    wait = {v for v in wait if any(b['id'] == v for b in live + up) or api('GET', f'/liveBroadcasts?part=id&id={v}').get('items')}  # 막 시작하는 방송은 잠깐 어느 목록에도 없음. 지운 방송은 뺌
    sids = {sid_of(b) for b in live + up if b['id'] in wait} | {regular_sid(done)} if wait else set()
    for b in up:
        if b['id'] in wait or b['id'] in STATE['made_sp']:
            continue
        if sid_of(b) in sids and not b['snippet'].get('scheduledStartTime') and b['contentDetails'].get('enableAutoStart'):
            log('  특별 방송이 끝날 때까지 다음 방송의 자동 시작을 끔')
            STATE['held'][b['id']] = NOW.isoformat()  # 끄다가 끊겨도 나중에 꼭 다시 켜도록 먼저 적음
            attempt('hold-' + b['id'], NOW, '다음 방송 자동 시작 잠시 끄기', lambda: set_auto_start(b, False), None, '방송 2개 겹침', timedelta(0), '확인 필요')
        elif b['id'] in STATE['held'] and not wait and not any(sid_of(x) == sid_of(b) for x in live):
            if attempt('held-' + b['id'], NOW, '다음 방송 자동 시작 다시 켜기', lambda: set_auto_start(b, True), None, '다음 방송 자동 시작', timedelta(0)):
                STATE['held'].pop(b['id'], None)


def special_due(name):
    """그날 앞 예배가 끝나는 대로. 앞에 다른 임시 예배가 있으면 그 예배 시작 30분 뒤. 적힌 것은 예배 시각이고 송출은 더 일찍 직접 켜므로 그 시각에서 거꾸로 세지 않음"""
    start = SPECIAL[name]['start']
    d, out = start.date(), []
    svc = {2: '수요예배', 4: '금요기도회'}.get(d.weekday())
    if svc and f'{d} {svc}' not in skipped() and at(d, *START_AT[svc]) < start:
        out.append(at(d, *MOVE_AT[svc]))
    if d.weekday() == 6:  # 구역공과·1부·2부가 끝난 뒤
        out.append(at(d, 16, 30))
    out += [e['start'] + timedelta(minutes=30) for e in SPECIAL.values() if e['start'].date() == d and e['start'] < start]
    return max(out + [at(d, 6, 30)])


def special_end(name):
    """설정을 시도하는 끝. 시각 미정이면 그날 다음 예배를 설정할 때까지"""
    e = SPECIAL[name]
    if not e.get('nt'):
        return max(e['start'], special_due(name)) + GRACE
    d, svc = e['start'].date(), {2: '수요예배', 4: '금요기도회'}.get(e['start'].weekday())
    if svc and f'{d} {svc}' not in skipped() and e['start'] < at(d, *START_AT[svc]):
        return at(d, *SET_AT[svc])
    return at(d, 23, 59)


def warn_from(slot, end=None):
    """예정 방송이 아직 없을 때 언제부터 알릴지. 유튜브가 다음 방송을 만드는 데 몇 시간 걸릴 수 있어(2027-01-01은 2시간 넘게) 사람이 할 일이 생기는 때까지는 기다림.
    임시 예배는 송출을 1~2시간 먼저 켜므로 예배 3시간 전, 정규 예배는 설정 시각부터. 앞 방송이 끝난 지(end) 3시간이 안 됐으면 더 기다리되 시작 1시간 전(새벽기도는 자기 전인 23:40)은 넘기지 않음"""
    due, _, svc, d, _ = slot
    if svc == '구역공과':
        return due + COPY_WAIT
    start = at(d, *START_AT[svc])
    if svc in SPECIAL:
        return max(due + timedelta(minutes=40), min(start - timedelta(hours=2), max(start - timedelta(hours=3), end + COPY_MAX if end else due)))
    last = due + timedelta(minutes=40) if '새벽' in svc else start - timedelta(hours=1)
    return min(last, max(due, end + COPY_MAX if end else due))


def box_image(b):
    """등록할 때 담은 썸네일. 재생목록 표지는 정사각형만 되어 앱이 위아래를 검게 채워 올림 → 가운데 16:9만 잘라 씀"""
    th = b['snippet'].get('thumbnails', {})
    k = next((k for k in ('maxres', 'standard', 'high') if k in th), None)
    if not k:
        raise Pending('썸네일 이미지가 없음')
    img = http('GET', th[k]['url'], raw=True)
    if not b.get('reg'):
        return img
    a, z = (os.path.join(tempfile.gettempdir(), n) for n in ('cover.jpg', 'cover16.jpg'))
    open(a, 'wb').write(img)
    for cmd in (['magick'], ['convert']):
        try:
            subprocess.run(cmd + [a, '-gravity', 'center', '-crop', '16:9', '+repage', '-resize', '1280x720!', '-quality', '90', z], check=True, capture_output=True)
            return open(z, 'rb').read()
        except Exception:
            continue
    raise Pending('썸네일 이미지를 자르지 못함')


def finish_special(done):
    """제목을 옮긴 뒤: 썸네일, 재생목록. 등록 내용을 담아 둔 재생목록에는 넣은 방송을 적어 두고 방송이 끝나면 지움"""
    for name, e in SPECIAL.items():
        b, key = e['box'], f"{e['start'].date()}-{name}"
        vid = STATE['slots'].get(key)
        if not b or not vid:
            continue
        if b.get('reg') and e['vid'] == vid:
            if any(x['id'] == STATE['started'].get(key) and ended(x) for x in done) or NOW >= at(e['start'].date() + timedelta(days=1), 6):
                attempt('unreg-' + b['id'], NOW, '끝난 특별 방송의 등록 내용 지우기', lambda: (write('DELETE', f"/playlists?id={b['id']}"), STATE['regs'].pop(b['id'], None)))
            continue

        def fn():
            if e['thumb'] and STATE['thumbs'].get(vid) != '임시 ' + key:
                set_thumb(vid, box_image(b))
                STATE['thumbs'][vid] = '임시 ' + key
            if e['pl']:
                add_to_playlist(e['pl'], vid, e['title'])
            if b.get('reg'):
                return write('PUT', '/playlists?part=snippet', {'id': b['id'], 'snippet': {'title': b['snippet']['title'], 'description': REG + ' ' + json.dumps({**b['reg'], 'vid': vid}, ensure_ascii=False)}})
            STATE['special'][key] = {'title': e['title'], 'start': e['start'].isoformat(), 'pl': e['pl'], 'thumb': e['thumb']}
            log('  등록용 비공개 예약 지우기')
            write('DELETE', f"/liveBroadcasts?id={b['id']}")
        attempt('special-' + key, special_due(name), f'{name} 썸네일·재생목록', fn, None, '임시 예배 썸네일', timedelta(minutes=15), '확인 필요')


def arm_special(up):
    """앱이 만든 일부 공개·비공개 예약은 시작 4시간 전에 자동 시작을 켬(송출은 예배보다 1~2시간 먼저 켬)"""
    for b in up:
        start, cd = parse_t(b['snippet'].get('scheduledStartTime')), b['contentDetails']
        if b['status']['privacyStatus'] == 'public' or not start or not sid_of(b) or cd.get('enableAutoStart') or not start - timedelta(hours=4) <= NOW < start + GRACE:
            continue
        key = 'arm-' + hashlib.sha256(b['id'].encode()).hexdigest()[:10]

        def fn():
            v = api('GET', f"/videos?part=snippet&id={b['id']}")['items'][0]['snippet']
            if EXTRA_TAG not in v.get('tags', []):
                return
            before = [x for x in up if x is not b and sid_of(x) == sid_of(b) and x['contentDetails'].get('enableAutoStart')]
            if before:
                raise Pending('같은 스트림 키에 예정 방송이 둘 이상임')
            set_auto_start(b, True)
        attempt(key, start - timedelta(hours=3), '임시 예배 자동 시작 켜기', fn, None, '임시 예배 자동 시작', timedelta(0))


def special_task(e):
    return f"special-{e['start']:%H%M}" + ('n' if e.get('nt') else '')  # n: 시각 미정. 숫자는 순서를 정하려고 앱이 넣은 임시 시각이라 화면에 쓰지 않음


def task_id(s):
    return special_task(SPECIAL[s[2]]) if s[2] in SPECIAL else 'next' if s[4] else 'service'


def carried(b, done):
    """방송이 끝난 뒤 유튜브가 제목과 공개 범위까지 그대로 복사해 만든 다음 방송 (사용자가 만든 것이 아님)"""
    return not b['snippet'].get('scheduledStartTime') and any(plain_title(x) == plain_title(b) and sid_of(x) == sid_of(b) for x in done)


def plain_title(b):
    """끝난 뒤에 이름 끝에 "다시보기"를 붙여도 같은 방송으로 봄"""
    return re.sub(r'\s*다시\s*보기\s*$', '', title_of(b)).strip()


def usable(b, done):
    """제목을 바꿔 써도 되는 예정 방송. 일부 공개·비공개는 사용자가 따로 만든 것이라 건드리지 않음 (복사본은 예외)"""
    return b['status']['privacyStatus'] == 'public' or carried(b, done)


def is_service(t, svc, d):
    """제목이 그날 그 예배인지 (날짜 쓰는 방식이 달라도 됨)"""
    if svc in SPECIAL:
        return t.strip() == SPECIAL[svc]['title'].strip()
    day = re.search(r'(\d{4})\s*[.년]\s*(\d+)\s*[.월]\s*(\d+)', t)
    if day and tuple(map(int, day.groups())) != (d.year, d.month, d.day):
        return False
    return bool(PART1_RE.search(t)) if svc == '구역공과' else regular_of(t) == svc


def retouched(t, svc, d):
    """사용자가 특별 방송 제목을 직접 다듬은 것인지: 날짜와 "1강" 같은 번호가 같고, 등록한 이름이 절반 넘게 남아 있으면 경고하지 않음"""
    if svc not in SPECIAL:
        return False
    date = r'\d{4}\s*[.년]\s*\d+\s*[.월]\s*\d+\s*[.일]?'
    day = re.search(date, t)
    if day and tuple(map(int, re.findall(r'\d+', day.group()))) != (d.year, d.month, d.day):
        return False
    words = [w for w in re.findall(r'[0-9A-Za-z가-힣]+', re.sub(date, ' ', SPECIAL[svc]['title'])) if not w.startswith('임마누엘')]  # 교회 이름은 모든 방송에 있음
    now = re.sub(r'\s+', '', re.sub(date, ' ', t)).lower()
    parts = [w for w in words if re.fullmatch(r'제?\d+[강부]', w)]
    names = [w for w in words if w not in parts]
    if not names or any(not re.search(r'(?<!\d)' + w.lstrip('제'), now) for w in parts):
        return False
    return sum(w.lower() in now for w in names) * 2 >= len(names)


def still_ready(vid):
    """목록에는 안 보여도 아직 시작 전인 예정 방송이 남아 있는지"""
    return any(b['status'].get('lifeCycleStatus') in ('created', 'ready') for b in api('GET', f'/liveBroadcasts?part=status&id={vid}').get('items', []))


def title_for(svc, d):
    if svc in SPECIAL:
        return SPECIAL[svc]['title']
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
        if key in STATE['slots'] or title_of(now_live[0]) == title or now_live[0]['id'] == STATE['kept'].get(key):
            return title_of(now_live[0])
        if SPECIAL.get(svc, {}).get('nt') or NOW < at(d, *START_AT[svc]) - (timedelta(0) if svc in SPECIAL else timedelta(hours=1)):  # 앞 방송이 나가는 중에는 할 수 있는 일이 없음
            raise Waiting('앞 방송이 끝나기를 기다림')
        raise Pending('방송 중이라 기다림: ' + title_of(now_live[0])[:60])
    if svc in SPECIAL:
        if any(b['id'] == STATE['started'].get(key) and ended(b) for b in done):
            return title  # 방송까지 끝남. 유튜브가 복사해 만든 다음 방송은 건드리지 않음
        start = SPECIAL[svc]['start']
        for n, e in SPECIAL.items():
            k = f"{e['start'].date()}-{n}"
            if e['start'].date() == d and e['start'] < start and k in STATE['slots'] and k not in STATE['started'] and NOW < min(start - timedelta(hours=1), e['start'] + timedelta(hours=2)):
                raise Waiting('앞 특별 방송을 기다림')  # 아직 안 나간 앞 방송의 제목을 덮어쓰지 않음
    limit = at(d, 5, 10) + GRACE if overwrite and svc not in SPECIAL else at(d, 23)
    same = [b for b in up if sid_of(b) == sid]
    for b in up:
        if b not in same or not usable(b, done):
            log('  건너뜀:', public_title(b), b['status']['privacyStatus'], '' if b in same else '(다른 스트림 키)')
    soon = [b for b in same if not b['snippet'].get('scheduledStartTime') or parse_t(b['snippet']['scheduledStartTime']) <= limit]
    ok = [b for b in soon if usable(b, done)]
    if not ok:
        vid = STATE['slots'].get(key)
        if vid and still_ready(vid):
            return title  # 이미 설정함
        if any((b['id'] == vid and ended(b) >= at(d, *START_AT[svc])) or (is_service(title_of(b), svc, d) and day_of(b) == d and ended(b) - parse_t(b['snippet']['actualStartTime']) >= timedelta(minutes=30))
               for b in done if b['snippet'].get('actualStartTime') and ended(b)):
            return title  # 방송까지 끝남
        # 새로 만들지 않음: 유튜브에 직접 만들면 채널 화면에 예약 시각이 보임 (2026-12-27 사용자 결정)
        last_end = max((ended(b) for b in done if sid_of(b) == sid and ended(b)), default=None)
        if key not in STATE['slots'] and (svc in SPECIAL or not same) and (SPECIAL.get(svc, {}).get('nt') or NOW < warn_from(slot, last_end)):  # 정규 예배에 못 쓰는 예정 방송이 있으면 기다려도 안 되므로 바로 알림
            raise Waiting('유튜브가 만드는 다음 방송을 기다림')
        why = '바꿀 수 있는 예정 방송이 없어요. 확인해 주세요.' if same else '예정 방송이 없어요. 확인해 주세요.'
        if up:
            hidden = {'unlisted': '일부 공개', 'private': '비공개'}
            why += ' (건너뛴 예정 방송: ' + ', '.join(f'{public_title(b)[:40]} {hidden.get(b["status"]["privacyStatus"], "다른 스트림 키 또는 나중 일정")}' for b in up[:3]) + ')'
        raise Pending(why)
    # 이미 설정한 것 → 제목이 이미 맞는 것 → 장비가 만든 것(예약 시각 없음) → 가장 최근 예약
    ok.sort(key=lambda b: b['snippet'].get('scheduledStartTime') or '9', reverse=True)
    b = next((b for b in ok if b['id'] == STATE['slots'].get(key)), None) or next((b for b in ok if title_of(b) == title), ok[0])

    if STATE['slots'].get(key) == b['id']:  # 한 번 설정한 뒤에 사용자가 바꾼 것은 그대로 둠
        return title_of(b)
    old = title_of(b)
    dated = re.findall(r'(\d{4})\.\s*(\d+)\.\s*(\d+)\.', old)
    # 지난 방송 제목이 남아 있는 것 (같은 날 낮에 끝난 방송 포함)
    used = {STATE['slots'].get(f"{e['start'].date()}-{n}") for n, e in SPECIAL.items() if e['start'] < at(d, *START_AT[svc])}  # 앞서 있을 특별 방송을 넣었지만 송출하지 않은 것
    stale = b['id'] in used or (dated and (str(d.year), str(d.month), str(d.day)) not in dated) or plain_title(b) in map(plain_title, done)
    if not overwrite and old != title and not regular_of(old) and not stale:
        log('  직접 만든 제목이라 그대로 둠:', old)
        STATE['kept'][key] = b['id']
        return old
    rename(b['id'], title)  # 제목이 이미 맞아도 영상 언어는 확인
    b['snippet']['title'] = title
    if b['status']['privacyStatus'] != 'public':
        set_privacy(b['id'], title, 'public')
        b['status']['privacyStatus'] = 'public'
    if svc not in SPECIAL:  # 임시 예배 썸네일은 finish_special에서
        service_thumb(b['id'], svc, d, done)
    STATE['slots'][key] = b['id']
    if b not in up:
        up.append(b)
    event('set-' + b['id'], f'✅ {short(svc)} 준비 끝', f'{md(d)} 제목·썸네일 바꿈', 'setup')
    return title


def prepare_next(done, live, up):
    now = NOW.astimezone(KST)
    all_slots = slots(now.date())
    plain = lambda s: title_for(s[2], s[3]) if s[2] != '구역공과' else f'{date_str(s[3])} 구역공과'
    cur = [s for s in all_slots if s[0] <= NOW < s[1]]
    if cur:
        s, got = cur[-1], []
        if s[2] not in SPECIAL:  # 밤에 하는 특별 방송이 아직이면 그것부터. 다음 날 새벽기도 제목으로 덮어쓰지 않음
            s = next((x for x in reversed(cur) if x[2] in SPECIAL and f'{x[3]}-{x[2]}' not in STATE['started']), s)
        task = (s[0].date(), task_id(s))
        key = f'{s[3]}-{s[2]}'
        since = datetime.fromisoformat(STATE['service_since'].get(key, NOW.isoformat()))
        if attempt('next-' + key, since, f'{date_str(s[3])} {s[2]} 제목·썸네일 설정', lambda: got.append(set_next(s, done, live, up)), task, f'{short(s[2])} 설정', set_grace(s[2])):
            if got[0] != title_for(s[2], s[3]):
                RESULTS[task][2] = '직접 만든 제목은 그대로 두었어요'
            return show(got[0], 'ok', '')
        problem = STATE['problems'].get('next-' + key)
        return show(plain(s), 'error' if problem else 'waiting', problem['body'] if problem else '다음 방송은 준비되는 대로 설정')
    s = next(s for s in all_slots if s[0] > NOW)
    gap = (s[0].date() - now.date()).days
    when = ('오늘', '내일')[gap] if gap < 2 else WD[s[0].weekday()] + '요일'
    show(plain(s), 'waiting', f'다음 방송은 {when} {s[0]:%H:%M}에 설정')


def set_grace(svc):
    return timedelta(minutes=15) if svc == '구역공과' else URGENT_GRACE  # 주일 새벽기도가 06:30을 조금 넘겨 끝날 수 있음


def service_waiting():
    """설정 시각이 지났는데 아직 준비되지 않은 예배의 (key, 예배)"""
    s = next((s for s in reversed(slots(NOW.astimezone(KST).date())) if s[0] <= NOW < s[1]), None)
    if not s:
        return None
    key = f'{s[3]}-{s[2]}'
    if not RESULTS.get((s[0].date(), task_id(s)), [key in STATE['slots']])[0]:
        return key, s[2]


def starts():
    """앞뒤 하루의 (송출 시작 시각, 예배, 날짜, 설정 창)"""
    return [(at(s[3], *START_AT[s[2]]), s[2], s[3], s) for s in slots(NOW.astimezone(KST).date())]


def check_service(done, live, up):
    """준비가 끝난 뒤의 확인: 예정 방송이 둘인지, 제목·공개 범위가 바뀌었는지, 제시각에 송출이 시작됐는지"""
    sid = regular_sid(done)
    for start, svc, d, slot in starts():
        nt = SPECIAL.get(svc, {}).get('nt')  # 시각 미정이면 송출이 없어도 알리지 않음
        if not slot[0] <= NOW < max(start + timedelta(hours=3), slot[1] if nt else start):
            continue
        key = f'{d}-{svc}'
        on = [b for b in live if sid_of(b) == sid] + [b for b in done if sid_of(b) == sid and b['snippet'].get('actualStartTime')
                                                       and start - CHECK_BEFORE <= parse_t(b['snippet']['actualStartTime'])]
        on = on if NOW >= start - WATCH_BEFORE and not nt else []
        if svc in SPECIAL:  # 미리 켜고 일찍 끝내도 송출한 것으로 봄. 10분이 안 되는 것은 시험으로 보고 뺌
            own, long = STATE['slots'].get(key), timedelta(minutes=10)
            began = lambda b: parse_t(b['snippet'].get('actualStartTime')) or NOW
            on = on or [b for b in live if b['id'] == own and NOW - began(b) >= long] + [b for b in done if b['id'] == own and ended(b) and ended(b) - began(b) >= long]
        bad = []

        def look():
            vid = STATE['slots'].get(key)  # 직접 만든 제목을 그대로 둔 예배는 여기에 없음
            b = on[0] if on else next((b for b in up if b['id'] == vid), None)
            near = NOW >= (start - CHECK_BEFORE if svc in EVENING else slot[0])
            if vid and b and near:
                if b['status']['privacyStatus'] != 'public' and not ended(b):
                    raise Pending('공개 방송이 아님')
                mine_live = b in live and vid in [x['id'] for x in on]  # 준비한 방송이 나간 뒤에 바뀐 제목은 사용자가 직접 바꾼 것(1강→2강, 구역공과→주일 1부)이라 알리지 않음. 엉뚱한 방송이 나가면 알림
                if not is_service(title_of(b), svc, d) and not retouched(title_of(b), svc, d) and not ended(b) and not mine_live:
                    raise Pending('설정한 뒤에 제목이 바뀌었음')
            if (NOW < start or nt) and not on:
                rest = [b for b in up if sid_of(b) == sid and (not b['snippet'].get('scheduledStartTime') or parse_t(b['snippet']['scheduledStartTime']) <= start + GRACE)]
                rest = [b for b in rest if b['contentDetails'].get('enableAutoStart') is not False or b['id'] not in STATE['held']]  # 자동 시작을 꺼 둔 것은 함께 시작되지 않음
                if len(rest) > 1:
                    raise Pending('같은 스트림 키에 예정 방송이 둘 이상임')
        if not attempt('check-' + key, slot[0], f'{date_str(d)} {svc} 확인', look, None, short(svc), timedelta(0), '확인 필요'):
            bad.append('check-' + key)
        if on:
            STATE['started'][key] = on[0]['id']
        if NOW >= start and not nt:
            def started():
                if key not in STATE['started']:
                    raise Pending('송출이 시작되지 않음')
            if not attempt('start-' + key, start, f'{date_str(d)} {svc} 송출 시작', started, None, f'{short(svc)} 송출', MANUAL_GRACE.get(svc, START_GRACE)):
                bad.append('start-' + key)
        why = next((STATE['problems'][k]['body'] for k in bad if k in STATE['problems']), None)
        if why:
            show(title_for(svc, d) if svc != '구역공과' else f'{date_str(d)} 구역공과', 'error', why)


def start_waiting():
    """곧 시작하거나 시작했어야 하는데 아직 송출이 확인되지 않은 예배가 있는지"""
    return any(t - WATCH_BEFORE <= NOW < t + timedelta(minutes=30) and f'{d}-{svc}' not in STATE['started'] and not SPECIAL.get(svc, {}).get('nt') for t, svc, d, _ in starts())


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
            event('moved-' + b['id'], f'📁 주일 {part}부 이동 완료', f'{md(d)} 다시보기 재생목록에 넣음', 'replay')
        if NOW - ended(b) < timedelta(days=2):  # 지난주 영상의 썸네일은 그대로 둠
            p = weekly_image('구역-1부 다시보기' if part == 1 else '2부 다시보기', d)
            if not p:
                raise Pending(f'{name} 썸네일 이미지가 없음')
            put_thumb(b['id'], p)

    def twice():
        raise Pending('같은 제목의 방송이 두 개라 2부인지 알 수 없음. 제목에 "주일 2부"를 넣어 주세요')

    def nameless(b):
        d, start = day_of(b), parse_t(b['snippet'].get('actualStartTime'))

        def ask():
            raise Pending('1부인지 2부인지 제목으로 알 수 없음. 제목에 "주일 1부"나 "주일 2부"를 넣어 주세요')
        if start and d.weekday() == 6 and at(d, 6, 30) <= start and NOW >= at(d, 17) and ended(b) - start >= timedelta(minutes=30) and sid_of(b) == regular_sid(done) and b['id'] not in [v for k, v in STATE['slots'].items() if '임시 예배' in k]:
            attempt('replay-' + b['id'], at(d, 17), '주일 다시보기 정리', ask, None, '주일 다시보기', timedelta(0), '확인 필요')
    for b in sorted((b for b in done if ended(b)), key=ended):
        t = title_of(b)
        part = 2 if PART2_RE.search(t) else 1 if PART1_RE.search(t) else 0
        if not part and mine(b) and not regular_of(t) and '조찬' not in t and '다시보기' not in t and NOW - ended(b) < timedelta(days=1):
            nameless(b)
        if not part or not mine(b) or NOW - ended(b) > timedelta(days=8):
            continue
        d = day_of(b)
        start = parse_t(b['snippet'].get('actualStartTime'))
        if d.weekday() != 6 or NOW < at(d, 17) or (start and ended(b) - start < timedelta(minutes=30)):  # 짧은 시험 방송은 뺌
            continue
        again = (d, part) in seen
        seen[d, part] = 1
        attempt('replay-' + b['id'], at(d, 17), f'주일 {part}부 다시보기 정리', twice if again else lambda: finish(b, d, part), (d, 'replay-2' if again else f'replay-{part}'), f'주일 {part}부 정리')
    for b in live:
        d = day_of(b)

        def wait():
            raise Pending('방송이 아직 끝나지 않음')
        if mine(b) and d.weekday() == 6 and NOW >= at(d, 17) and (PART1_RE.search(title_of(b)) or PART2_RE.search(title_of(b))):
            attempt('replay-' + b['id'], at(d, 17), '주일 다시보기 정리', wait, (d, 'replay-2' if PART2_RE.search(title_of(b)) else 'replay-1'), '주일 방송 정리')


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


def jochan_sample(done):
    """본보기로 쓸 지난 조찬당회. 조찬당회는 전용 스트림 키라서 정규 예배 키와 같은 방송은 쓰지 않음"""
    reg = regular_sid(done)
    for b in done:
        if '조찬' in title_of(b) and sid_of(b) and sid_of(b) != reg:
            return b
    raise Pending('조찬당회 전용 스트림 키를 쓴 지난 방송을 찾지 못함')


def bind_jochan(vid, done):
    log('  스트림 키 연결')
    write('POST', f'/liveBroadcasts/bind?id={vid}&part=id,contentDetails&streamId={sid_of(jochan_sample(done))}')


def book_jochan(sun, done, live, up):
    """예약은 날짜마다 한 번만. 만든 뒤에 사용자가 지우거나 제목을 바꿔도 다시 만들지 않음.
    스트림 키까지 연결돼야 끝난 것으로 봄. 예약만 되고 연결이 안 됐으면 STATE['jochan']과 STATE['jochan_since']에 모두 남아 있음"""
    title, key = f'{date_str(sun)} 조찬당회', str(sun)
    if key in STATE['jochan']:
        since = STATE['jochan_since'].get(key)
        if not since:
            return
        vid = STATE['jochan'][key]
        b = next((b for b in live + up + done if b['id'] == vid), None)
        if not b:
            if NOW - datetime.fromisoformat(since) < URGENT_GRACE:
                raise Pending('방금 만든 예약이 아직 목록에 없음')
            return log('  예약이 지워져서 그만둠')
        if not sid_of(b):  # 이미 연결돼 있으면(직접 연결했거나 응답만 못 받음) 그대로 둠
            bind_jochan(vid, done)
    elif old := next((b for b in live + up + done if is_jochan_on(b, sun)), None):
        vid = old['id']
        log('  같은 날짜 예약이 이미 있음:', title_of(old))
        if vid in jochan_ids() and old in up:
            rename(vid, title)
        if old in up and not sid_of(old) and title_of(old) == title:  # 자동화가 만들다가 끊긴 예약
            bind_jochan(vid, done)
    else:
        last = jochan_sample(done)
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
        bind_jochan(vid, done)
    STATE['jochan'][key] = vid
    link = f'https://youtube.com/live/{vid}'
    write_file('jochan.txt', f'{title}\n{link}\n')
    event('jochan-' + key, '🔗 조찬당회 링크', f'{md(sun)} 카톡 07:10 예약하기\n{link}')


def jochan_thumb(sun):
    p = next(iter(images('조찬당회', sun.year)), os.path.join(ROOT, 'thumbs', 'jochan.jpg'))
    put_thumb(STATE['jochan'][str(sun)], p)


def jochan_sunday():
    """지금이 조찬당회를 예약할 때(부산 주일 전날 22:00 ~ 당일 08:00)면 그 주일"""
    now = NOW.astimezone(KST)
    sun = now.date() + timedelta(days=(6 - now.weekday()) % 7)
    if at(sun - timedelta(days=1), 22) <= NOW < at(sun, 8) and sunday_loc(sun) == '부산':
        return sun


def jochan_waiting():
    """아직 예약이나 스트림 키 연결이 끝나지 않은 조찬당회 주일"""
    sun = jochan_sunday()
    if sun and (str(sun) not in STATE['jochan'] or str(sun) in STATE['jochan_since']):
        return sun


def jochan(done, live, up):
    now = NOW.astimezone(KST)
    near = now.date() + timedelta(days=(6 - now.weekday()) % 7)
    if at(near - timedelta(days=1), 12) <= NOW < at(near, 8):  # 지역을 모르면 조찬당회인지 알 수 없어 예약이 조용히 빠지므로 토요일 낮부터 알림
        def known():
            if not sunday_loc(near):
                raise Pending('전도협회 달력에서 서울·부산을 알 수 없음')
        attempt(f'loc-{near}', at(near - timedelta(days=1), 12), f'{date_str(near)} 서울·부산 확인', known, None, '내일 조찬당회', timedelta(0), '확인 필요')
    if sun := jochan_sunday():
        due, key = at(sun - timedelta(days=1), 22), str(sun)
        since = datetime.fromisoformat(STATE['jochan_since'].get(key, NOW.isoformat()))
        if not attempt(f'jochan-{sun}', since, f'{date_str(sun)} 조찬당회 예약', lambda: book_jochan(sun, done, live, up), (due.date(), 'jochan-book'),
                       '조찬 키 연결' if key in STATE['jochan'] else '조찬당회 예약', URGENT_GRACE):
            STATE['jochan_since'][key] = since.isoformat()
        else:
            STATE['jochan_since'].pop(key, None)
            attempt(f'jochan-thumb-{sun}', due, f'{date_str(sun)} 조찬당회 썸네일', lambda: jochan_thumb(sun), (due.date(), 'jochan-thumb'), '조찬당회 썸네일')
    ids = jochan_ids()

    def finish(b):
        if b['status']['privacyStatus'] != 'private':
            set_privacy(b['id'], title_of(b), 'private')
        if add_to_playlist(find_playlist(JOCHAN_PLAYLIST), b['id'], title_of(b)):
            event('moved-' + b['id'], '📁 조찬당회 이동 완료', f'{md(day_of(b))} 비공개로 재생목록에 넣음', 'replay')

    def wait():
        raise Pending('방송이 아직 끝나지 않음')
    for b in done + live:
        if b['id'] not in ids or not b['snippet'].get('actualStartTime') or (ended(b) and NOW - ended(b) > timedelta(days=3)):
            continue
        due = at(day_of(b), 9, 10)
        if NOW >= due:
            attempt('jochan-end-' + b['id'], due, '조찬당회 비공개·재생목록 정리', (lambda: finish(b)) if ended(b) else wait, (day_of(b), 'jochan-end'), '조찬당회 정리')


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
PLAN_DAYS = 7  # 오늘 다음으로 며칠치 예정을 보여 줄지


def plan(d):
    """그날 할 일: {id: (시각, 이름)}"""
    w, sat, sun = d.weekday(), d.weekday() == 5, d.weekday() == 6
    out = {}
    svc = {2: '수요예배', 4: '금요기도회'}.get(w)
    if f'{d} {svc}' in skipped():
        svc = None
    if not sat:
        out['move'] = ('06:30', '새벽기도 재생목록 이동')
    if svc or sun:
        out['service'] = ('%02d:%02d' % SET_AT[svc or '구역공과'], f'{svc or "구역공과"} 제목·썸네일 설정')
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
    for name, e in SPECIAL.items():
        if e['start'].date() == d:
            out[special_task(e)] = (f'{special_due(name):%H:%M}', '특별 방송 제목·썸네일 설정' if e.get('nt') else f"특별 방송 {e['start']:%H:%M} 제목·썸네일 설정")  # 하루에 여럿이면 한 줄씩. 앱(monAll)이 이 id로 이름을 찾음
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
    for d in (today + timedelta(days=n) for n in range(PLAN_DAYS + 1)):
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
    elif NOW - datetime.fromisoformat(STATE['failed_since']) >= (URGENT_GRACE if urgent() else GRACE) and not any(
            items.get('login', {}).get('s') == 'fail' for items in days.values()):
        since = datetime.fromisoformat(STATE['failed_since']).astimezone(KST)
        days[str(today)]['login'] = {'s': 'fail', 'at': since.strftime('%H:%M'), 'label': '유튜브 연결',
                                     'why': '유튜브에 연결하지 못했어요. 실행 기록을 확인해 주세요', 'failed': stamp}
    keep = str(today - timedelta(days=MONITOR_DAYS - 1))
    days = {d: days[d] for d in sorted(days) if d >= keep}
    write_file('monitor.json', json.dumps({'days': days}, ensure_ascii=False, indent=1, sort_keys=True) + '\n')


# ---------- 실행 ----------
def load_state():
    p = os.path.join(ROOT, 'auto_state.json')
    STATE.clear()
    STATE.update(json.load(open(p, encoding='utf-8')) if os.path.exists(p) else {})
    STATE.pop('jochan_at', None)  # 방송 시작 알림에만 쓰던 값
    for k in ('slots', 'thumbs', 'kept', 'started', 'jochan', 'jochan_since', 'service_since', 'special', 'events', 'problems', 'blips', 'settled', 'boxes', 'made_sp', 'held', 'regs'):
        STATE.setdefault(k, {})


def save_state():
    """alerts.txt: 한 줄에 "id<탭>제목<탭>내용". 맥은 처음 보는 id만 알리고, 사라진 w- 알림(풀린 문제)은 지움"""
    for k in ('events', 'problems'):
        STATE[k] = {i: v for i, v in STATE[k].items() if NOW - datetime.fromisoformat(v['t']) < timedelta(days=1)}
    STATE['blips'] = {i: t for i, t in STATE['blips'].items() if NOW - datetime.fromisoformat(t) < timedelta(days=1)}
    STATE['special'] = {k: e for k, e in STATE['special'].items() if NOW - datetime.fromisoformat(e['start']) < timedelta(days=2)}
    for k in ('slots', 'thumbs', 'kept', 'started', 'jochan', 'jochan_since', 'settled', 'boxes', 'made_sp', 'held', 'regs'):
        STATE[k] = dict(list(STATE[k].items())[-60:])
    rows = [(i, v) for i, v in STATE['events'].items()] + [('w-' + i, v) for i, v in STATE['problems'].items()]
    clean = lambda s: s.replace('\t', ' ').replace('\\', '/').replace('\n', '\\n')
    write_file('alerts.txt', '# 맥 미리 알림용\n' + ''.join(f'{i}\t{clean(v["title"])}\t{clean(v["body"])}\n' for i, v in rows))
    write_file('auto_state.json', json.dumps(STATE, ensure_ascii=False, indent=1) + '\n')


def show_broadcasts(done, live, up):
    """(읽기 전용 실행용) 지금 방송 목록을 기록에 남김. 누구나 볼 수 있는 기록이라 id와 링크는 넣지 않음"""
    sids = []
    hm = lambda t: parse_t(t).astimezone(KST).strftime('%m-%d %H:%M') if t else '-'
    for name, bs in (('예정', up), ('방송 중', live), ('끝남', done[:20])):
        for b in bs:
            sn, cd = b['snippet'], b['contentDetails']
            if sid_of(b) not in sids:
                sids.append(sid_of(b))
            log(f'  <{name}> {public_title(b)} | {b["status"]["privacyStatus"]}/{b["status"].get("lifeCycleStatus")} | 키{sids.index(sid_of(b)) if sid_of(b) else "없음"} | 만듦 {hm(sn.get("publishedAt"))}'
                f' 예약 {hm(sn.get("scheduledStartTime"))} 시작 {hm(sn.get("actualStartTime"))} 끝 {hm(sn.get("actualEndTime"))} | 자동시작 {cd.get("enableAutoStart")} 자동종료 {cd.get("enableAutoStop")}')


def check_nas():
    """NAS가 30분마다 보내는 실행 신호가 끊겼는지. GitHub 실행 기록을 읽지 못하면 판단하지 않음"""
    now, tok, repo = NOW.astimezone(KST), os.environ.get('GITHUB_TOKEN'), os.environ.get('GITHUB_REPOSITORY')
    if not tok or not repo or not at(now.date(), 7) <= NOW < at(now.date(), 23, 50):
        return
    try:
        runs = http('GET', f'https://api.github.com/repos/{repo}/actions/workflows/live-automation.yml/runs?event=workflow_dispatch&branch=main&per_page=1',
                    headers={'Authorization': 'Bearer ' + tok, 'Accept': 'application/vnd.github+json'})['workflow_runs']
        last = parse_t(runs[0]['created_at'])
    except Exception as e:
        return log('  NAS 신호를 확인하지 못함:', str(e)[:200])

    def fresh():
        if NOW - last > timedelta(minutes=100):  # 세 번 연달아 안 올 때만. 한두 번 빠져도 GitHub 예약이 대신 돌림
            raise Pending('NAS 신호가 100분 넘게 없음')
    attempt('nas', NOW, 'NAS 신호', fresh, None, 'NAS 신호', timedelta(0), '끊김')


def note_names(live):
    """방송 중에 이름이 바뀐 때를 names.json에 적음. 끊지 않고 이어 간 방송(1강과 2강, 구역공과와 주일 1부)을 앱 편성표가 나눠 보여 줌.
    누구나 볼 수 있는 파일이라 공개 방송만 적음. 화면용이라 실패해도 자동화는 계속함"""
    try:
        p = os.path.join(ROOT, 'names.json')
        names = json.load(open(p, encoding='utf-8')) if os.path.exists(p) else {}
        for b in live:
            if b['status']['privacyStatus'] != 'public' or not b['snippet'].get('actualStartTime'):
                continue
            seen = names.setdefault(b['id'], [])
            if not seen or seen[-1][1] != title_of(b):
                seen.append([NOW.astimezone(KST).isoformat(timespec='seconds'), title_of(b)])
        write_file('names.json', json.dumps(dict(list(names.items())[-20:]), ensure_ascii=False, indent=1) + '\n')
    except Exception as e:
        log('names.json 저장 실패:', str(e)[:200])


def run():
    auth()
    done = sorted(broadcasts('completed'), key=lambda b: b['snippet'].get('actualEndTime', ''), reverse=True)
    live, up = broadcasts('active', 10), broadcasts('upcoming')
    if DRY:
        show_broadcasts(done, live, up)
    if os.environ.get('RESET_NEXT') == '1':
        return reset_next(done, up)
    note_names(live)
    load_special(up + live + done)
    move_regular(done, live)
    prepare_next(done, live, up)
    finish_special(done)
    arm_special(up)
    hold_copies(done, live, up)
    check_service(done, live, up)
    check_nas()
    now = NOW.astimezone(KST)
    if now.weekday() == 6 and at(now.date(), 6, 30) <= NOW < at(now.date(), 17):
        attempt(f'live-thumb-{now.date()}', at(now.date(), 6, 30), '주일 생방송 썸네일', lambda: sunday_live_thumb(live, up, done), (now.date(), 'live-thumb'), '주일 썸네일')
    sunday_replay(done, live)
    jochan(done, live, up)


def ask_retry():
    """아직 준비 중이거나 송출 시작을 기다리면 몇 초 뒤에 다시 실행할지 RETRY_FILE에 적음 (live-automation.yml이 읽음)"""
    p, sun, svc = os.environ.get('RETRY_FILE'), jochan_waiting(), service_waiting()
    STATE['service_since'] = {svc[0]: STATE['service_since'].get(svc[0], NOW.isoformat())} if svc else {}
    if not p or DRY:
        return
    waits = [60] if start_waiting() or any(NOW - datetime.fromisoformat(t) < BLIP for t in STATE['blips'].values()) else []
    if svc:
        age = NOW - datetime.fromisoformat(STATE['service_since'][svc[0]])
        waits.append(20 if age < URGENT_GRACE else 60 if svc[1] in EVENING or age < COPY_WAIT + GRACE else 300)  # 새벽기도는 밤새 기다릴 수 있어 2시간 뒤부터 5분마다 (유튜브 하루 사용량 때문)
    if sun:
        age = NOW - datetime.fromisoformat(STATE['jochan_since'].setdefault(str(sun), NOW.isoformat()))
        if age < JOCHAN_RETRY:
            waits.append(20 if age < URGENT_GRACE else 60)
    if waits:
        open(p, 'w').write(str(min(waits)))


def urgent():
    return jochan_waiting() or service_waiting() or start_waiting()


def main():
    if not os.environ.get('YT_REFRESH_TOKEN'):
        return log('비밀값(YT_REFRESH_TOKEN)이 아직 없어서 건너뜀. docs/automation-setup.md 참고')
    load_state()
    failed = STATE.pop('failed_since', None)
    ok = attempt('login', datetime.fromisoformat(failed) if failed else NOW, '유튜브 연결', run, grace=URGENT_GRACE if urgent() else GRACE)
    if not ok:
        STATE['failed_since'] = failed or NOW.isoformat()
        if 'login' in STATE['problems']:
            write_file('state.txt', f"error\n{STATE['problems']['login']['body']}\n")
    if os.environ.get('RESET_NEXT') != '1':
        ask_retry()
    save_state()
    try:
        if os.environ.get('RESET_NEXT') != '1':
            save_monitor(ok)
    except Exception as e:  # 확인 화면 때문에 자동화가 실패로 끝나지 않게
        log('monitor.json 저장 실패:', e)
    sys.exit(0 if ok else 1)


if __name__ == '__main__':
    main()
