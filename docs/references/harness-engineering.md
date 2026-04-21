# Harness Engineering Reference

## 적용 기준

이 저장소는 OpenAI의 하네스 엔지니어링 글에서 제안한 세 가지 원칙을 따른다.

1. `AGENTS.md`는 백과사전이 아니라 짧은 맵이어야 한다.
2. 리포지터리 안의 `docs/`가 시스템 오브 레코드여야 한다.
3. 문서 구조와 품질 기준은 스크립트와 테스트로 기계적으로 점검돼야 한다.

## 우리 저장소에의 적용

- 긴 설명은 `README.md`, `docs/architecture/project-service-onboarding.md`, `docs/architecture/temporal-workflow-spec.md`, `docs/`로 분리한다.
- 에이전트는 `AGENTS.md -> ARCHITECTURE.md -> docs/index.md` 순서로 진입한다.
- planning / generation 품질과 failure 분류는 문서와 테스트를 함께 수정한다.
- 하네스 시나리오는 `docs/generated/runtime-scenarios.yaml`에 남긴다.
- 하네스 운영 문서는 `docs/harness/` 아래에 두고, 시나리오 / fixture / observability / revision loop를 분리해 관리한다.

## 외부 참고

- OpenAI, “Harness engineering: leveraging Codex in an agent-first world”
- OpenAI Agents SDK, “Guardrails”
- OpenAI Agents SDK, “Tracing”
