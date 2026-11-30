-- macro-sector-brief design §3.4 — 회차별 시장 브리프(업종 강도 + 리스크·테마)와 보정 설정.
-- 매수 판단의 보정 기록은 ma_decision.gate JSON(macro 키)에 싣는다 — 컬럼 추가 없음.

CREATE TABLE ma_market_brief (
    id BIGINT NOT NULL AUTO_INCREMENT COMMENT '브리프 ID',
    round_id BIGINT NOT NULL COMMENT '회차 ID (ma_round.id)',
    trade_date DATE NOT NULL COMMENT '거래일 (KST)',
    provisional TINYINT(1) NOT NULL DEFAULT 0 COMMENT '장중 미확정 봉 기반 여부',
    bars INT NOT NULL COMMENT '강도 계산 봉 수',
    basis VARCHAR(8) NOT NULL DEFAULT 'market' COMMENT '순위 기준 market|median',
    board_change JSON NULL COMMENT '시장별 N봉 수익률 (kospi·kosdaq)',
    strengths JSON NOT NULL COMMENT '업종 강도표 (시장·업종·코드·등락·시장 대비·중앙값 대비·순위·상태)',
    risk_events JSON NULL COMMENT '필터를 통과한 리스크 이벤트 목록',
    themes JSON NULL COMMENT '필터를 통과한 수혜 테마 목록',
    summary TEXT NULL COMMENT '브리프 요약 (에이전트 작성)',
    llm_status VARCHAR(24) NOT NULL COMMENT 'LLM 보강 근거 상태 (OK·NOT_REQUESTED·SOURCE_UNAVAILABLE)',
    research_status VARCHAR(24) NOT NULL COMMENT '검색 근거 상태',
    dropped JSON NULL COMMENT '필터로 버린 항목 수',
    run_id VARCHAR(36) NULL COMMENT '에이전트 실행 ID (ai_run)',
    tokens INT NOT NULL DEFAULT 0 COMMENT '에이전트 사용 토큰',
    cost_usd DECIMAL(12,6) NOT NULL DEFAULT 0 COMMENT '에이전트 + 검색 추정 비용 (USD)',
    created_at DATETIME NOT NULL COMMENT '생성 시각 (UTC)',
    PRIMARY KEY (id),
    UNIQUE KEY uq_ma_market_brief_round (round_id),
    KEY ix_ma_market_brief_date (trade_date)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='시장 분석 회차별 시장 브리프 (업종 강도 + 리스크·테마)';

ALTER TABLE ma_setting
    ADD COLUMN macro_mode VARCHAR(8) NOT NULL DEFAULT 'shadow' COMMENT '시장 브리프 보정 모드 off|shadow|live',
    ADD COLUMN macro_bars INT NOT NULL DEFAULT 20 COMMENT '업종 강도 계산 봉 수',
    ADD COLUMN macro_top_n INT NOT NULL DEFAULT 3 COMMENT '시장별 강도 상위 업종 수 (+1 후보)',
    ADD COLUMN macro_bottom_n INT NOT NULL DEFAULT 3 COMMENT '시장별 강도 하위 업종 수 (-1)',
    ADD COLUMN macro_basis VARCHAR(8) NOT NULL DEFAULT 'median' COMMENT '업종 강도 순위 기준 market|median';
