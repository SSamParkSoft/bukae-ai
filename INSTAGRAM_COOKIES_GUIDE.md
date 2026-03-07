# 인스타그램 쿠키 연동 가이드 (Option A)

인스타그램은 공개 릴스라도 잦은 접근 시 봇으로 인식해 로그인 페이지로 리다이렉트(차단)합니다.
이를 완전히 해결하기 위해 **가짜(또는 평소 안 쓰는) 인스타그램 계정**의 브라우저 쿠키를 추출해 AI 서버에 주입해야 합니다.

---

## 🛠️ Step 1. 쿠키 추출하기 (크롬/엣지 브라우저에서)

1. 크롬 웹스토어에서 **[Get cookies.txt LOCALLY](https://chrome.google.com/webstore/detail/get-cookiestxt-locally/cclelndahbckbenkjhflpgnhekjhacem)** 확장 프로그램을 설치합니다.
   *(EditThisCookie도 가능하지만 위 확장 프로그램이 `Netscape TXT` 포맷 추출에 가장 확실합니다)*
2. PC 브라우저 시크릿 모드(권장)를 열고 [인스타그램](https://www.instagram.com/)에 접속합니다.
3. 부계정(본계정은 정지 위험이 있으니 꼭 안 쓰는 계정 권장)으로 **로그인**합니다.
4. 로그인된 상태에서 브라우저 우측 상단의 `Get cookies.txt LOCALLY` 확장 프로그램 아이콘을 클릭합니다.
5. **[Export]** 버튼을 눌러 `instagram.com_cookies.txt` 파일을 다운로드 받습니다.

---

## 🛠️ Step 2. 서버에 쿠키 파일 적용하기

1. 다운로드 받은 `instagram.com_cookies.txt` 파일을 서버(현재 프로젝트 최상단 기준)의 안전한 곳에 업로드합니다.
   - 📌 **권장 경로:** `/Users/sehyeon/bukae/bukae-ai/instagram_cookies.txt`

2. 서버 실행 환경변수에 해당 경로를 읽도록 추가합니다.(`.env` 파일 또는 터미널 변수 설정)
   
   **`.env` 파일에 추가할 내용:**
   ```env
   INSTAGRAM_COOKIES_FILE=/Users/sehyeon/bukae/bukae-ai/instagram_cookies.txt
   ```

---

## 🛠️ Step 3. 작동 확인

`downloader.py` 코드는 이미 이 환경변수를 읽도록 작성되어 있습니다!
서버를 재시작하고 동일한 릴스 소싱 요청을 보내면, 로그에 아래처럼 쿠키 적용 메시지가 뜨며 정상 다운로드됩니다.

```log
[Instagram] gallery-dl 쿠키 파일 적용: /Users/sehyeon/bukae/bukae-ai/instagram_cookies.txt
[Instagram] gallery-dl 다운로드 완료: /tmp/.../video.mp4 
```

---

### ⚠️ 주의사항 (실무 운영 팁)
- 인스타그램의 로그인 세션(쿠키)은 주기적으로 만료되거나 갱신을 요구할 수 있습니다. (보통 수주~수개월)
- 만약 갑자기 다시 런타임 에러(returncode 4 등)가 발생하면, 위 과정을 반복하여 **새로운 쿠키 텍스트 파일로 교체**해주시면 바로 해결됩니다.
