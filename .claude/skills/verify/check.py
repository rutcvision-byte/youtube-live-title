#!/usr/bin/env python3
"""scripts/automate.py를 가짜 유튜브로 시험함. 인터넷, 로그인 키, 실제 채널을 전혀 쓰지 않음.

실행: python3 .claude/skills/verify/check.py          (전부)
      python3 .claude/skills/verify/check.py 조찬당회   (이름에 이 말이 든 것만)
"""
import contextlib, copy, importlib.util, io, json, os, re, shutil, subprocess, sys, tempfile, traceback, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone

sys.dont_write_bytecode = True
REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
KST = timezone(timedelta(hours=9))
REG, JO = 'key-regular', 'key-jochan'
PL = {'새벽, 수요, 금요기도회': 'PLreg', '조찬당회 메시지': 'PLjo', '주일 예배 다시보기': 'PLsun'}
for k in ('DRY_RUN', 'RESET_NEXT', 'REGULAR_PLAYLIST', 'JOCHAN_PLAYLIST', 'SUNDAY_PLAYLIST', 'JOCHAN_PRIVACY', 'JOCHAN_KEY'):
    os.environ.pop(k, None)
os.environ.update(YT_CLIENT_ID='x', YT_CLIENT_SECRET='x', YT_REFRESH_TOKEN='x')


def no_network(*a, **k):
    raise AssertionError('시험 중에 실제 인터넷에 접속하려고 했음')


urllib.request.urlopen = no_network


def t(s):
    """'2026-12-30 06:30' (KST) → UTC"""
    return datetime.strptime(s, '%Y-%m-%d %H:%M').replace(tzinfo=KST).astimezone(timezone.utc)


