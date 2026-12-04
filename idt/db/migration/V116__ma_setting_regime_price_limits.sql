-- ma-regime-price-limits §3.2 — 체제별 최소 손익비·최대 손절폭 덮어쓰기 (NULL·빈 체제는 기본값 min_rr·max_stop_pct)
ALTER TABLE ma_setting
    ADD COLUMN min_rr_by_regime JSON NULL COMMENT '체제별 최소 손익비 덮어쓰기 {체제: 값} (없는 체제는 min_rr)';
ALTER TABLE ma_setting
    ADD COLUMN max_stop_pct_by_regime JSON NULL COMMENT '체제별 최대 손절폭(%) 덮어쓰기 {체제: 값} (없는 체제는 max_stop_pct)';
