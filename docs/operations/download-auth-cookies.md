# 다운로드 인증 연동 가이드

## 1. 언제 이 문서를 쓰는가

Instagram 릴스나 YouTube Shorts 다운로드가 인증 요구로 차단될 때 사용한다.

중요:

- 로컬 기능 개발과 planner / generation QA는 우선 `fixture://...` benchmark로 진행할 수 있다.
- 이 문서는 실제 benchmark를 내려받아 분석해야 할 때만 필요하다.

## 2. 핵심 원리

플랫폼은 반복 접근을 봇으로 판단할 수 있다.
따라서 브라우저 로그인 세션 쿠키를 `cookies.txt` 형태로 서버에 주입해 우회한다.

권장:

- 본계정이 아니라 별도 운영용 계정 사용
- 시크릿 모드에서 로그인 후 추출

## 3. Instagram 쿠키 추출

1. 크롬 또는 엣지에 [Get cookies.txt LOCALLY](https://chrome.google.com/webstore/detail/get-cookiestxt-locally/cclelndahbckbenkjhflpgnhekjhacem) 확장 프로그램을 설치한다.
2. 시크릿 모드 브라우저에서 [Instagram](https://www.instagram.com/)에 접속한다.
3. 운영용 계정으로 로그인한다.
4. 확장 프로그램에서 `Export`를 눌러 `instagram.com_cookies.txt`를 저장한다.

## 4. YouTube 쿠키 추출

1. 시크릿 모드 브라우저에서 [YouTube](https://www.youtube.com/)에 접속한다.
2. 운영용 Google 계정으로 로그인한다.
3. 실제로 내려받을 Shorts URL을 한 번 열고 새로고침한다.
4. 같은 확장 프로그램에서 `Export`를 눌러 `youtube_cookies.txt`를 저장한다.
5. 수동 작성이나 일부 복사본이 아니라 브라우저 export 원본을 그대로 사용한다.

## 5. 서버 반영

권장 경로:

- Instagram: `/Users/sehyeon/bukae/bukae-ai/instagram_cookies.txt`
- YouTube: `/home/bukae/bukae-ai/youtube_cookies.txt`

환경 변수:

```env
INSTAGRAM_COOKIES_FILE=/Users/sehyeon/bukae/bukae-ai/instagram_cookies.txt
YOUTUBE_COOKIES_FILE=/home/bukae/bukae-ai/youtube_cookies.txt
```

적용 후 관련 프로세스를 재시작한다.

YouTube는 쿠키만으로 끝나지 않고 `node` 런타임도 필요할 수 있다. 현재 운영 경로에서는 `yt-dlp`가 `--js-runtimes node:<path>`와 `--remote-components ejs:github` 조합으로 Shorts 다운로드를 안정화한다.

## 6. 작동 확인

정상 적용 시 로그 예시는 아래와 비슷하다.

```log
[Instagram] gallery-dl 쿠키 파일 적용: /Users/sehyeon/bukae/bukae-ai/instagram_cookies.txt
[Instagram] gallery-dl 다운로드 완료: /tmp/.../video.mp4
🍪 [YouTube] yt-dlp 쿠키 파일 적용: /home/bukae/bukae-ai/youtube_cookies.txt
🧠 [YouTube] yt-dlp JS runtime 활성화: /home/bukae/miniconda3/envs/bukae-ai/bin/node
```

직접 점검이 필요하면 아래처럼 `yt-dlp` 단독으로 먼저 확인한다.

```bash
yt-dlp -vU \
  --js-runtimes node:/home/bukae/miniconda3/envs/bukae-ai/bin/node \
  --remote-components ejs:github \
  --cookies /home/bukae/bukae-ai/youtube_cookies.txt \
  -F "https://www.youtube.com/shorts/<video_id>"
```

## 7. 운영 팁

- 인스타그램 세션 쿠키는 주기적으로 만료된다.
- YouTube 쿠키도 동일하게 만료되며, `The page needs to be reloaded` 또는 `Sign in to confirm you're not a bot`가 뜨면 다시 추출한다.
- 갑자기 동일 URL 다운로드가 다시 실패하면 쿠키를 새로 추출해 교체한다.
- 쿠키 파일은 민감정보이므로 git에 올리지 않는다.