class World:
    """가짜 유튜브 채널 + 임시 폴더에 복사한 저장소"""

    def __init__(self, tmp, cities=None):
        spec = importlib.util.spec_from_file_location('automate', os.path.join(REPO, 'scripts', 'automate.py'))
        self.m = m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        self.root, self.b, self.writes, self.thumbs, self.fail, self.out, self.logs = tmp, {}, [], {}, None, '', ''
        self.pl = {i: [] for i in PL.values()}
        shutil.copytree(os.path.join(REPO, m.IMG_DIR), os.path.join(tmp, m.IMG_DIR))
        shutil.copytree(os.path.join(REPO, 'thumbs'), os.path.join(tmp, 'thumbs'))
        ev = ''.join('BEGIN:VEVENT\nDTSTART;VALUE=DATE:%s\nDTEND;VALUE=DATE:%s\nSUMMARY:%s예배\nEND:VEVENT\n' % (
            d.replace('-', ''), (t(d + ' 12:00') + timedelta(days=1)).strftime('%Y%m%d'), c) for d, c in (cities or {}).items())
        open(os.path.join(tmp, 'calendar.ics'), 'w', encoding='utf-8').write('BEGIN:VCALENDAR\n' + ev + 'END:VCALENDAR\n')
        m.ROOT, m.http, m.auth = tmp, self.http, self.auth
        m.shrink = lambda p: ('IMG:' + os.path.basename(p)).encode()

    def auth(self):
        if self.fail == 'login':
            raise urllib.error.HTTPError('https://oauth2', 400, 'bad', {}, None)
        self.m.TOKEN = 'fake'

    def add(self, vid, title, status, start=None, end=None, sid=REG, privacy='public', sched=None):
        z = lambda s: t(s).strftime('%Y-%m-%dT%H:%M:%SZ')
        sn = {'title': title, 'description': 'desc', 'categoryId': '29', 'thumbnails': {'high': {'url': 'https://i/' + vid}}}
        for k, v in (('actualStartTime', start), ('actualEndTime', end), ('scheduledStartTime', sched)):
            if v:
                sn[k] = z(v)
        self.b[vid] = {'id': vid, 'st': status, 'snippet': sn, 'status': {'privacyStatus': privacy},
                       'contentDetails': {'boundStreamId': sid, 'enableAutoStart': True, 'enableAutoStop': True}}

    def finish(self, vid, end):
        self.b[vid]['st'] = 'completed'
        self.b[vid]['snippet']['actualEndTime'] = t(end).strftime('%Y-%m-%dT%H:%M:%SZ')

    def http(self, method, url, body=None, headers=None, raw=False):
        u = urllib.parse.urlparse(url)
        q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
        p = u.path.split('/')[-1] if 'bind' not in u.path else 'bind'
        if self.fail and self.fail == f'{method} {p}':
            raise RuntimeError(f'{method} {url.split("?")[0]} → 404: 비밀-오류원문')
        if self.fail == f'이상한 오류 {method} {p}':
            raise ValueError('비밀-예상 못한 오류')
        if raw:
            return b'IMG:old'
        if method != 'GET':
            self.writes.append((method, p, q.get('videoId') or q.get('id') or (body or {}).get('id') if p != 'playlistItems' else body['snippet']['resourceId']['videoId']))
        if method == 'GET' and p == 'liveBroadcasts':
            return {'items': [copy.deepcopy(b) for b in self.b.values() if b['st'] == q['broadcastStatus']]}
        if method == 'GET' and p == 'videos':
            return {'items': [copy.deepcopy(self.b[q['id']])]}
        if method == 'GET' and p == 'playlists':
            return {'items': [{'id': i, 'snippet': {'title': n, 'description': ''}} for n, i in PL.items()]}
        if method == 'GET' and p == 'playlistItems':
            return {'items': [1] * (q['videoId'] in self.pl[q['playlistId']])}
        if method == 'POST' and p == 'playlistItems':
            self.pl[body['snippet']['playlistId']].append(body['snippet']['resourceId']['videoId'])
            return {'id': 'item'}
        if method == 'PUT' and p == 'videos':
            for k in ('snippet', 'status'):
                self.b[body['id']][k].update(body.get(k, {}))
            return {}
        if method == 'POST' and p == 'set':
            self.thumbs[q['videoId']] = body.decode()
            return {}
        if method == 'POST' and p == 'liveBroadcasts':
            vid = f'new_Secret{len(self.b)}'
            self.b[vid] = {'id': vid, 'st': 'upcoming', 'snippet': {**body['snippet'], 'categoryId': '29'}, 'status': body['status'], 'contentDetails': dict(body['contentDetails'])}
            return {'id': vid}
        if method == 'POST' and p == 'bind':
            self.b[q['id']]['contentDetails']['boundStreamId'] = q['streamId']
            return {}
        raise AssertionError(f'가짜 유튜브가 모르는 요청: {method} {url} (check.py의 http에 추가하세요)')

    def run(self, when, dry=False, code=0):
        """그 시각에 자동화를 한 번 실행하고, 이번에 유튜브를 바꾼 요청을 돌려줌"""
        self.m.NOW, self.m.DRY, self.writes = t(when), dry, []
        self.m.RESULTS.clear()
        self.m.BOOKED.clear()
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            try:
                self.m.main()
            except SystemExit as e:
                got = e.code
        self.out = buf.getvalue()
        self.logs += self.out
        assert got == code, f'종료 코드 {got} (기대 {code})\n{self.out}'
        assert '저장 실패' not in self.out, self.out
        return self.writes

    def title(self, vid):
        return self.b[vid]['snippet']['title']

    def read(self, name):
        p = os.path.join(self.root, name)
        return open(p, encoding='utf-8').read() if os.path.exists(p) else ''


def eq(got, want, what):
    assert got == want, f'{what}\n     기대: {want!r}\n     실제: {got!r}'


def last_wed(w):
    """지난 수요예배 (2026년 그림이 없으면 이 방송의 썸네일을 다시 씀)"""
    w.add('wed0', '2026. 12. 23. 수요예배', 'completed', '2026-12-23 19:30', '2026-12-23 20:40')
    w.pl['PLreg'].append('wed0')


def weekday(w):
    """2026-12-30(수) 아침: 새벽기도가 끝났고 장비가 다음 방송을 지난 제목으로 만들어 둔 상태"""
    last_wed(w)
    w.add('dawn', '2026. 12. 30. (수) 새벽기도', 'completed', '2026-12-30 05:00', '2026-12-30 06:10')
    w.add('next', '2026. 12. 30. (수) 새벽기도', 'upcoming')


# ---------- 시험 ----------
def 정한_시각_전에는_아무것도_안_함(w):
    weekday(w)
    eq(w.run('2026-12-30 06:20'), [], '06:30 전에 유튜브를 바꿈')


def 수요일_아침_이동과_설정_그리고_다시_실행(w):
    weekday(w)
    w.run('2026-12-30 06:31')
    eq(w.pl['PLreg'], ['wed0', 'dawn'], '새벽기도 재생목록')
    eq(w.title('next'), '2026. 12. 30. 수요예배', '수요예배 제목')
    assert 'next' in w.thumbs, '썸네일을 올리지 않음'
    eq(w.run('2026-12-30 06:41'), [], '다시 실행했더니 같은 일을 또 함')


