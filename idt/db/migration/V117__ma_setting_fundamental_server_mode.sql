-- ma-server-f1-f3 §3.4 — 재무 확인 F1(수익성)·F3(성장성) 서버 판정 모드
-- off: 판정 안 함 · shadow: gate.fundamental_f13 에 기록만 · live: F1·F3 를 서버 값으로 덮어씀
ALTER TABLE ma_setting
    ADD COLUMN fundamental_server_mode VARCHAR(8) NOT NULL DEFAULT 'shadow' COMMENT '재무 확인 F1·F3 서버 판정 모드 off|shadow|live';
