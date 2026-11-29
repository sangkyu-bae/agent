## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 섹터가 데이터가 아니라 모델 문장이고, 매수 점수 기준이 비어 있어 판단을 재현·설명할 수 없다 |
| **WHO** | 시장 분석 운영자(MARKET_ANALYSIS_MANAGE 권한자). 기준값을 설정하고 판단 결과를 검토하는 사람 |
| **RISK** | KIS 마스터 업종 공백(코스닥 12%), 기준이 엄격해져 모든 후보 skip, 시스템 지침 4,000자 상한 |
| **SUCCESS** | 실회차 섹터 확정률 ≥95%, 섹터 한도 규칙 동작, 같은 입력 점수 편차 ≤1, 건너뜀 사유 100% 코드화 |
| **SCOPE** | m1 KIS → m2 도메인·V106 → m3 판단 사실 → m4 기준 블록·지침 → m5 청산 → m6 API·화면 → m7 실측 |

# ma-judgement-criteria 갭 분석 (Check)

> **Summary**: 설계 v0.5와 구현(idt · idt_front · mcp-kis-server, 미커밋)을 정적으로 대조했다. Critical 0건, Important 2건, Minor 7건. 정적 Match Rate는 **94.8%**다.
>
> **Plan**: `docs/01-plan/features/ma-judgement-criteria.plan.md` (v0.1)
> **Design**: `docs/02-design/features/ma-judgement-criteria.design.md` (v0.5)
> **Implementation**: `wt/ma-judgement-criteria/{idt,idt_front}`, `wt/mcp-kis-sector/mcp-kis-server`
> **Analysis Date**: 2026-11-30
> **방식**: 정적 분석만 했다(gap-detector). 회귀 결과와 SC 실측은 설계 §8.6과 실행 기록을 인용한다. 설계 버전 이력(v0.2~v0.5)에 적힌 의도적 변경은 갭으로 세지 않았다.
> **회귀(m7 수정 후 최종)**: idt 14,060 통과 · 61 실패(= 기존 기준선 목록과 동일), market_analysis 552+ 통과, 프론트 56 통과, KIS 890 통과.

---

## 1. Strategic Alignment

| 질문 | 판정 | 근거 |
|------|:----:|------|
| WHY(섹터가 자유 문장이다)를 해결했는가 | ✅ | 매수 JSON에서 `sector`를 받지 않는다(`verdict_parser.py:63`). 섹터는 회차가 KIS 마스터에서 정한다(`round_runner.py:247-250` → `sectors.py:47-68`). 포지션·판단 저장값도 이 섹터에서 온다(`judgement.py:293-294, 350-352`) |
| WHY(점수 기준이 비어 재현이 안 된다)를 해결했는가 | ✅ | 점수 기준표와 진입 조건을 설정값으로 코드가 만든다(`criteria_block.py:42-49, 162-206`). 서버가 신호 수를 덮어쓰고, 추세 게이트에 걸리면 점수를 4점으로 묶는다(`judgement.py:117-145`). 실측 편차 0(§8.6 SC-4) |
| "사실은 코드, 해석은 모델, 진입은 다시 코드" 원칙 | ✅ | 사실 계산 `facts.py:233-258`, 판정 규칙 `judgement_facts.py:143-192`, 진입 재검증 `account.py:128-200`, 섹터 한도 `sector.py:120-144` |
| 운영자 수정본 존중 | ✅ | 기본 지침 교체는 버튼+확인 대화상자(`RoleAgentTable.tsx:148-186`), 교체 범위는 지침뿐(`agent_creator.py:96-102`) |
| AGPL 경계 | ✅ | 자체 문장 주석(`default_prompts.py:8`, `criteria_block.py:7`, `judgement_facts.py:7-8`), prism-insight 고유 문구 없음 |

전략과 어긋나는 곳은 없다.

---

## 2. Success Criteria / Functional Requirements

### 2.1 Success Criteria (Plan §4.1)

