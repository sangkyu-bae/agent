-- document_metadata.kb_id 콜레이션을 knowledge_base.id 와 맞춘다.
--
-- 원인: document_metadata 는 V014 에서 COLLATE=utf8mb4_unicode_ci 로 만들었고
-- V047 이 kb_id 를 콜레이션 지정 없이 추가했다. 컬럼은 DB 기본값이 아니라
-- 테이블 기본값을 따르므로 kb_id 는 utf8mb4_unicode_ci 가 됐다.
-- knowledge_base(V040)는 DB 기본값을 상속해, 기본값이 utf8mb4_0900_ai_ci 인
-- 환경에서는 두 컬럼 조인이 errno 1267(Illegal mix of collations)로 실패한다.
-- 증상: GET /api/v1/admin/dashboard/kb-breakdown 500.
--
-- 콜레이션 이름을 고정하지 않는다. knowledge_base.id 의 실제 값을 읽어 그대로
-- 적용하므로 DB 기본값이 다른 환경에서도 두 컬럼이 같아진다. 이미 같으면 값 변화 없음.
-- 타입·NULL 허용·기본값은 V047 그대로이고 kb_id 인덱스 3개는 MySQL 이 다시 만든다.
SET @kb_id_collation = (
    SELECT COLLATION_NAME
    FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA = DATABASE()
      AND TABLE_NAME = 'knowledge_base'
      AND COLUMN_NAME = 'id'
);

SET @align_kb_id_sql = REPLACE(
    'ALTER TABLE document_metadata MODIFY COLUMN kb_id VARCHAR(64) CHARACTER SET utf8mb4 COLLATE __KB_ID_COLLATION__ NULL DEFAULT NULL COMMENT ''knowledge_base.id 소프트 참조. NULL 은 일반 업로드''',
    '__KB_ID_COLLATION__',
    @kb_id_collation
);

PREPARE align_kb_id_stmt FROM @align_kb_id_sql;
EXECUTE align_kb_id_stmt;
DEALLOCATE PREPARE align_kb_id_stmt;
