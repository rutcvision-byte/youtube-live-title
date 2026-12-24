# 라이브 자동화 설정 (처음 한 번)

GitHub Actions가 약 15분마다 `scripts/automate.py`를 실행해요. 맥과 아이폰이 꺼져 있어도 돌아가요.
시각은 그 시각이 지난 뒤 첫 실행 때라는 뜻이고, GitHub 사정으로 몇 분~1시간쯤 늦을 수 있어요. 정각에 가깝게 돌리려면 NAS가 깨우게 해요 ([nas-setup.md](nas-setup.md)).

| 언제 | 하는 일 |
|---|---|
| 월~금, 주일 06:30 | 새벽기도 → "새벽, 수요, 금요기도회" 재생목록 |
| 이어서 수, 금, 주일 | 수요예배, 금요기도회, 구역공과 제목·썸네일 (직접 만든 예배 제목은 그대로) |
| 수 21:00, 금 22:30 | 수요예배, 금요기도회 → 같은 재생목록 |
| 매일 23:00 (금 제외) | 다음 날 새벽기도 제목·썸네일 (직접 만든 제목도 덮어씀) |
| 부산 주일 전날 토 22:00 | 조찬당회 예약, 링크 알림, 메모 저장 |
| 조찬당회 날 09:10 | 비공개 + "조찬당회 메시지" 재생목록 |
| 주일 17:00 | 1부·2부 다시보기 제목, 썸네일 + "주일 예배 다시보기" 재생목록 |

- 정규 예배는 새 방송을 만들지 않고 장비가 만든 예정 방송의 제목과 썸네일만 바꿔요.
- 일부 공개 방송은 직접 만든 것으로 보고 건드리지 않아요 (자동화가 만든 조찬당회만 예외).
- 정한 시각에서 1시간이 지나도 안 되면 한 번 알리고, 풀리면 그 알림을 지워요.
- 조찬당회 예약은 날짜마다 한 번만 만들어요. 지우거나 제목을 바꿔도 다시 만들지 않아요.
- 앱의 "자동화 확인"에서 오늘 할 일, 실패 기록, 최근 2주 결과를 볼 수 있어요 (`monitor.json`). 누구나 볼 수 있어서 방송 링크와 오류 원문은 넣지 않아요.

## 1. Google Cloud (지금 앱에 쓰는 클라이언트 ID가 있는 프로젝트)
1. API 및 서비스 → 라이브러리 → **Google Calendar API** 사용 설정 (YouTube Data API는 이미 켜져 있음)
2. OAuth 동의 화면 → 게시 상태를 **프로덕션**으로 (테스트 상태에서 받은 키는 7일 뒤 만료돼요. 프로덕션으로 바꾼 뒤 2번의 키를 새로 받으세요)
3. 사용자 인증 정보 → 지금 쓰는 웹 클라이언트 → 승인된 리디렉션 URI에
   `https://developers.google.com/oauthplayground` 추가 → 저장
   → **클라이언트 ID**와 **클라이언트 보안 비밀번호** 복사

## 2. 장기 로그인 키 받기 (refresh token)
1. https://developers.google.com/oauthplayground 열기
2. 오른쪽 위 톱니바퀴 → **Use your own OAuth credentials** 체크 → ID와 비밀번호 붙여넣기
3. 왼쪽 Step 1 입력칸에 아래를 그대로 넣고 **Authorize APIs**
   `https://www.googleapis.com/auth/youtube https://www.googleapis.com/auth/calendar.readonly`
4. **immanuelchurch237** 계정(채널)으로 로그인 → "확인되지 않은 앱" 경고가 나오면 고급 → 이동 → 허용
5. Step 2 → **Exchange authorization code for tokens** → **Refresh token** 복사

## 3. GitHub 비밀값
레포 Settings → Secrets and variables → Actions → New repository secret 세 개
- `YT_CLIENT_ID`
- `YT_CLIENT_SECRET`
- `YT_REFRESH_TOKEN`

## 4. 시험 실행
Actions → Live automation → Run workflow → dry_run에 `1` → 실행.
아무것도 바꾸지 않고 "할 일"만 기록에 보여줘요. 괜찮으면 그 뒤로는 자동으로 돌아요.

