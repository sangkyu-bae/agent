-- ma-candidate-selection §3.1 — 선별 때 쓴 순위 거래량 (신호 개수가 같으면 이 값으로 순서를 정한다)
ALTER TABLE ma_round_item
    ADD COLUMN volume BIGINT NULL COMMENT '선별 때 쓴 순위 거래량 (모르면 NULL)';
