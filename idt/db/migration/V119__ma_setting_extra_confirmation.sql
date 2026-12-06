-- ma-extra-confirmation §3.3 — 약한 체제 신규 매수 추가 확인 (5일 누적 순매수·시장 브리프 강도 상위 업종)
ALTER TABLE ma_setting
    ADD COLUMN extra_confirmation_mode VARCHAR(8) NOT NULL DEFAULT 'shadow' COMMENT '약세 체제 추가 확인 모드 off|shadow|live';
ALTER TABLE ma_setting
    ADD COLUMN extra_confirmation_by_regime JSON NULL COMMENT '체제별 필요 확인 요소 수 {체제: 0~2} (NULL이면 기본값 bear·strong_bear 1)';
