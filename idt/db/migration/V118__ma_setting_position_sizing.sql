-- ma-position-sizing §3.3 — 진입 비중 차등
-- off: 계산 안 함 · shadow: gate.sizing 에 기록만(1슬롯 진입) · live: 축소 비중으로 진입
ALTER TABLE ma_setting
    ADD COLUMN position_sizing_mode VARCHAR(8) NOT NULL DEFAULT 'shadow' COMMENT '진입 비중 축소 모드 off|shadow|live',
    ADD COLUMN reduced_slot_weight DECIMAL(3,2) NOT NULL DEFAULT 0.50 COMMENT '축소 조건 진입 비중(슬롯 단위)',
    ADD COLUMN sizing_score_margin INT NOT NULL DEFAULT 0 COMMENT '경계 점수 여유(최소 점수+여유 이하이면 축소)';