def 직접_만든_예배_제목은_그대로(w):
    weekday(w)
    w.b['next']['snippet']['title'] = '성탄 특별 수요예배 - 찬양의 밤'
    w.run('2026-12-30 06:31')
    eq(w.title('next'), '성탄 특별 수요예배 - 찬양의 밤', '직접 만든 제목을 덮어씀')


def 밤_11시_새벽기도는_덮어쓰고_새해로_넘어감(w):
    w.add('dawn', '2026. 12. 31. (목) 새벽기도', 'completed', '2026-12-31 05:00', '2026-12-31 06:10')
    w.add('next', '아무 제목', 'upcoming')
    w.run('2026-12-31 23:01')
    eq(w.title('next'), '2027. 1. 1. (금) 새벽기도', '새해 첫 새벽기도 제목')
    eq(w.b['next']['status']['privacyStatus'], 'public', '공개 범위')


def 일부공개와_다른_스트림키는_안_건드림(w):
    weekday(w)
    w.b['next']['status']['privacyStatus'] = 'unlisted'
    w.add('other', '2026. 12. 30. (수) 새벽기도', 'upcoming', sid='key-other')
    w.run('2026-12-30 06:31')
    assert not {x[2] for x in w.writes} & {'next', 'other'}, f'건드리면 안 되는 방송을 바꿈: {w.writes}'


def 방송_중이면_기다리고_1시간_뒤_경고_풀리면_지움(w):
    last_wed(w)
    w.add('old', '2026. 12. 29. (화) 새벽기도', 'completed', '2026-12-29 05:00', '2026-12-29 06:10')
    w.pl['PLreg'].append('old')
    w.add('dawn', '2026. 12. 30. (수) 새벽기도', 'active', '2026-12-30 05:00')
    eq(w.run('2026-12-30 06:31'), [], '방송 중인데 바꿈')
    assert '⚠️' not in w.read('alerts.txt'), '너무 일찍 경고함'
    w.run('2026-12-30 07:31')
    assert '⚠️ 새벽기도 이동 안 됨' in w.read('alerts.txt'), '1시간이 지났는데 경고가 없음'
    w.finish('dawn', '2026-12-30 07:40')
    w.add('next', '2026. 12. 30. (수) 새벽기도', 'upcoming')
    w.run('2026-12-30 07:51')
    assert '⚠️' not in w.read('alerts.txt'), '풀린 경고가 남아 있음'
    eq(w.title('next'), '2026. 12. 30. 수요예배', '늦게라도 제목 설정')


def 예정_방송이_없으면_만들지_않고_경고(w):
    weekday(w)
    del w.b['next']
    w.run('2026-12-30 07:31')
    eq(len(w.b), 2, '정규 예배 방송을 새로 만듦')
    assert '⚠️ 수요예배 설정 안 됨' in w.read('alerts.txt'), '예정 방송이 없는데 경고가 없음'


def 재생목록_확인이_실패하면_중복으로_넣지_않음(w):
    weekday(w)
    w.fail = 'GET playlistItems'
    w.run('2026-12-30 06:31')
    eq(w.pl['PLreg'], ['wed0'], '확인도 못 했는데 넣음')
    w.fail = None
    w.run('2026-12-30 06:41')
    w.run('2026-12-30 06:51')
    eq(w.pl['PLreg'], ['wed0', 'dawn'], '복구 뒤 한 번만 들어가야 함')


def 로그인_실패는_실패로_끝나고_복구되면_이어서_함(w):
    weekday(w)
    w.fail = 'login'
    eq(w.run('2026-12-30 06:31', code=1), [], '로그인 실패인데 바꿈')
    w.run('2026-12-30 07:41', code=1)
    assert '⚠️ 유튜브 연결 안 됨' in w.read('alerts.txt'), '로그인 실패 경고가 없음'
    w.fail = None
    w.run('2026-12-30 07:51')
    assert '유튜브 연결 안 됨' not in w.read('alerts.txt'), '복구됐는데 경고가 남음'
    eq(w.title('next'), '2026. 12. 30. 수요예배', '복구 뒤 설정')


