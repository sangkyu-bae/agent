-- document-theme Design §3.3: 문서 테마 공유 라이브러리.
-- 소유/visibility 구조는 skill_definition(V033) 차용. 로고는 200KB 상한(애플리케이션 검증).
--
-- ⚠️ FK 콜레이션 주의(errno 3780, V037 선례): departments는 SQLAlchemy create_all로
-- 생성되어 DB 기본 콜레이션을 사용한다. 테이블 레벨 COLLATE를 명시하지 않아
-- document_theme도 DB 기본 콜레이션을 상속 → FK 컬럼 정합.
CREATE TABLE document_theme (
    id            VARCHAR(36)  NOT NULL COMMENT '테마 ID (UUID)',
    user_id       VARCHAR(100) NOT NULL COMMENT '소유자 user_id',
    name          VARCHAR(100) NOT NULL COMMENT '테마 이름',
    description   VARCHAR(500) NOT NULL DEFAULT '' COMMENT '테마 설명',
    spec          JSON         NOT NULL COMMENT 'ThemeSpec (schema_version 포함)',
    logo          MEDIUMBLOB   NULL     COMMENT '로고 원본 (PNG/JPEG)',
    logo_mime     VARCHAR(20)  NULL     COMMENT '로고 MIME (image/png|image/jpeg)',
    visibility    ENUM('private','department','public') NOT NULL DEFAULT 'private' COMMENT '공개 범위',
    department_id VARCHAR(36)  NULL     COMMENT '부서 공개 시 부서 ID',
    status        VARCHAR(20)  NOT NULL DEFAULT 'active' COMMENT 'active|deleted (소프트 삭제)',
    created_at    DATETIME     NOT NULL COMMENT '생성 시각 (UTC)',
    updated_at    DATETIME     NOT NULL COMMENT '수정 시각 (UTC)',
    PRIMARY KEY (id),
    CONSTRAINT fk_document_theme_dept FOREIGN KEY (department_id)
        REFERENCES departments(id) ON DELETE SET NULL,
    INDEX ix_document_theme_user (user_id),
    INDEX ix_document_theme_vis (visibility),
    INDEX ix_document_theme_dept_vis (department_id, visibility),
    INDEX ix_document_theme_status (status)
) ENGINE=InnoDB COMMENT='문서 테마 공유 라이브러리 — 문서생성기 산출물 모양 (document-theme)';
