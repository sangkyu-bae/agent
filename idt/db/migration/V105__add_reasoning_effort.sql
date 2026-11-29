-- agent-reasoning-effort Design §3.3: 에이전트별 추론 강도 + 실행별 실제 적용값
-- 값 검증은 DB 가 아니라 domain 정책(reasoning_effort_policy)이 한다 —
-- 새 단계가 생겨도 마이그레이션이 필요 없다.
-- 두 컬럼 모두 ORM 매핑이므로 이 마이그레이션 없이 배포하면 에이전트 조회·실행이 SQL 에러.
ALTER TABLE agent_definition
    ADD COLUMN reasoning_effort VARCHAR(16) NULL
    COMMENT '추론 강도(none|minimal|low|medium|high|xhigh|max). NULL=모델 기본값(미전달)';

ALTER TABLE ai_run
    ADD COLUMN reasoning_effort VARCHAR(16) NULL
    COMMENT '이 실행에 실제 적용한 추론 강도. NULL=미전달(모델 기본값)';
