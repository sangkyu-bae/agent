-- windows-desktop-agent Design §3.3: PC 작업 절차와 실행 기록.
-- 테이블 COLLATE 를 명시하지 않아 DB 기본값을 상속한다. 플랫폼 테이블 FK 없음(탈착형 모듈).
CREATE TABLE desktop_procedure (
    id VARCHAR(36) NOT NULL COMMENT '행 ID (UUID). 버전마다 다르다',
    procedure_key VARCHAR(100) NOT NULL COMMENT '버전이 바뀌어도 같은 절차 식별자',
    version INT NOT NULL COMMENT '1부터 증가',
    name VARCHAR(100) NOT NULL COMMENT '화면 표시 이름',
    description VARCHAR(500) NOT NULL COMMENT 'LLM 이 절차를 고를 때 읽는 설명',
    definition JSON NOT NULL COMMENT '대상·입력값·단계 JSON',
    is_active TINYINT(1) NOT NULL DEFAULT 1 COMMENT '절차마다 최대 1개 버전만 1',
    created_by VARCHAR(100) NOT NULL COMMENT '등록한 관리자 user_id',
    created_at DATETIME NOT NULL COMMENT '등록 시각 (UTC)',
    PRIMARY KEY (id),
    UNIQUE KEY uq_desktop_procedure_version (procedure_key, version),
    INDEX ix_desktop_procedure_active (is_active)
) ENGINE=InnoDB COMMENT='PC 작업 절차 (windows-desktop-agent)';

CREATE TABLE desktop_run (
    id VARCHAR(36) NOT NULL COMMENT '실행 ID (UUID)',
    user_id VARCHAR(100) NOT NULL COMMENT '실행한 사용자',
    device_id VARCHAR(36) NOT NULL COMMENT '앱이 만든 장치 ID',
    procedure_id VARCHAR(36) NOT NULL COMMENT '실행한 절차 버전 (소프트 참조)',
    source VARCHAR(10) NOT NULL COMMENT 'llm | manual',
    llm_model_id VARCHAR(36) NULL COMMENT 'manual 이면 NULL',
    llm_boundary VARCHAR(10) NULL COMMENT 'internal | external',
    input_tokens INT NULL COMMENT 'LLM 입력 토큰 수',
    output_tokens INT NULL COMMENT 'LLM 출력 토큰 수',
    values_edited TINYINT(1) NOT NULL DEFAULT 0 COMMENT '직원이 LLM 값을 고치거나 채웠는가',
    status VARCHAR(20) NOT NULL COMMENT '실행 상태 (설계서 §3.4)',
    stopped_step INT NULL COMMENT '멈춘 단계 번호 (1부터)',
    created_at DATETIME NOT NULL COMMENT '생성 시각 (UTC)',
    started_at DATETIME NULL COMMENT '실행 시작 시각 (UTC)',
    finished_at DATETIME NULL COMMENT '종료 시각 (UTC)',
    PRIMARY KEY (id),
    INDEX ix_desktop_run_user (user_id, created_at)
) ENGINE=InnoDB COMMENT='PC 작업 실행 기록. 요청문·입력값·화면 값은 저장하지 않는다';