## 5. 맥 '미리 알림'으로 알림 받기 (iCloud로 아이폰에서도 울림)
터미널에서 한 줄 실행:

    curl -fsSL https://rutcvision-byte.github.io/youtube-live-title/mac/install.sh | bash

- "미리 알림을 제어하려고 합니다" 창이 뜨면 **허용** → 1분 뒤 시험 알림이 울리면 끝
- 10분마다 확인해서
  - 제목과 썸네일 설정이 모두 끝나면 "새벽기도 설정 완료 / 12. 24. (목) 제목·썸네일" (수요예배, 금요기도회, 구역공과도 같음. 직접 만든 제목을 그대로 둔 때는 보내지 않음)
  - 재생목록 이동이 끝나면 "새벽기도 이동 완료 / 12. 24. (목) 재생목록" (수요예배, 금요기도회, 주일 1부·2부 다시보기, 조찬당회도 같음)
  - 조찬당회를 예약하면 링크 알림, '메모' 앱에도 저장 (처음에 "메모를 제어하려고 합니다" 창이 뜨면 **허용**)
  - 문제가 있을 때만 "⚠️ 새벽기도 이동 안 됨" + 짧은 이유 (자세한 이유는 앱의 "자동화 확인"), 할 일 시각에서 20분이 지나도 자동화가 돌지 않으면 "⚠️ 자동화 늦어짐"(맥이 10분마다 확인해서 20~30분 뒤에 와요. 돌면 지워짐), 2시간 넘게 멈추면 "⚠️ 자동화 멈춤"
- swing2app 푸시로 받기: 같은 폴더(`JochanNotify`)에 `push.py`가 있으면 푸시(테스터 대상만)로 보내고, 푸시가 안 될 때만 미리 알림으로 와요. 푸시가 갔는지 확인하지 못한 때는 둘 다 올 수 있어요.
  - `push.py`는 이 레포에 없고 맥에만 둬요. DAILY25 앱의 파이썬을 함께 쓰므로 그 앱을 지우면 미리 알림으로 돌아가요.
  - 이미 온 푸시는 문제가 풀려도 지워지지 않아요. 미리 알림만 쓰려면 `push.py`를 지우면 돼요.
  - 푸시가 3대 이상에 갔다고 나오거나 받은 기기 수를 알 수 없으면 바로 경고하고, 그 뒤 알림은 미리 알림으로만 와요. 다시 켜려면 원인을 확인한 뒤 `~/Library/Application Support/SwingTestPush/stopped` 파일을 지워요.
- 앱의 **알림 설정**에서 설정 완료, 예배 이동, 주일 다시보기·조찬당회 이동 알림을 따로 끌 수 있어요. 조찬당회 링크와 ⚠️ 경고는 항상 와요.
  스위치 상태는 유튜브 채널의 비공개 재생목록 "앱 알림 설정 (지우지 마세요)" 설명에 저장돼요 (처음 끌 때 만들어짐). 지우면 알림이 모두 켜져요.
- 맥이 켜져 있어야 해요. 잠자기였다면 깨어날 때 확인하고, 꺼져 있으면 못 보내요.
- 기록: `~/Library/Application Support/JochanNotify/log.txt`
- 지우기: `launchctl bootout gui/$(id -u)/com.immanuel.jochan-notify; rm ~/Library/LaunchAgents/com.immanuel.jochan-notify.plist`

## 6. 조찬당회 링크 잠그기
이 저장소는 누구나 볼 수 있어서 조찬당회 링크를 그대로 적지 않아요. 잠근 링크는 암호를 가진 맥만 풀 수 있어요.
1. 5번의 설치 줄을 맥에서 한 번 더 실행 → 암호가 만들어지고 클립보드에 복사돼요 (다시 실행해도 같은 암호)
2. [비밀값 만들기](https://github.com/rutcvision-byte/youtube-live-title/settings/secrets/actions/new) → Name에 `JOCHAN_KEY`, Secret에 붙여넣기 → **Add secret**

- 하지 않아도 링크는 공개되지 않아요. 대신 알림에 링크가 없고 메모도 저장되지 않으니, 앱에 로그인해 예정 방송의 링크를 복사하세요.
- 암호는 채팅이나 이 저장소에 올리지 마세요. 맥을 바꾸면 새 맥에서 1, 2번을 다시 하세요.

## 썸네일
`예배자동화` 폴더의 README를 보세요.