| SC | 판정 | 근거 |
|----|:----:|------|
| SC-1 섹터 확정률 ≥95%, 미확인은 사유 기록 | ⚠️ Partial | 확정률 **100%(82/82)**, KIS 76·DART 6(§8.6). 그러나 KIS가 주는 `reason`을 `_from_kis`가 버리고(`sectors.py:28-39`), KIS 호출 실패도 로그만 남긴다(`sectors.py:84-89`). 실측 미확인 0건이라 드러나지 않음 → **I-1** |
| SC-2 4번째 같은 섹터가 SECTOR_LIMIT | ✅ Met | `sector.py:135-138`, `judgement.py:315-327`. 실측 report 28·31 |
| SC-3 인용 수치 = 원자료 | ✅ Met | `criteria_block.py:78-143`, 표본 7/7 일치(§8.6) |
| SC-4 점수 편차 ≤1 | ✅ Met | 편차 0(3·3, 6·6, 6·6), `judgement.py:121-124` |
| SC-5 skip 사유 100% 코드화 | ✅ Met | `verdict_parser.py:119-124`, `judgement.py:142-143, 166-171`, `default_prompts.py:136-137`. 실측 6/6 |
| SC-6 reset이 역할 하나의 지침만 | ✅ Met | `commands.py:220-227`, `agent_creator.py:99` |
| SC-7 기준 블록 수치 = EntryGatePolicy 설정값 | ✅ Met | `criteria_block.py:163-164` ↔ `account.py:153, 193`, 정렬 테스트 있음 |
| SC-8 회귀 | ✅ Met | 61 실패 = 기준선, 신규 실패 0 |

**SC 달성: 7 Met / 1 Partial / 0 Not Met**

### 2.2 Functional Requirements (Plan §3.1)

| FR | 판정 | 근거 |
|----|:----:|------|
| FR-01 KIS 마스터 업종 파싱 + 지수 마스터 | ✅ | `kis_master.py:66-67`, `domain/models.py:143-145`, `application/ports.py:223` |
| FR-02 섹터 조회 도구 | ✅ | `server.py:516-536`, `application/sectors.py:31, 58-61` |
| FR-03 지수 도구가 업종 코드 | ✅ | `server.py:488`(v0.2 `index` 재사용), `evidence.py:64-82` |
| FR-04 회차 일괄 섹터 저장, JSON sector 제거 | ✅ | `round_runner.py:247-259`, `report.py:117-149`, `judgement.py:293-294, 350-352`, `account_repository.py:104-113, 228` |
| FR-05 SECTOR_LIMIT·RATIO·UNKNOWN | ✅ | `sector.py:120-144`, `judgement.py:148-163` |
| FR-06 판단 사실 계산 | ✅ | `facts.py:112-258`, `evidence.py:32, 34` |
| FR-07 신호 5종·추세 게이트·과열 | ✅ | `judgement_facts.py:31-36, 143-192` |
| FR-08 근거 상태 코드 | ⚠️ | 정의·판정·문장은 있으나 섹터 조회 실패 상태(`evidence_status.sector`)가 없음 → **I-1** |
| FR-09 기준 블록 | ✅ | `criteria_block.py:162-206`, `judgement.py:388-406` |
| FR-10 매수 JSON v2 | ✅ | `verdict_parser.py:29-43, 62-128`, `judgement.py:126-145` |
| FR-11 MOMENTUM_BELOW_MIN·TREND_GATE | ✅ | `account.py:180, 185-200` |
| FR-12 트레일링·래칫·목표가 | ✅ | `account.py:206-293`, `positions.py:229-300, 369-401, 443-456` |
| FR-13 섹션 지침 6개 | ✅ | `default_prompts.py:44-104`, `report.py:68-72` |
| FR-14 reset-prompt API + 확인 | ✅ | `market_analysis_router.py:497-529`, `commands.py:199-243`, `RoleAgentTable.tsx:148-186` |
| FR-15 설정 필드 + 화면 | ✅ | `setting.py:64-79`, `setting_validation.py:94-115`, V106, `SettingsTab.tsx:236-283` |
| FR-16 섹터 분포·포지션·리포트·사유 라벨 | ⚠️ | 분포·최고가·판단 사실 카드·라벨은 있음. 판단 상세의 신호 수 불일치·점수 상한·구 지침 reset 권고 표시가 없음 → **I-2** |

