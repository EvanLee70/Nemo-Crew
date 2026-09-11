# Nemo-Crew

아이디어 한 줄을 받아 기획자→엔지니어→QA 크루가 실제로 동작하는 작은 앱을 만들어내는 서비스.

## 로컬 실행

```bash
py -3.12 -m venv .venv
.venv\Scripts\pip install -r requirements.txt -r requirements-dev.txt
copy .env.example .env   # OPENAI_API_KEY 채우기
.venv\Scripts\uvicorn backend.main:app --reload
```

`http://127.0.0.1:8000/web/` 에서 웹폼 확인.

## 에이전트 명령 실행 제한

에이전트가 사용하는 `shell_exec` 도구는 서버가 넘긴 고정 작업 폴더 안에서만 동작한다. 명령을 운영체제 셸에 넘기지 않고 인자 목록으로 직접 실행하므로, 여러 명령 연결(`&`, `|`, `;`)이나 리다이렉션(`>`)은 사용할 수 없다.

허용된 명령은 `echo`, `exit`, `python`·`python3`·`py`, `pytest`·`py.test`, `where`, `findstr`뿐이다. `python -m`은 `pytest`와 `unittest`만 허용하며, `python -c` 같은 인라인 코드는 거부한다. 셸(`cmd`, `powershell`, `bash`), 삭제·포맷·종료·권한 상승 명령, `git`·`curl`·`wget`·`npm`·`ssh` 같은 네트워크 명령도 거부한다.

각 실행은 30초가 지나면 중단되고 표준출력과 표준에러는 각각 64KiB까지만 수집한다. 명령 인자에 `..`이 있거나 고정 폴더 밖을 가리키는 절대 경로·심볼릭 링크 경로가 있으면 거부한다. 실행 파일 경로를 직접 지정하지 말고 위 명령 이름만 사용한다.

이 저장소의 대상 운영체제는 윈도우 11이다. 윈도우에서는 자식 프로세스와 자손을 함께 종료할 수 있도록 작업 개체(job object)를 사용한다. 표준 파이썬만으로는 윈도우에서 프로세스 하나에만 적용되는 완전한 네트워크 격리 영역을 만들 수 없으므로, 네트워크 도구 거부와 연결되지 않는 프록시 설정을 함께 적용한다. 따라서 허용된 `python`이나 `pytest` 코드가 직접 소켓을 열어 네트워크에 접근하는 것까지 막는 완전한 보안 격리로 간주해서는 안 된다. 리눅스의 네트워크 영역이나 macOS의 샌드박스와 같은 기능은 이 도구에서 사용하지 않는다.

실행 제한의 기본값은 `backend/tools.py`에 있으며 새 환경 변수는 추가하지 않았다.

텔레그램 봇·API로 들어오는 모든 메시지는 `/api/chat`에서 오케스트레이터(매니저 에이전트)가
새 아이디어/상태질문/버그신고/피드백 중 무엇인지 판단해 7개 전문가 부문(기획·생산·QA·마케팅·
운용·유지보수·고객관리) 중 알맞은 곳으로 위임한다. 자세한 구조는 `진행노트.md` 참고.

Python 3.14는 쓰지 마라 — `crewai`가 아직 `Requires-Python <3.14`로 못박혀 있어(현재까지 나온 모든 배포판이 동일) 3.14에는 설치 자체가 안 된다. 3.12를 쓴다. 시스템 기본 `python`/`py`가 다른 버전을 가리킬 수 있으니 이 프로젝트에서는 항상 `.venv\Scripts\python.exe`(또는 `.venv\Scripts\` 하위 명령)를 명시적으로 쓴다.

## 테스트

```bash
.venv\Scripts\pytest -v
```

## 텔레그램 봇

```bash
.venv\Scripts\python telegram_bot.py
```
`TELEGRAM_BOT_TOKEN` 환경변수 필요 (BotFather로 발급).
