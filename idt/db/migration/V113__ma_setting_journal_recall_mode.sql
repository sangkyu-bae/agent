-- ma-journal-recall §3.3 — 매매일지 비슷한 과거 거래 주입 모드
-- off: 안 함 · shadow: gate.journal_recall 에 고른 결과만 · on: 매수·매도 참고 자료에 넣음
ALTER TABLE ma_setting
    ADD COLUMN journal_recall_mode VARCHAR(8) NOT NULL DEFAULT 'shadow' COMMENT '매매일지 비슷한 과거 거래 주입 모드 off|shadow|on';