**FR 달성: 14 Met / 2 Partial / 0 Not Met**

---

## 3. Match Rate (정적)

| 축 | 점수 | 근거 |
|----|:----:|------|
| Structural | 96% | 설계 §11.1 파일 모두 있음. 감점: 판단 상세 v2 표시 누락(I-2), PositionDetail 섹터·최고가 미확인 |
| Functional | 92% | 자리만 채운 구현 없음. 감점: I-1(−3), I-2(−2), M-2·M-3·M-4(−3) |
| Contract | 97% | 3-way 7/7 PASS. 감점: 404 코드 이름(M-1), reset actor_id(M-5) |

API 계약 3-Way: settings 10필드 · reset-prompt · dashboard sector_distribution · positions V106 키 · reports header_facts 새 키 · decisions gate 새 키(UI 표시는 I-2) · KIS get_sector_info ↔ SectorResolver(`reason` 미사용, I-1) — 모두 PASS.

```
Overall (static) = 96×0.2 + 92×0.4 + 97×0.4 = 19.2 + 36.8 + 38.8 = 94.8%
```

**Overall Match Rate: 94.8%** (기준 90% 이상)

---

## 4. Gap 목록

### 🔴 Critical — 없음

### 🟠 Important

| ID | 위치 | 문제 | 고치는 방법 |
|----|------|------|-------------|
| I-1 | `sectors.py:28-39, 81-89`, `facts.py:34-40` | 섹터 미확인 사유를 남기지 않는다. KIS 종목별 `reason`을 버리고, KIS 호출 실패 시 빈 dict → board 도 None 이라 시장 지수까지 계획되지 않으며 근거 상태는 `NOT_REQUESTED` 가 된다 | `SectorInfo.reason` 추가·`to_dict` 포함, `_from_kis` 가 reason 을 옮김, KIS 실패 배치는 `reason="SOURCE_UNAVAILABLE"`, `evidence_status.sector` 추가. 테스트 2건 |
| I-2 | `idt_front/src/pages/MarketAnalysisPage/` 판단 상세 | 설계 §6.1·§7의 신호 수 불일치(`gate.momentum.mismatch`)·점수 상한(`gate.score.capped`)·구 지침 에이전트 reset 권고 표시가 없다 | 판단 상세에서 gate 를 읽어 표시, 타입 추가, Vitest 1건 |

### 🟡 Minor

| ID | 위치 | 문제 | 고치는 방법 |
|----|------|------|-------------|
| M-1 | `market_analysis_router.py:517` | 404 코드 이름이 설계 `ROLE_AGENT_NOT_FOUND` 와 다른 `MA_ROLE_AGENT_NOT_FOUND`(모듈 접두 관례) | 설계 문서 갱신 |
| M-2 | `journal.py:48, 234` | 복기 `_EXIT_TEXT` 에 trail·trend 없음 | 라벨 추가(positions 와 공통화) |
| M-3 | `judgement.py:307-313` | 시세 조회 실패 경로에서 재검증 기록(gate evidence) 유실 | 이 분기에도 `checked.evidence` 기록 |
| M-4 | `positions.py:181, 190` | late_round 를 회차 예정 시각이 아닌 실행 시각으로 판단 | 예정 시각 인자화 또는 설계 갱신 |
| M-5 | `ports.py:412-414`, `agent_creator.py:96-102` | reset 포트에 actor_id 없음(로그로만 남음) | 포트 확장 또는 설계 갱신 |
| M-6 | `account.py:130-182`(53줄), `positions.py:250-300`(51줄) 외 기존 장함수 | 40줄 규칙 초과 | 이번 변경분만 분리(`_level_reasons`, `_record_exit`) |
| M-7 | `facts.py:123`, `positions.py:235` | 진입일 장중 고가가 최고가에 포함될 수 있음, 봉 `ts` 형식 가정(확신도 <80%) | 진입일 고가 제외, ts 형식 픽스처 고정 |

---

## 5. 규칙 준수

