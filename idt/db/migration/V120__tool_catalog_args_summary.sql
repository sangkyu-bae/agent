-- wizard-tool-dependencies §3.3 — 도구 입력 인자 요약 (MCP inputSchema, sync 갱신)
ALTER TABLE tool_catalog
    ADD COLUMN args_summary TEXT NULL COMMENT '도구 입력 인자 요약(MCP inputSchema, sync 갱신). NULL=없음';