def sunday(w):
    w.add('dawn', '2027. 1. 3. 주일 새벽기도', 'completed', '2027-01-03 05:00', '2027-01-03 06:10')
    w.pl['PLreg'].append('dawn')


def 주일_연속_예배_생방송과_다시보기(w):
    sunday(w)
    w.add('p1', '2027. 1. 3. 주일 새벽기도', 'upcoming')
    w.run('2027-01-03 06:31')
    eq(w.title('p1'), '[4K LIVE] 2027. 1. 3. 임마누엘교회(부산) - 구역공과', '구역공과 제목')
    w.b['p1'].update(st='completed')
    w.b['p1']['snippet'].update(title='[4K LIVE] 2027. 1. 3. 임마누엘교회(부산) - 주일 1부', actualStartTime='2027-01-03T01:00:00Z', actualEndTime='2027-01-03T03:20:00Z')
    w.add('p2', '[4K LIVE] 2027. 1. 3. 임마누엘교회(부산) - 주일 2부', 'active', '2027-01-03 13:50')
    w.run('2027-01-03 14:01')
    eq(w.thumbs['p2'], w.thumbs['p1'], '같은 날 생방송 썸네일이 서로 다름')
    w.finish('p2', '2027-01-03 15:30')
    eq([x for x in w.run('2027-01-03 16:50') if x[1] == 'playlistItems'], [], '17:00 전에 다시보기로 옮김')
    w.run('2027-01-03 17:01')
    eq((w.title('p1'), w.title('p2')), ('2027. 1. 3. 구역공과, 주일 1부 다시보기', '2027. 1. 3. 주일 2부 다시보기'), '다시보기 제목')
    eq(w.pl['PLsun'], ['p1', 'p2'], '다시보기 재생목록')
    assert w.thumbs['p1'] != w.thumbs['p2'], '1부와 2부 다시보기 썸네일이 같음'
    eq([x for x in w.run('2027-01-03 17:11') if x[2] in ('p1', 'p2')], [], '다시 실행했더니 또 바꿈')


def 이부_제목을_안_바꾸면_추측하지_않고_경고(w):
    sunday(w)
    for v, a, b in (('p1', '10:00', '12:20'), ('p2', '13:50', '15:30')):
        w.add(v, '[4K LIVE] 2027. 1. 3. 임마누엘교회(부산) - 구역공과', 'completed', '2027-01-03 ' + a, '2027-01-03 ' + b)
    w.run('2027-01-03 18:01')
    eq(w.pl['PLsun'], ['p1'], '2부인지 모르는데 옮김')
    assert '정리 안 됨\t같은 제목 방송이 2개' in w.read('alerts.txt'), '경고가 없음'


def 부산_조찬당회_예약은_한_번_끝나면_비공개(w):
    w.add('dawn', '2027. 1. 1. (금) 새벽기도', 'completed', '2027-01-01 05:00', '2027-01-01 06:10')
    w.add('jo0', '2026. 12. 6. 조찬당회', 'completed', '2026-12-06 07:20', '2026-12-06 08:40', sid=JO, privacy='private', sched='2026-12-06 07:20')
    w.run('2027-01-02 21:50')
    eq([v for v in w.b if v.startswith('new')], [], '22:00 전에 예약함')
    w.run('2027-01-02 22:01')
    new = [v for v in w.b if v.startswith('new')]
    eq(len(new), 1, '조찬당회 예약 개수')
    b = w.b[new[0]]
    eq((b['snippet']['title'], b['snippet']['scheduledStartTime'], b['status']['privacyStatus'], b['contentDetails']['boundStreamId']),
       ('2027. 1. 3. 조찬당회', '2027-01-02T22:20:00Z', 'unlisted', JO), '조찬당회 예약 내용')
    assert '2027. 1. 3. 조찬당회' in w.read('jochan.txt'), '링크 파일이 없음'
    assert new[0] in w.thumbs, '조찬당회 썸네일이 없음'
    saved = w.b.pop(new[0])
    w.run('2027-01-02 22:11')
    eq([v for v in w.b if v.startswith('new')], [], '지운 예약을 다시 만듦')
    w.b[new[0]] = saved
    saved['snippet']['actualStartTime'] = '2027-01-02T22:20:00Z'
    w.finish(new[0], '2027-01-03 08:40')
    w.run('2027-01-03 09:11')
    eq(saved['status']['privacyStatus'], 'private', '끝난 조찬당회 공개 범위')
    eq(w.pl['PLjo'], new, '조찬당회 재생목록')


