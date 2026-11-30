-- macro-brief-high-scope design §3.4 — 브리프 검색 원문 저장 (high 리스크 검증 재현용).
-- 원문은 서버가 12000자로 자른다(UTF-8 64KB 안) → TEXT. 기존 행은 NULL.
-- 이벤트별 검증 필드(raw_severity·downgrade·evidence·confirmed_sectors)는 risk_events JSON 키,
-- 판단 기록의 기존 규칙 결과는 ma_decision.gate JSON(macro.legacy) — 컬럼 추가 없음.

ALTER TABLE ma_market_brief
    ADD COLUMN research_text TEXT NULL COMMENT '브리프 검색 원문 (최대 12000자, high 리스크 검증 재현용)';
