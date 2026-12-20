# 라이브 자동화 설정 (처음 한 번)

GitHub Actions가 30분마다 `scripts/automate.py`를 실행해요. 맥과 아이폰이 꺼져 있어도 돌아가요.

하는 일
- 끝난 새벽기도, 수요예배, 금요기도회, 주일 새벽기도 → "새벽, 수요, 금요기도회" 재생목록에 추가
- 끝난 조찬당회 → 종료 15분 뒤(다음 실행 때) 비공개 + "조찬당회 메시지" 재생목록에 추가
- 다음 정규 예배 → 장비가 쓰는 예정 방송의 제목과 썸네일만 바꿈 (새 방송은 만들지 않음, 아직 없으면 다음 실행 때 다시)
  (이미 그 날짜 제목이 들어간 예정 방송이 있으면 건드리지 않아요)
- 그 주 주일이 부산(임마누엘교회)이면 목요일부터 조찬당회 방송 예약 → 링크를 `jochan.txt`에 저장

## 1. Google Cloud (지금 앱에 쓰는 클라이언트 ID가 있는 프로젝트)
1. API 및 서비스 → 라이브러리 → **Google Calendar API** 사용 설정 (YouTube Data API는 이미 켜져 있음)
2. OAuth 동의 화면 → 게시 상태를 **프로덕션**으로 (테스트 상태면 7일마다 로그인이 풀려요)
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
아무것도 바꾸지 않고 "할 일"만 기록에 보여줘요. 괜찮으면 그 뒤로는 30분마다 자동으로 돌아요.

## 5. 맥 '미리 알림'으로 알림 받기 (iCloud로 아이폰에서도 울림)
터미널에서 한 줄 실행:

    curl -fsSL https://rutcvision-byte.github.io/youtube-live-title/mac/install.sh | bash

- "미리 알림을 제어하려고 합니다" 창이 뜨면 **허용** → 1분 뒤 시험 알림이 울리면 끝
- 10분마다 확인해서
  - 재생목록 이동 + 다음 방송 제목·썸네일 설정이 끝나면 "✅ … 재생목록 이동 + … 설정 완료" (썸네일이 빠지면 ⚠️)
  - 새벽 07:30, 수요 21:40까지 안 끝나면 "⚠️ … 아직 설정 안 됨" + 이유 (장비 방송 없음, 자동화 미실행, 오류)
  - 토요일 22시: 주일 새벽기도 설정 여부 알림 (부산 주일이면 조찬당회 링크)
  - 조찬당회 링크가 생기면 '메모' 앱에 "2026. 12. 20. 부산 조찬당회 링크" 메모(큰 제목 글씨)를 한 번 만들어요 (처음에 "메모를 제어하려고 합니다" 창이 뜨면 **허용**)
- 주일 새벽기도는 토요일 21:00 이후에 설정해요. 그때 장비 예정 방송 제목이 정규 예배 제목이 아니면(토요 행사 등 직접 만든 방송) 건드리지 않아요.
- 맥이 켜져 있어야 해요. 잠자기였다면 깨어날 때 확인하고, 꺼져 있으면 못 보내요.
- 기록: `~/Library/Application Support/JochanNotify/log.txt`
- 지우기: `launchctl bootout gui/$(id -u)/com.immanuel.jochan-notify; rm ~/Library/LaunchAgents/com.immanuel.jochan-notify.plist`

## 썸네일
- 조찬당회: `thumbs/jochan.jpg`
- 정규 예배: 같은 예배의 지난 방송 썸네일을 그대로 다시 써요 (새벽과 주일 새벽은 같은 썸네일).
  따로 정하고 싶으면 `thumbs/새벽기도.jpg`, `thumbs/수요예배.jpg`, `thumbs/금요기도회.jpg`를 넣으면 그걸 써요.