def 조찬당회_링크는_어디에도_그대로_남지_않음(w):
    """예약 → 썸네일 실패와 복구 → 방송이 늦게 끝남 → 정리까지, 공개되는 파일과 실행 기록을 전부 확인"""
    def leak(when):
        for f in ('jochan.txt', 'jochan_ids.txt', 'alerts.txt', 'auto_state.json', 'monitor.json', 'next.txt', 'state.txt'):
            assert 'new_Secret' not in w.read(f), f'{when}: {f}에 조찬당회 id가 그대로 있음'
        assert 'new_Secret' not in w.logs, f'{when}: 실행 기록에 조찬당회 id가 그대로 있음'
    for key in ('', 'test-key'):
        os.environ['JOCHAN_KEY'] = key
        w.b.clear()
        for f in ('jochan.txt', 'jochan_ids.txt', 'alerts.txt', 'auto_state.json', 'monitor.json'):
            if os.path.exists(os.path.join(w.root, f)):
                os.remove(os.path.join(w.root, f))
        w.add('dawn', '2027. 1. 1. (금) 새벽기도', 'completed', '2027-01-01 05:00', '2027-01-01 06:10')
        w.add('jo0', '2026. 12. 6. 조찬당회', 'completed', '2026-12-06 07:20', '2026-12-06 08:40', sid=JO, privacy='private')
        w.fail = 'POST set'
        w.run('2027-01-02 22:01')
        leak('예약')
        new = next(v for v in w.b if v.startswith('new'))
        line = w.read('jochan.txt').splitlines()[1]
        if key:
            got = subprocess.run(['openssl', 'enc', '-d', '-aes-256-cbc', '-md', 'sha256', '-pbkdf2', '-iter', '200000', '-a', '-A', '-pass', 'env:JOCHAN_KEY'],
                                 input=line[4:].encode(), capture_output=True, check=True).stdout.decode()
            eq((line[:4], got), ('enc:', 'https://youtube.com/live/' + new), '잠근 링크를 풀었을 때')
        else:
            assert '앱에서' in line and '앱에서' in w.read('alerts.txt'), '키가 없을 때 안내가 없음'
        w.fail = None
        w.run('2027-01-02 22:11')
        assert new in w.thumbs, '실패한 썸네일을 다시 올리지 않음'
        del w.thumbs[new]
        w.b[new]['st'] = 'active'
        w.b[new]['snippet']['actualStartTime'] = '2027-01-02T22:20:00Z'
        w.run('2027-01-03 10:20')
        assert '⚠️ 조찬당회 정리 안 됨' in w.read('alerts.txt'), '늦게 끝나는데 경고가 없음'
        leak('경고')
        w.finish(new, '2027-01-03 10:25')
        w.run('2027-01-03 10:31', dry=True)
        leak('읽기만 모드')
        w.run('2027-01-03 10:31')
        eq(w.b[new]['status']['privacyStatus'], 'private', '끝난 조찬당회 공개 범위')
        leak('정리')
    del os.environ['JOCHAN_KEY']


def 스트림_키_연결이_실패하면_다시_하고_3분_뒤_경고(w):
    w.add('dawn', '2027. 1. 1. (금) 새벽기도', 'completed', '2027-01-01 05:00', '2027-01-01 06:10')
    w.add('jo0', '2026. 12. 6. 조찬당회', 'completed', '2026-12-06 07:20', '2026-12-06 08:40', sid=JO, privacy='private')
    w.fail = 'POST bind'
    w.run('2027-01-02 22:01')
    assert not w.read('jochan.txt') and '⚠️' not in w.read('alerts.txt'), '연결 전에 링크를 알리거나 너무 일찍 경고함'
    w.run('2027-01-02 22:05')
    assert '⚠️ 조찬 키 연결 안 됨' in w.read('alerts.txt'), '3분이 지났는데 경고가 없음'
    w.fail = None
    w.run('2027-01-02 22:06')
    new = [v for v in w.b if v.startswith('new')]
    eq((len(new), w.b[new[0]]['contentDetails'].get('boundStreamId')), (1, JO), '예약 개수와 스트림 키')
    assert '⚠️' not in w.read('alerts.txt') and '조찬당회 링크 예약' in w.read('alerts.txt'), '연결된 뒤의 알림'
    assert 'new_Secret' not in w.logs + w.read('auto_state.json') + w.read('jochan_ids.txt') + w.read('alerts.txt') + w.read('jochan.txt'), 'id가 그대로 남음'


