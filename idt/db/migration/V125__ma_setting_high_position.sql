-- ma-high-position §3.3 — 고점 대비 위치 게이트 (판단 시점 현재가 ÷ 최근 250봉 고점, 체제별 기준)
ALTER TABLE ma_setting
    ADD COLUMN high_position_mode VARCHAR(8) NOT NULL DEFAULT 'shadow' COMMENT '고점 대비 위치 모드 off|shadow|live';
ALTER TABLE ma_setting
    ADD COLUMN high_position_by_regime JSON NULL COMMENT '체제별 고점 대비 최소 비율(%) {체제: 값} (NULL이면 기본값, 없는 체제는 판정 안 함)';
