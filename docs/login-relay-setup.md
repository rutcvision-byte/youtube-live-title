# 앱 로그인 중계 설정 (처음 한 번)

앱이 1시간마다 구글 로그인을 다시 묻지 않게 해요. 맥에서 하는 게 편해요.

## 1. 장기 로그인 키 준비
자동화용 키(`YT_REFRESH_TOKEN`)를 프로덕션 상태에서 새로 받아 보관해 두었다면 그 키를 같이 쓰고 2번으로 넘어가세요.

1. [게시 상태](https://console.cloud.google.com/auth/audience)가 **프로덕션**인지 확인 (테스트면 7일마다 끊겨요)
2. [사용자 인증 정보](https://console.cloud.google.com/auth/clients)에서 앱에 쓰는 웹 클라이언트 열기 → **클라이언트 ID**와 **보안 비밀번호** 복사
   (예전 비밀번호가 안 보이면 새 비밀번호를 추가하세요. 예전 것은 자동화가 쓰고 있으니 지우지 마세요.)
3. [OAuth Playground](https://developers.google.com/oauthplayground) → 오른쪽 위 톱니바퀴 → **Use your own OAuth credentials** → 위 두 값 붙여넣기
4. 왼쪽 Step 1 입력칸에 `https://www.googleapis.com/auth/youtube` → **Authorize APIs** → 계정 선택에서 두 번째 **임마누엘교회 Immanuel Church**
5. Step 2 → **Exchange authorization code for tokens** → **Refresh token** 복사

## 2. 중계 만들기
1. [script.new](https://script.new) 열기 → 이름을 "앱 로그인 중계"로
2. 있던 내용을 지우고 [Code.gs](https://raw.githubusercontent.com/rutcvision-byte/youtube-live-title/main/relay/Code.gs) 내용을 전부 붙여넣고 저장
3. 왼쪽 톱니바퀴(프로젝트 설정) → 맨 아래 **스크립트 속성** 세 개 추가 → 저장
   - `CLIENT_ID`
   - `CLIENT_SECRET`
   - `REFRESH_TOKEN`
4. 편집기로 돌아와 함수 `setup` 선택 → **실행** → 권한 허용
   → 실행 로그에 **채널 이름**과 **앱 비밀번호**가 나와요. 채널이 맞는지 확인하고 비밀번호를 복사
5. **배포 → 새 배포 → 웹 앱** → 실행 계정 **나**, 액세스 권한 **모든 사용자** → 배포 → **웹 앱 URL** 복사

## 3. 앱에 넣기 (기기마다 한 번)
앱 맨 아래 **로그인 유지 설정** → 웹 앱 URL과 앱 비밀번호 붙여넣기 → **연결**

## 알아둘 점
- 중계가 연결된 동안에는 "다른 계정으로"가 보이지 않아요. 연결을 끊으려면 **로그인 유지 설정 → 연결 끊기**를 두 번 누르세요.
- 앱 비밀번호를 아는 사람은 채널을 바꿀 수 있어요. 카톡방 같은 곳에 올리지 마세요.
- 기기를 잃어버렸으면 스크립트 속성 `APP_KEY`를 지우고 `setup`을 다시 실행하세요. 비밀번호가 바뀌어 예전 것은 바로 막혀요. (이미 받아 둔 로그인은 최대 1시간 남아요.)
- 중계가 안 되면 앱이 알려 주고, 로그인 버튼을 다시 누르면 예전처럼 구글 로그인으로 들어가요.