def 직접_만든_조찬당회_예약도_id를_남기지_않음(w):
    w.add('dawn', '2027. 1. 1. (금) 새벽기도', 'completed', '2027-01-01 05:00', '2027-01-01 06:10')
    w.add('new_Secret', '2027. 1. 3. 조찬당회', 'upcoming', sid=JO, privacy='unlisted')
    w.run('2027-01-02 22:01')
    eq(len(w.b), 2, '이미 있는데 또 예약함')
    assert 'new_Secret' in w.thumbs and 'new_Secret' not in w.read('auto_state.json') + w.logs, 'id가 그대로 남음'


def 예전에_그대로_적은_조찬당회_id도_알아봄(w):
    open(os.path.join(w.root, 'jochan_ids.txt'), 'w').write('oldid\n')
    w.add('oldid', '2027. 1. 3. 조찬당회', 'completed', '2027-01-03 07:20', '2027-01-03 08:40', sid=JO, privacy='unlisted')
    w.add('user', '2027. 1. 3. 다른 모임', 'completed', '2027-01-03 07:20', '2027-01-03 08:40', sid=JO, privacy='unlisted')
    w.run('2027-01-03 09:11')
    eq((w.b['oldid']['status']['privacyStatus'], w.b['user']['status']['privacyStatus']), ('private', 'unlisted'), '예전 방식 예약과 사용자 방송')


def 서울_주일에는_조찬당회를_예약하지_않음(w):
    w.add('dawn', '2027. 1. 8. (금) 새벽기도', 'completed', '2027-01-08 05:00', '2027-01-08 06:10')
    w.add('jo0', '2026. 12. 6. 조찬당회', 'completed', '2026-12-06 07:20', '2026-12-06 08:40', sid=JO, privacy='private')
    w.run('2027-01-09 22:01')
    eq([v for v in w.b if v.startswith('new')], [], '서울 주일인데 예약함')


def 읽기만_모드는_아무것도_안_바꿈(w):
    weekday(w)
    before = json.dumps(w.b, sort_keys=True)
    eq(w.run('2026-12-30 06:31', dry=True), [], 'DRY_RUN인데 바꿈')
    eq((json.dumps(w.b, sort_keys=True), w.read('auto_state.json')), (before, ''), 'DRY_RUN인데 흔적이 남음')


def 공개_화면에_링크와_직접_만든_제목과_오류원문이_없음(w):
    weekday(w)
    w.add('now', '비밀 제목', 'active', '2026-12-30 06:00')
    for fail in ('POST playlistItems', '이상한 오류 POST playlistItems'):
        w.fail = fail
        w.run('2026-12-30 07:31')
        s = w.read('monitor.json')
        assert s.count('"fail"') >= 2, '실패가 화면에 안 나옴'
        for bad in ('dawn', '비밀', 'googleapis', 'http'):
            assert bad not in s, f'monitor.json에 "{bad}"가 들어감'


def 앱_버전_두_곳이_같음(w):
    v = open(os.path.join(REPO, 'version.txt'), encoding='utf-8').read().strip()
    m = re.search(r"const VERSION = '([^']+)'", open(os.path.join(REPO, 'index.html'), encoding='utf-8').read())
    eq(m.group(1), v, 'index.html의 VERSION과 version.txt가 다름')


CITIES = {'2027-01-03': '부산', '2027-01-10': '서울'}
TESTS = [f for f in list(globals().values()) if callable(f) and re.match(r'[가-힣]', getattr(f, '__name__', ''))]


def main():
    want = sys.argv[1] if len(sys.argv) > 1 else ''
    tests = [f for f in TESTS if want in f.__name__]
    bad = 0
    for f in tests:
        with tempfile.TemporaryDirectory() as d:
            w = None
            try:
                w = World(d, CITIES)
                f(w)
                print('✅', f.__name__.replace('_', ' '))
            except Exception as e:
                bad += 1
                print('❌', f.__name__.replace('_', ' '), '\n    ', e if isinstance(e, AssertionError) else traceback.format_exc())
                if w and w.out:
                    print('     --- 마지막 실행 기록\n     ' + w.out.strip().replace('\n', '\n     '))
    print(f'\n{len(tests) - bad}/{len(tests)} 통과')
    sys.exit(1 if bad or not tests else 0)


if __name__ == '__main__':
    main()
