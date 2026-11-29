-- document-theme Design §3.3: 문서 유형 → 테마 소프트 참조 (NULL = 테마 없음, 기존 동작).
-- FK를 두지 않는다(D13): 테마는 소프트 삭제가 기본이고 실행 시점에 status로 판정한다.
ALTER TABLE document_generation_type
    ADD COLUMN theme_id VARCHAR(36) NULL COMMENT 'document_theme.id (소프트 참조)' AFTER output_format,
    ADD INDEX ix_document_generation_type_theme (theme_id);
