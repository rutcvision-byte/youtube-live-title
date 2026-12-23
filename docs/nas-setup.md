# NAS가 정각에 자동화 깨우기 (시놀로지, 처음 한 번)

GitHub의 예약 실행은 몇십 분씩 늦을 수 있어서, 늘 켜져 있는 NAS가 매일 06:30~23:50 사이 10분마다 "지금 실행해" 신호를 보내요.
무엇을 할지는 GitHub의 `scripts/automate.py`가 정하므로, 할 일 시각이 10분 단위로 바뀌어도 NAS는 고칠 것이 없어요. NAS가 꺼져 있으면 GitHub 예약이 예비로 돌아요.

## 1. GitHub 키 만들기
1. [키 만들기 화면](https://github.com/settings/personal-access-tokens/new?name=NAS-live-automation&expires_in=365&actions=write)을 열어요. 이름, 만료일(365일), 권한이 미리 채워져 있어요.
2. Repository access → **Only select repositories** → `youtube-live-title`만 선택
3. Permissions에 **Actions: Read and write**가 있는지 확인 (Metadata: Read-only는 자동으로 붙어요. 다른 권한은 넣지 않아요)
4. **Generate token** → `github_pat_`로 시작하는 키 복사. 이 화면을 닫으면 다시 볼 수 없어요. 채팅이나 이 레포에는 올리지 마세요.

## 2. NAS에 예약 작업 넣기
1. DSM → 제어판 → 지역 옵션에서 시간대가 **서울(GMT+09:00)** 인지 확인
2. 제어판 → **작업 스케줄러** → 생성 → 예약된 작업 → **사용자 정의 스크립트**
3. 일반: 작업 이름 `방송 자동화 깨우기`
4. 스케줄: **매일**, 첫 실행 시간 **06:30**, 빈도 **10분마다**, 마지막 실행 시간 **23:50**
5. 작업 설정 → 사용자 정의 스크립트 칸에 아래를 붙여 넣고, 첫 줄의 `여기에_키`만 1번의 키로 바꿔요.

```sh
TOKEN='여기에_키'
CODE=$(printf 'header = "Authorization: Bearer %s"\n' "$TOKEN" | curl -sS -K - -m 30 --retry 2 -o /dev/null -w '%{http_code}' \
  -X POST -H 'Accept: application/vnd.github+json' -H 'Content-Type: application/json' -d '{"ref":"main"}' \
  https://api.github.com/repos/rutcvision-byte/youtube-live-title/actions/workflows/live-automation.yml/dispatches)
echo "$(date '+%F %T') $CODE"
case "$CODE" in 2*) exit 0;; *) exit 1;; esac
```

## 3. 확인
1. 만든 작업을 선택하고 **실행**
2. [실행 화면](https://github.com/rutcvision-byte/youtube-live-title/actions/workflows/live-automation.yml)에 1분 안에 "Manually run" 실행이 새로 생기면 끝

안 생기면: 401은 키가 틀렸거나 만료됨, 403이나 404는 키의 저장소 선택이나 Actions 권한이 빠진 것이에요.

## 키가 만료되면
1번으로 새 키를 만들어 스크립트의 첫 줄만 바꿔요. 그동안에는 GitHub 예약이 예비로 돌고, 늦어지면 맥이 "⚠️ 자동화 늦어짐"을 보내요.
