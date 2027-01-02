# Archive Index — 2027-01

| Feature | Phase | Match Rate | Archived At | Path |
|---------|-------|:----------:|-------------|------|
| sub-agent-reference-integrity | completed | 100% (Check 91% → Act-1 Critical 1·Important 2·Minor 3, SC 7/7, 실서버 화면 확인은 Act-1 전, PR #320) | 2027-01-02 | [sub-agent-reference-integrity/](sub-agent-reference-integrity/) |

## 이월 항목 (Carry-over)

> 아카이브 시점에 미완이었던 항목. 후속 사이클 진입 전 확인할 것.

| Feature | 이월 항목 | 성격 | 진입 조건 |
|---------|----------|------|-----------|
| sub-agent-reference-integrity | 배포 뒤 확인 — 로컬 DB 에는 끊긴 참조가 없었고 운영 DB 는 확인하지 못함 | 실측 | 배포 시 |
| sub-agent-reference-integrity | 편집 → 목록 → 하위 삭제 → 다시 편집 순서와, 볼 수 없는 하위를 개수로 표시하는 화면은 자동 테스트로만 확인 | 경미 | 주변 수정 시 |
| sub-agent-reference-integrity | 승인 재개 답변, 다시 연 대화, 빌더의 테스트 채팅, 외부 웹훅에는 제외 안내가 없음 | 제약 | 사용자 요구 시 |
| sub-agent-reference-integrity | `GET /api/v1/agents/{agent_id}` 가 읽기 권한을 확인하지 않아, ID 를 아는 로그인 사용자가 남의 비공개 에이전트 시스템 프롬프트를 볼 수 있음. 기존 문제 | 결함 (높음) | 다음 사이클 1순위 |
| sub-agent-reference-integrity | 권한 없는 하위를 붙일 때 오류 문구에 그 에이전트의 이름이 들어감. 기존 문제 | 결함 (중간) | 상세 읽기 권한과 함께 |
