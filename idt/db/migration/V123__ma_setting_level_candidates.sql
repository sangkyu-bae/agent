-- ma-missing-price-levels §3.4 — 목표가·손절가 누락 시 서버 저항·지지 후보 (일봉 고점·저점)
ALTER TABLE ma_setting
    ADD COLUMN level_candidates_mode VARCHAR(8) NOT NULL DEFAULT 'shadow' COMMENT '가격 후보 모드 off|shadow|live';
