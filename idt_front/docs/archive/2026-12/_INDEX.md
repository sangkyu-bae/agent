# Archive Index — 2026-12

| Feature | Match Rate | Iterations | Archived | Documents |
|---------|:----------:|:----------:|----------|-----------|
| new-chat-session-keep | 100% (SC 7/7, PR #234·#235·#236) | 0 | 2026-12-04 | [Plan](new-chat-session-keep/new-chat-session-keep.plan.md) · [Design](new-chat-session-keep/new-chat-session-keep.design.md) · [Analysis](new-chat-session-keep/new-chat-session-keep.analysis.md) · [Report](new-chat-session-keep/new-chat-session-keep.report.md) |

## 이월 항목

| 출처 | 항목 | 종류 | 시점 |
|------|------|------|------|
| new-chat-session-keep | **새 대화 첫 턴 값 질문**: run `297145c4` 에서 `table_compute_worker` 는 강남 예금 합계 7,367 을 계산했지만 최종 답변이 무시하고 위키 미리보기 5행만 인용해 "미확인"(백엔드 table-compute-worker 경로) | 결함 | 다음 사이클 1순위 |
| new-chat-session-keep | 페이지를 열 때 만든 빈 '새 대화'가 목록에 남음(기존 동작) | 화면 | 요청 시 |
| new-chat-session-keep | outlet `setActiveSessionId` 를 하위 페이지가 직접 쓰면 `autoPickRef` 를 'used' 로 바꿔야 함(현재 호출자 없음) | 주의 | 하위 페이지에서 쓸 때 |
| new-chat-session-keep | 배포: idt_front 만, 설정·마이그레이션 없음 | 배포 | 다음 배포 |
