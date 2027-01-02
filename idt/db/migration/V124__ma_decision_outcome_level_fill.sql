-- ma-level-fill-outcome §3.3 — 서버 가격 후보로 채웠을 때의 도달 (판단 기록은 바꾸지 않는다)
ALTER TABLE ma_decision_outcome
    ADD COLUMN fill_target DECIMAL(14,2) NULL COMMENT '서버가 채웠을 목표가 (채우지 않았으면 NULL)',
    ADD COLUMN fill_stop DECIMAL(14,2) NULL COMMENT '서버가 채웠을 손절가 (채우지 않았으면 NULL)',
    ADD COLUMN fill_source VARCHAR(8) NULL COMMENT '채움 값 출처 gate|backfill',
    ADD COLUMN fill_price_ok TINYINT(1) NULL COMMENT '채운 값이 가격 조건을 통과했는가',
    ADD COLUMN fill_reach VARCHAR(8) NULL COMMENT '채운 가격 기준 먼저 닿은 쪽 target|stop|both|none',
    ADD COLUMN fill_reach_date DATE NULL COMMENT '채운 가격 기준 닿은 거래일',
    ADD COLUMN fill_last_day DATE NULL COMMENT '채움 측정이 반영한 최근 거래일';
