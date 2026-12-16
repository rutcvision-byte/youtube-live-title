# 라이브 자동화 설정 (처음 한 번)

GitHub Actions가 매시간 `scripts/automate.py`를 실행해요. 맥과 아이폰이 꺼져 있어도 돌아가요.

하는 일
- 끝난 새벽기도, 수요예배, 금요기도회, 주일 새벽기도 → "새벽, 수요, 금요기도회" 재생목록에 추가
- 끝난 조찬당회 → 종료 15분 뒤(다음 실행 때) 비공개 + "조찬당회 메시지" 재생목록에 추가
- 다음 정규 예배(새벽 매일, 수요/금요 저녁) → 다음 방송을 만들거나 예정 방송 제목을 바꾸고 썸네일 넣기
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
아무것도 바꾸지 않고 "할 일"만 기록에 보여줘요. 괜찮으면 그 뒤로는 매시간 자동으로 돌아요.

## 5. 아이폰 단축어 (토요일 밤 10시 조찬당회 링크를 iMessage로)
단축어 앱 → 자동화 → 새로운 자동화 → **특정 시간** 22:00, 매주 토요일 → **즉시 실행**
1. 동작 "URL 콘텐츠 가져오기": `https://rutcvision-byte.github.io/youtube-live-title/jochan.txt`
2. 동작 "메시지 보내기": 내용 = URL 콘텐츠, 받는 사람 = 나

부산 주일이 아니면 "예약이 없어요" 문장이 와요.

## 썸네일
- 조찬당회: `thumbs/jochan.jpg`
- 정규 예배: 같은 예배의 지난 방송 썸네일을 그대로 다시 써요 (새벽과 주일 새벽은 같은 썸네일).
  따로 정하고 싶으면 `thumbs/새벽기도.jpg`, `thumbs/수요예배.jpg`, `thumbs/금요기도회.jpg`를 넣으면 그걸 써요.
