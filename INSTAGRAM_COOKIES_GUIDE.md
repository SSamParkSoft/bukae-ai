# 인스타그램 쿠키 연동 가이드

## 1. 언제 이 문서를 쓰는가

인스타그램 릴스 다운로드가 로그인 페이지 리다이렉트나 `returncode 4` 같은 차단으로 실패할 때 사용한다.

중요:

- 로컬 기능 개발과 planner / generation QA는 우선 `fixture://...` benchmark로 진행할 수 있다.
- 이 문서는 실제 인스타 benchmark를 내려받아 분석해야 할 때만 필요하다.

## 2. 핵심 원리

인스타그램은 반복 접근을 봇으로 판단할 수 있다.
따라서 브라우저 로그인 세션 쿠키를 `cookies.txt` 형태로 서버에 주입해 우회한다.

권장:

- 본계정이 아니라 별도 운영용 계정 사용
- 시크릿 모드에서 로그인 후 추출

## 3. 쿠키 추출

1. 크롬 또는 엣지에 [Get cookies.txt LOCALLY](https://chrome.google.com/webstore/detail/get-cookiestxt-locally/cclelndahbckbenkjhflpgnhekjhacem) 확장 프로그램을 설치한다.
2. 시크릿 모드 브라우저에서 [Instagram](https://www.instagram.com/)에 접속한다.
3. 운영용 계정으로 로그인한다.
4. 확장 프로그램에서 `Export`를 눌러 `instagram.com_cookies.txt`를 저장한다.

## 4. 서버 반영

권장 경로:

`/Users/sehyeon/bukae/bukae-ai/instagram_cookies.txt`

환경 변수:

```env
INSTAGRAM_COOKIES_FILE=/Users/sehyeon/bukae/bukae-ai/instagram_cookies.txt
```

적용 후 관련 프로세스를 재시작한다.

## 5. 작동 확인

정상 적용 시 로그 예시는 아래와 비슷하다.

```log
[Instagram] gallery-dl 쿠키 파일 적용: /Users/sehyeon/bukae/bukae-ai/instagram_cookies.txt
[Instagram] gallery-dl 다운로드 완료: /tmp/.../video.mp4
```

## 6. 운영 팁

- 인스타그램 세션 쿠키는 주기적으로 만료된다.
- 갑자기 동일 URL 다운로드가 다시 실패하면 쿠키를 새로 추출해 교체한다.
- 쿠키 파일은 민감정보이므로 git에 올리지 않는다.
