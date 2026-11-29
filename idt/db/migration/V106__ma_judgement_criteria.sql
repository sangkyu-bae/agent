-- ma-judgement-criteria Design §3.3: 섹터 한도 · 모멘텀 하한 · 청산(트레일링·추세 약화) 설정,
-- 포지션 섹터 코드·최고가·목표가 도달 시각, 판단 섹터 코드.
-- 컬럼 추가만 한다 (기존 행은 DEFAULT·NULL). 판단 사실·거절 코드는 기존 JSON 컬럼
-- (ma_report.header_facts · ma_decision.gate)에 담는다.

ALTER TABLE ma_setting
    ADD COLUMN max_same_sector INT NOT NULL DEFAULT 3 COMMENT '같은 섹터 최대 보유 종목 수',
    ADD COLUMN max_sector_ratio DECIMAL(4,2) NOT NULL DEFAULT 0.30 COMMENT '한 섹터 최대 보유 비율 (0~1)',
    ADD COLUMN sector_ratio_min_positions INT NOT NULL DEFAULT 4 COMMENT '섹터 비율 검사를 시작하는 보유 종목 수',
    ADD COLUMN min_momentum_by_regime JSON NULL COMMENT '체제별 최소 모멘텀 신호 수 (NULL이면 기본값)',
    ADD COLUMN judgement_params JSON NULL COMMENT '모멘텀 신호·추세 게이트 임계값 (NULL이면 기본값)',
    ADD COLUMN trail_activation_pct DECIMAL(5,2) NOT NULL DEFAULT 5.00 COMMENT '트레일링 활성 수익률 (%)',
    ADD COLUMN trail_pct_bull DECIMAL(5,2) NOT NULL DEFAULT 8.00 COMMENT '상승 체제 고점 대비 허용 하락 (%)',
    ADD COLUMN trail_pct_other DECIMAL(5,2) NOT NULL DEFAULT 5.00 COMMENT '그 외 체제 고점 대비 허용 하락 (%)',
    ADD COLUMN trend_exit_down_days INT NOT NULL DEFAULT 3 COMMENT '추세 약화 청산 연속 하락 일수',
    ADD COLUMN late_exit_time CHAR(5) NOT NULL DEFAULT '14:00' COMMENT '트레일링·추세 청산을 허용하는 회차 시각 (KST HH:MM)';

ALTER TABLE ma_position
    ADD COLUMN sector_code VARCHAR(8) NULL COMMENT '업종 지수 코드 (KIS)',
    ADD COLUMN sector_source VARCHAR(8) NULL COMMENT '섹터 출처 kis|dart',
    ADD COLUMN peak_price DECIMAL(14,2) NULL COMMENT '진입 후 최고가 (트레일링 기준)',
    ADD COLUMN target_hit_at DATETIME NULL COMMENT '목표가 첫 도달 시각 (UTC, 마일스톤·청산 아님)',
    MODIFY COLUMN exit_reason VARCHAR(16) NULL COMMENT 'target|stop|judge|trail|trend';

ALTER TABLE ma_decision
    ADD COLUMN sector_code VARCHAR(8) NULL COMMENT '업종 지수 코드 (KIS)';
