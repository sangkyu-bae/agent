-- ma-correlation-guard §3.3 — 보유 종목 가격 동반 등락 게이트 모드
-- off: 판정 안 함 · shadow: gate.correlation 에 기록만 · live: CORRELATION_LIMIT 사유로 진입 막음
ALTER TABLE ma_setting
    ADD COLUMN correlation_mode VARCHAR(8) NOT NULL DEFAULT 'shadow' COMMENT '보유 종목 가격 동반 등락 게이트 모드 off|shadow|live';