| 항목 | 결과 |
|------|:----:|
| domain → application/infrastructure import 없음 | ✅ |
| 계산은 application, MCP·DB 는 infrastructure | ✅ |
| if 중첩 ≤2 | ✅ |
| 함수 ≤40줄 | ⚠️ M-6 |
| DDL COMMENT (V106 16개 변경 모두) | ✅ |
| AGPL(복사 0) | ✅ |
| 지침 ≤4,000자 | ✅ |
| 프론트 상수 규칙(`as const` 는 `src/types`) | ✅ |

---

## 6. Decision Record 검증

섹터 출처 KIS · 코스닥 공백 DART 보충 · 업종명 기준 한도 · 종목 수+비율 · 지침+코드 재검증 · 설정값→블록 · 기본값 버튼 · 판단 사실 application 순수 함수 · 일봉 260/250 · 목표가 마일스톤·래칫 · Option C · v0.3~v0.5 변경 — **모두 준수**, 벗어난 구현 없음.

---

## 7. Runtime Verification Plan

- L1: settings 422/200, reset-prompt 200/403/422, dashboard `sector_distribution` 배열 (TestClient 테스트로 이미 확인됨 — `tests/api/test_market_analysis_api.py`)
- L2: 설정 저장, 기본 지침 바꾸기 취소/확인, 섹터 분포 카드 (Vitest `judgementCriteria.test.tsx` 로 확인됨), 판단 상세 표시(I-2 수정 후)
- L3: 평일 실회차 섹터 확정률·미확인 사유(I-1 수정 후), KIS 실패 회차의 `evidence_status.sector`, 14:00 이후 트레일링 청산

---

## 8. 권장 조치

1. **I-1** 섹터 미확인 사유·조회 실패 상태 저장
2. **I-2** 판단 상세 v2 표시
3. (같이) M-2 복기 라벨, M-3 시세 실패 경로 기록, M-6 이번 변경으로 40줄 넘긴 함수 분리
4. (문서) M-1, M-4, M-5

Match Rate 94.8% ≥ 90%. Important 2건 수정 후 report 진행을 권장한다.

---

## 9. Act-1 결과 (2026-11-30)

| ID | 조치 | 근거 |
|----|------|------|
| I-1 | ✅ `SectorInfo.reason`(KIS reason 보존, 조회 실패 `SOURCE_UNAVAILABLE`) · `evidence_status.sector`(OK/NOT_IN_INPUT/SOURCE_UNAVAILABLE/NOT_REQUESTED) | `sector.py` · `sectors.py` · `facts.sector_status` · 테스트 3건 |
| I-2 | ✅ 판단 상세·관심종목에 신호 수 불일치 · 점수 상한 · 이전 지침 reset 권고 (`decisionGateNotes`) | `utils/marketAnalysis.ts` · `WatchlistTab` · `ReportDetail` · Vitest 5건 |
| M-2 | ✅ 복기 `_EXIT_TEXT` 에 trail·trend | `journal.py` |
| M-3 | ✅ 시세 실패 경로에도 gate 재검증 기록 | `judgement.py` |
| M-6 | ✅ `EntryGatePolicy.check` 53→37줄(`_level_reasons`), `PositionManager._one` 51→37줄(`_record_exit`) | AST 줄 수 확인 |
| M-1·M-4·M-5 | ✅ 설계 v0.6 에 확정 기록 (404 코드명, late_round 실행 시각 기준, reset 수정자 로그) | 설계서 §4.2·§5.4 |
| M-7 | 이월 — 진입일 장중 고가 포함 여부(확신도 <80%) | 실회차 관찰 후 판단 |

재산정(정적): Structural 98 · Functional 98 · Contract 99 → **98.6%**. 남은 갭은 M-7(관찰 항목) 1건.
시장 분석 테스트 556 통과, 프론트 61 통과, ruff·eslint 0.

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.2 | 2026-11-30 | Act-1 — Important 2·Minor 5 반영, 문서형 Minor 3 설계 확정, 98.6% | 배상규 |
| 0.1 | 2026-11-30 | 첫 Check. 정적 Match Rate 94.8%(S 96 · F 92 · C 97), Important 2 · Minor 7 | gap-detector |
