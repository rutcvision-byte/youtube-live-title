// 앱 로그인 중계 (Google Apps Script)
// 장기 로그인 키는 이 스크립트의 "스크립트 속성"에만 두고, 앱에는 약 1시간짜리 로그인만 내줌.
// 설치 순서: docs/login-relay-setup.md  ·  이 파일에 비밀값을 직접 적지 말 것 (레포가 공개)
const P = PropertiesService.getScriptProperties();

// 처음 한 번 실행: 키가 맞는지, 어느 채널인지 확인하고 앱에 넣을 비밀번호를 만들어 실행 로그에 보여줌.
// 다시 실행하면 같은 비밀번호를 보여줌. 비밀번호를 바꾸려면 속성 APP_KEY를 지우고 다시 실행.
function setup() {
  const t = issue_();
  const r = UrlFetchApp.fetch('https://www.googleapis.com/youtube/v3/channels?part=snippet&mine=true',
    { headers: { Authorization: 'Bearer ' + t.access_token } });
  const ch = (JSON.parse(r.getContentText()).items || [])[0];
  if (!ch) throw new Error('이 로그인 키에는 유튜브 채널이 없어요. 계정 선택에서 두 번째를 골랐는지 확인하세요.');
  if (!P.getProperty('APP_KEY')) P.setProperty('APP_KEY', (Utilities.getUuid() + Utilities.getUuid()).replace(/-/g, ''));
  console.log('채널: ' + ch.snippet.title);
  console.log('앱 비밀번호: ' + P.getProperty('APP_KEY'));
}

function doPost(e) {
  let out;
  try {
    const key = String(JSON.parse(e.postData.contents).key || '');
    const want = P.getProperty('APP_KEY');
    out = want && key === want ? issue_() : { error: 'bad_key' };
  } catch (err) {
    console.error(err);
    out = { error: String(err.message).indexOf('invalid_grant') >= 0 ? 'expired' : 'failed' };
  }
  return ContentService.createTextOutput(JSON.stringify(out)).setMimeType(ContentService.MimeType.JSON);
}

function issue_() {
  const v = k => (P.getProperty(k) || '').trim();
  const r = UrlFetchApp.fetch('https://oauth2.googleapis.com/token', {
    method: 'post', muteHttpExceptions: true,
    payload: { client_id: v('CLIENT_ID'), client_secret: v('CLIENT_SECRET'), refresh_token: v('REFRESH_TOKEN'), grant_type: 'refresh_token' }
  });
  const d = JSON.parse(r.getContentText());
  if (!d.access_token) throw new Error('구글 응답: ' + (d.error || r.getResponseCode()) + ' ' + (d.error_description || ''));
  return { access_token: d.access_token, expires_in: d.expires_in };
}
