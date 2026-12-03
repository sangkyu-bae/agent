-- ma-distribution-days §3.3 — 시장 지수 분산일 진입 게이트 모드
-- off: 판정 안 함 · shadow: gate.distribution 에 기록만 · live: DISTRIBUTION_DAYS 사유로 진입 막음
ALTER TABLE ma_setting
    ADD COLUMN distribution_mode VARCHAR(8) NOT NULL DEFAULT 'shadow' COMMENT '시장 지수 분산일 진입 게이트 모드 off|shadow|live';
