-- ma-reentry-guard §3.3 — 손실 청산 후 재진입 냉각 모드
-- off: 판정 안 함 · shadow: gate.reentry 에 기록만 · live: 진입 게이트 사유 RECENT_LOSS_EXIT
ALTER TABLE ma_setting
    ADD COLUMN reentry_mode VARCHAR(8) NOT NULL DEFAULT 'shadow' COMMENT '손실 청산 후 재진입 냉각 모드 off|shadow|live';
