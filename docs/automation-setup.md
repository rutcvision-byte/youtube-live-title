# 라이브 자동화 설정 (처음 한 번)

GitHub Actions가 약 15분마다 `scripts/automate.py`를 실행해요. 맥과 아이폰이 꺼져 있어도 돌아가요.
시각은 그 시각이 지난 뒤 첫 실행 때라는 뜻이고, GitHub 사정으로 몇 분~1시간쯤 늦을 수 있어요.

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

## 5. 푸시로 알림 받기 (맥이 꺼져 있어도 옴)
기기 상세정보의 항목으로 보아 swing2app 앱의 푸시는 OneSignal로 나가는 것으로 보여요 (`check`로 확인). 자동화가 [OneSignal](https://documentation.onesignal.com/reference/push-notification)로 정해 둔 아이폰 1대에 직접 보내요. 회원 로그인은 필요 없어요.

1. GitHub 레포 → Settings → Secrets and variables → Actions → **New repository secret**으로 4개를 넣어요. 채팅이나 파일에는 적지 마세요.
   - `SWING_APP_ID`, `SWING_API_KEY`: swing2app에서 받은 app_id와 API 키. 키가 `os_v2_app_`으로 시작해야 푸시를 보낼 수 있어요
   - `PUSH_APP_ID`: swing2app 기기 상세정보의 `app_id`
   - `PUSH_DEVICE_ID`: 같은 화면에서 `app_id` 바로 위에 있는 `id` (맨 위의 `id`가 아니에요)
2. Actions → Live automation → Run workflow → push에 `check` → 실행. 보내지 않고 값이 맞는지만 확인해요.
3. 같은 곳에서 push에 `test` → 실행. 시험 푸시가 1건 와요.

- 기기 번호 하나가 아니면 보내지 않고 멈춰요. 전체로 보내는 기능은 없어요.
- 앱을 지웠다가 다시 깔면 기기 번호가 바뀔 수 있어요. 그때는 `PUSH_DEVICE_ID`를 새 값으로 바꿔 주세요.
- 푸시를 못 보내면 아래 6번의 맥이 대신 보내요. 갔는지 확인하지 못한 때는 둘 다 올 수 있어요.
- 자동화가 2시간 넘게 멈췄다는 경고와 조찬당회 링크 메모 저장은 계속 맥이 해요.
- 끄려면 `SWING_API_KEY` 비밀값을 지우면 돼요. 그러면 모든 알림을 맥이 보내요.

## 6. 맥으로 알림 받기 (5번이 안 될 때 대신 보내고, 메모도 저장)
터미널에서 한 줄 실행:

    curl -fsSL https://rutcvision-byte.github.io/youtube-live-title/mac/install.sh | bash

- "미리 알림을 제어하려고 합니다" 창이 뜨면 **허용** → 1분 뒤 시험 알림이 울리면 끝
- 10분마다 확인해서
  - 제목과 썸네일 설정이 모두 끝나면 "목요일 새벽기도 제목·썸네일 설정 완료" (수요예배, 금요기도회, 구역공과도 같음. 직접 만든 제목을 그대로 둔 때는 보내지 않음)
  - 재생목록 이동이 끝나면 "새벽기도 재생목록 이동 완료" (수요예배, 금요기도회, 주일 1부·2부 다시보기, 조찬당회도 같음)
  - 조찬당회를 예약하면 링크 알림, '메모' 앱에도 저장 (처음에 "메모를 제어하려고 합니다" 창이 뜨면 **허용**)
  - 문제가 있을 때만 "⚠️ … 안 됨" + 이유, 자동화가 2시간 넘게 멈추면 경고
- swing2app 푸시로 받기: 같은 폴더(`JochanNotify`)에 `push.py`가 있으면 푸시(테스터 대상만)로 보내고, 푸시가 안 될 때만 미리 알림으로 와요. 푸시가 갔는지 확인하지 못한 때는 둘 다 올 수 있어요.
  - `push.py`는 이 레포에 없고 맥에만 둬요. DAILY25 앱의 파이썬을 함께 쓰므로 그 앱을 지우면 미리 알림으로 돌아가요.
  - 이미 온 푸시는 문제가 풀려도 지워지지 않아요. 미리 알림만 쓰려면 `push.py`를 지우면 돼요.
- 앱의 **알림 설정**에서 설정 완료, 예배 이동, 주일 다시보기·조찬당회 이동 알림을 따로 끌 수 있어요. 조찬당회 링크와 ⚠️ 경고는 항상 와요.
  스위치 상태는 유튜브 채널의 비공개 재생목록 "앱 알림 설정 (지우지 마세요)" 설명에 저장돼요 (처음 끌 때 만들어짐). 지우면 알림이 모두 켜져요.
- 맥이 켜져 있어야 해요. 잠자기였다면 깨어날 때 확인하고, 꺼져 있으면 못 보내요.
- 기록: `~/Library/Application Support/JochanNotify/log.txt`
- 지우기: `launchctl bootout gui/$(id -u)/com.immanuel.jochan-notify; rm ~/Library/LaunchAgents/com.immanuel.jochan-notify.plist`

## 썸네일
`예배자동화` 폴더의 README를 보세요.
