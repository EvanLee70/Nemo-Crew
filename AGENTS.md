# AGENTS.md — Instructions for AI Agents in `Nemo-Crew`

> Powered by [OKF Agent Memory](https://github.com/okf-memory/okf-agent-memory) — Open Knowledge Format (OKF) v0.2 persistent project memory for AI agents.

Welcome to the **Nemo-Crew** repository. When working in this codebase, you must follow the memory conventions:
<!-- md-guardian:도메인 시작 -->
<!-- Codex and Gemini read rule files from the repository root down and do not see the myGitHub root files, so the shared rules (layer 0 + layer 1) are copied here. -->

마스터 규칙 (MD-Guardian) — 버전 3.5.0

## 제0장. 불변 핵심 (출발점)

이 장은 잠금 해시로 보호한다. 자동 진화가 수정할 수 없으며, 변경은 사용자 승인을 받는다.

### 제1원칙. 상위 규칙 참조

한글 표기·인코딩(UTF-8-sig)·카파시(Karpathy) 4원칙·기본 스택 등 전 영역 공통 원칙은 전역 규칙 파일(~/.claude/CLAUDE.md, ~/.gemini/GEMINI.md — md-guardian이 master/GLOBAL.md에서 배포)이 유일한 원본이다. 이 문서는 myGitHub 작업 영역의 고유 규칙만 담으며, 전역과 겹치는 규칙을 다시 싣지 않는다.

### 제2원칙. 컨텍스트

컨텍스트 창은 유한한 자원이다. 지금 판단에 필요한 것만 넣고, 나머지는 필요한 시점에 조회한다. 폐기된 시도와 실패한 가설은 노트에 한 줄로 남기고 다시 꺼내지 않는다.


## 제1장. 공통 작업 규칙 (진화 가능)

### 지시


새 프로젝트는 첫 파일을 만들기 전에 git init 한다. 압축본을 복사해 세대를 관리하지 않는다.

한 파일이 500줄을 넘으면 역할별로 나눈다. 사람도 도구도 그 이상은 한눈에 담지 못한다.

### 컨텍스트

프로젝트마다 진행노트.md를 두고 결정 사항, 미해결 항목, 다음 단계를 기록한다. 작업 시작 전에 먼저 읽는다. 2만 자를 넘으면 오래된 완료 기록부터 진행노트_보관/YYYY-MM.md로 옮긴다.

### 검증

현재 사실에 대한 질문은 검색으로 확인한 뒤 답한다.

프로젝트마다 시험을 최소 세 개 둔다 — 정상 입력 하나, 빈 입력 하나, 잘못된 입력 하나. 숫자를 다루는 코드는 면제하지 않는다.

되돌리기 비용이 큰 변경과 배포 직전에는 `_share/교차검증/교차검증.bat`으로 다른 모델의 독립 검토를 받는다. 도구가 없으면 건너뛴다. "확인 필요"는 볼 곳을 가리킨 것이고, 최종 판정은 시험 통과로 한다.

한국 법령·세법·정책의 조문과 수치는 웹검색보다 korean-law MCP(법제처 원문)로 우선 확인한다.

<!-- 이 블록은 MD-Guardian이 자동 생성합니다. 블록 밖의 내용은 보존됩니다. -->

## 도메인 규칙 (실행체)

상위 폴더의 규칙 파일(0층 원점 + 1층 공통)을 함께 따른다. 아래는 이 폴더에서만 추가로 적용되는 규칙이다.

### 실행체

장치: 설치 절차 없이 실행되는 상태를 유지한다. 게임은 브라우저로 파일을 열면 바로, 도구는 배치 파일 하나로 실행된다. 파일을 덮어쓰거나 지우기 전에 백업을 남긴다.
검증: 변경 후 헤드리스 검증 스크립트를 통과해야 배포한다. 통과 기록이 없으면 배포하지 않는다.

<!-- md-guardian:도메인 끝 -->
