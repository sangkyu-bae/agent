-- ma-industry-f2 §3.5 — 재무 건전성(F2) 서버 판정 모드
-- off: 계산·기록 안 함 · shadow: gate 에 기록만 · live: 판단 사실에 넣고 F2 를 서버 값으로
ALTER TABLE ma_setting
    ADD COLUMN industry_f2_mode VARCHAR(8) NOT NULL DEFAULT 'shadow' COMMENT '재무 건전성(F2) 서버 판정 모드 off|shadow|live';
