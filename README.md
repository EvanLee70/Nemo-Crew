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

텔레그램 봇·API로 들어오는 모든 메시지는 `/api/chat`에서 오케스트레이터(매니저 에이전트)가
새 아이디어/상태질문/버그신고/피드백 중 무엇인지 판단해 7개 전문가 부문(기획·생산·QA·마케팅·
운용·유지보수·고객관리) 중 알맞은 곳으로 위임한다. 자세한 구조는 `진행노트.md` 참고.

Python 3.14는 쓰지 마라 — numpy 사전빌드 휠이 없어 소스 빌드가 필요하고, Windows 환경에 따라 애플리케이션 제어 정책이 빌드 도구(ninja) 실행을 막을 수 있다. 3.12를 쓴다.

## 테스트

```bash
.venv\Scripts\pytest -v
```

## 텔레그램 봇

```bash
.venv\Scripts\python telegram_bot.py
```
`TELEGRAM_BOT_TOKEN` 환경변수 필요 (BotFather로 발급).
