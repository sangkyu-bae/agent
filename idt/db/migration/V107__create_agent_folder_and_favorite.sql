-- sidebar-agent-folders Design §3.3: 사이드바 즐겨찾기 · 사용자 폴더 · 폴더 소속.
--
-- ⚠️ FK 콜레이션 주의(errno 3780, V037·V103 선례): 테이블 레벨 COLLATE를 명시하지 않아
-- DB 기본 콜레이션을 상속한다.
-- agent_id는 소프트 참조다. agent_definition은 소프트 삭제라 CASCADE가 동작하지 않으므로
-- 구독 해지·에이전트 삭제·자동 포크 시 정리는 애플리케이션(AgentPlacementService)이 맡는다.
-- FK는 같은 마이그레이션에서 만든 agent_folder_item → agent_folder 하나뿐이다.
CREATE TABLE user_agent_favorite (
    id         VARCHAR(36)  NOT NULL COMMENT '행 ID (UUID)',
    user_id    VARCHAR(100) NOT NULL COMMENT '사용자 ID',
    agent_id   VARCHAR(36)  NOT NULL COMMENT '에이전트 ID (소프트 참조)',
    created_at DATETIME     NOT NULL COMMENT '즐겨찾기 시각 (UTC)',
    PRIMARY KEY (id),
    UNIQUE KEY uq_user_agent_favorite (user_id, agent_id),
    INDEX ix_user_agent_favorite_agent (agent_id)
) ENGINE=InnoDB COMMENT='사이드바 즐겨찾기 (sidebar-agent-folders)';

CREATE TABLE agent_folder (
    id         VARCHAR(36)  NOT NULL COMMENT '폴더 ID (UUID)',
    user_id    VARCHAR(100) NOT NULL COMMENT '소유자 user_id',
    name       VARCHAR(30)  NOT NULL COMMENT '폴더 이름 (앞뒤 공백 제거)',
    sort_order INT          NOT NULL DEFAULT 0 COMMENT '수동 정렬 예약 (미사용)',
    created_at DATETIME     NOT NULL COMMENT '생성 시각 (UTC)',
    updated_at DATETIME     NOT NULL COMMENT '수정 시각 (UTC)',
    PRIMARY KEY (id),
    UNIQUE KEY uq_agent_folder_user_name (user_id, name),
    INDEX ix_agent_folder_user (user_id)
) ENGINE=InnoDB COMMENT='사이드바 사용자 폴더 (sidebar-agent-folders)';

CREATE TABLE agent_folder_item (
    folder_id  VARCHAR(36) NOT NULL COMMENT '폴더 ID',
    agent_id   VARCHAR(36) NOT NULL COMMENT '에이전트 ID (소프트 참조)',
    created_at DATETIME    NOT NULL COMMENT '추가 시각 (UTC)',
    PRIMARY KEY (folder_id, agent_id),
    INDEX ix_agent_folder_item_agent (agent_id),
    CONSTRAINT fk_agent_folder_item_folder FOREIGN KEY (folder_id)
        REFERENCES agent_folder(id) ON DELETE CASCADE
) ENGINE=InnoDB COMMENT='폴더-에이전트 소속 (다중 소속 허용)';

-- Plan FR-15: 기존 구독 고정을 즐겨찾기로 복사한다 (is_pinned 컬럼은 유지).
INSERT INTO user_agent_favorite (id, user_id, agent_id, created_at)
SELECT UUID(), s.user_id, s.agent_id, s.subscribed_at
FROM user_agent_subscription s
WHERE s.is_pinned = 1;
