-- ma-fundamental-gate §3.3 — 약세장 재무 미달 진입 게이트 모드
-- off: 판정 안 함 · shadow: gate.fundamental_gate 에 기록만 · live: 진입 게이트 사유 FUNDAMENTAL_GATE
ALTER TABLE ma_setting
    ADD COLUMN fundamental_gate_mode VARCHAR(8) NOT NULL DEFAULT 'shadow' COMMENT '약세장 재무 미달 진입 게이트 모드 off|shadow|live';
