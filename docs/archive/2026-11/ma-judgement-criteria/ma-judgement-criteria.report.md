# ma-judgement-criteria Completion Report

> **Summary**: 시장 분석 모듈의 섹터를 데이터(KIS 업종 + DART 보충)로 정하고, 판단 사실을 서버가 계산해 기준 블록으로 넘기며, 매수·매도 지침을 기준표 중심으로 다시 쓰고, 진입·청산 규칙이 같은 기준을 코드로 다시 적용하도록 바꿨다.
>
> **Project**: sangplusbot (Agent Builder) — idt · idt_front · agent_mcp(mcp-kis-server)
> **Author**: 배상규
> **Completed**: 2026-11-30
> **Match Rate**: 98.6% (정적, Act-1 후) · 첫 Check 94.8%
> **Status**: 완료 · 미커밋 (worktree `../wt/ma-judgement-criteria`, agent_mcp `../wt/mcp-kis-sector`)

---

## Executive Summary

### 1.1 Project Overview

| 항목 | 내용 |
|------|------|
| Feature | ma-judgement-criteria (섹터 데이터화 · 판단 사실 코드 계산 · 지침 기준표) |
| 계기 | prism-insight(AGPL) 구조 비교에서 우리 섹터는 모델의 자유 문장이고 점수 기준표·섹터 한도가 없음을 확인 |
| 기간 | 2026-11-29 ~ 2026-11-30 (Plan → Design → Do m1~m7 → Check → Act-1) |
| 범위 | 3개 저장소(idt · idt_front · agent_mcp KIS), 마이그레이션 V106 |

### 1.2 Results Summary

| 항목 | 결과 |
|------|------|
| Plan FR | 16/16 Met (첫 Check 14 Met · 2 Partial → Act-1 에서 해소) |
| Plan SC | 8/8 Met (첫 Check SC-1 Partial → Act-1 에서 해소) |
| Match Rate | 94.8% → **98.6%** (Structural 98 · Functional 98 · Contract 99) |
| 회귀 | idt 14,064 통과 · 61 실패(= master 기준선과 목록 동일, 신규 0) · KIS 890 통과 · 프론트 시장 분석 61 통과 |
| 실측 | 실제 KIS·DART·Perplexity·LLM 으로 종목 9회 분석(3종목 × 3) |

### 1.3 Value Delivered

| 관점 | 결과 |
|------|------|
| **Problem** | 섹터가 모델 문장이라 묶어 셀 수 없었고, 매수 점수 기준이 한 줄이라 판단을 재현·설명할 수 없었다 |
| **Solution** | 섹터는 KIS 종목 마스터 지수업종(중→대분류) + 코스닥 공백은 DART KSIC 로 정한다. 이동평균·거래량·수급·52주 고점·업종 흐름은 서버가 계산하고, 기준표·진입 조건은 설정값으로 코드가 만들어 넘긴다. 진입·청산 규칙이 같은 설정을 다시 적용한다 |
| **Function/UX Effect** | 섹터 확정률 **100%**(82/82), 같은 섹터 3종목 보유 시 4번째 진입 `SECTOR_LIMIT`, 같은 입력 2회 점수 편차 **0**, 미진입 사유 **100% 코드화**, 리포트·대시보드·설정·역할 표에 새 정보와 '기본 지침으로 바꾸기' |
| **Core Value** | 판정에 쓰는 사실은 코드가, 해석은 모델이, 진입은 다시 코드가 한다. 실측 중 찾은 결함 수정으로 종목당 비용도 **$0.60~0.86 → $0.34~0.37** 로 내려갔다 |

## 1.4 Success Criteria Final Status

| SC | 기준 | 최종 | 근거 |
|----|------|:----:|------|
| SC-1 | 섹터 확정률 ≥95%, 미확인은 사유 기록 | ✅ | 100%(KIS 76 · DART 6), 미확인 사유 `SectorInfo.reason`·`evidence_status.sector`(Act-1) |
| SC-2 | 같은 섹터 3종목 → 4번째 SECTOR_LIMIT | ✅ | 실측 report 28·31 gate 에 `SECTOR_LIMIT(전기·전자 3>=3)` |
| SC-3 | 인용 수치 = 원자료 | ✅ | 표본 report 28 서버 값 7/7 그대로 인용 |
| SC-4 | 같은 입력 점수 편차 ≤1 | ✅ | 3·3, 6·6, 6·6 (편차 0) |
| SC-5 | skip 사유 100% 코드화 | ✅ | 6/6 코드, 목록 밖 0, 모델·서버 신호 수 불일치 0 |
| SC-6 | reset 이 한 역할 지침만 바꿈 | ✅ | 플랫폼 UpdateAgentUseCase 에 system_prompt 만 전달, 로컬 11개 실제 교체 |
| SC-7 | 기준 블록 수치 = 진입 규칙 설정값 | ✅ | 체제 5개 정렬 테스트 |
| SC-8 | 회귀 | ✅ | 신규 실패 0 |

**Overall: 8/8 criteria met**

## 1.5 Decision Record Summary

| 출처 | 결정 | 준수 | 결과 |
|------|------|:----:|------|
| Plan | 섹터 출처 = KIS 종목 마스터 업종 | ✅ | 실제 파일로 위치 확인(`tail[3:7]`·`[7:11]`), 확정률 100% |
| Plan | 한도 = 종목 수 + 비율 | ✅ | 최대 3종목 · 보유 4종목부터 30% |
| Plan | 지침 + 코드 재검증 | ✅ | 신호 수 덮어쓰기 · 추세 게이트 4점 상한 · 진입 사유 4종 추가 |
| Plan | 기존 에이전트 지침은 버튼으로만 교체 | ✅ | 로컬 11개를 같은 유스케이스로 교체, 이전 지침 백업 |
| Design | 설계안 C(새 파일 idt 5 · KIS 2) | ✅ | 구조 그대로 |
| Design | 코스닥 공백은 DART KSIC 보충 | ✅ | 실측 6건 보충(코스닥 IT 서비스 1033 · 통신 1032) |
| Design | 목표가는 마일스톤, 청산은 손절·트레일링·추세 약화, 손절 래칫(prism 개념, 코드·문장 자체) | ✅ | `ExitPolicy.decide` · `StopRatchet` |
| Design | 일봉 상한 260 / 수집 250 | ✅ | KIS 설정 기본값 260 |
| 사용자 | 매수·매도·기술적 분석 지침 초안 검토 후 같은 틀로 확정 | ✅ | 지침 11개, 최대 2,033자 |

## 2. Related Documents

| 단계 | 문서 |
|------|------|
| Plan | `docs/01-plan/features/ma-judgement-criteria.plan.md` |
| Design | `docs/02-design/features/ma-judgement-criteria.design.md` (v0.6, §8.6 실측) |
| Check | `docs/03-analysis/ma-judgement-criteria.analysis.md` (v0.2) |
| 선행 | `docs/archive/2026-11/stock-analysis-agents/` |

## 3. Completed Items

### 3.1 Functional Requirements

| ID | 내용 | 상태 |
|----|------|:----:|
| FR-01~03 | KIS 마스터 업종 파싱 · 업종 지수 마스터 · `get_sector_info` · `get_index_history` 업종 코드 | ✅ |
| FR-04~05 | 회차 일괄 섹터 확정·저장, 매수 JSON sector 제거, SECTOR_LIMIT·RATIO·UNKNOWN | ✅ |
| FR-06~08 | 판단 사실 계산 · 모멘텀 신호 5종 · 추세 게이트 · 과열 · 근거 상태 코드 | ✅ |
| FR-09~11 | 기준 블록 · 매수 JSON v2 · MOMENTUM_BELOW_MIN·TREND_GATE | ✅ |
| FR-12 | 트레일링 · 래칫 · 목표가 마일스톤 | ✅ |
| FR-13 | 섹션 지침 6개 재작성, 시장·섹터 섹션 업종·시장 지수 근거 | ✅ |
| FR-14 | reset-prompt API + 확인 대화상자 | ✅ |
| FR-15 | 설정 10필드 + 화면 | ✅ |
| FR-16 | 섹터 분포 · 최고가·목표가 도달 · 판단 사실 카드 · 사유 라벨 · 재검증 표시 | ✅ |

### 3.2 Non-Functional Requirements

| 항목 | 목표 | 결과 |
|------|------|------|
| 비용 | 종목당 +20% 이내 | 이번 기능 이전 리포트 평균 $0.81 → **$0.34~0.37** (감소) |
| 호출량 | 섹터 조회 회차당 1회 | KIS 100개씩 일괄 + 공백 종목만 DART |
| 지침 길이 | 역할별 ≤4,000자 | 최대 2,033자(매수 판단), 기준 수치는 블록으로 |
| 재현성 | 점수 편차 ≤1 | 0 |
| 라이선스 | prism-insight 문장·수치표 복사 0 | 자체 문장, 수치는 설정·`JudgementParams` |
| 아키텍처 | domain 순수 | 위반 0 |

### 3.3 Deliverables

| 종류 | 위치 |
|------|------|
| KIS MCP | `agent_mcp/mcp-kis-server` — `kis_index_master.py`(신규), `application/sectors.py`(신규), 마스터 업종 필드, 지수 도구 업종 코드, 봉 상한 260 |
| 도메인 | `idt/src/domain/market_analysis/{sector.py, judgement_facts.py}`(신규), `setting.py` · `setting_validation.py` · `account.py` · `report.py` · `tool_policy.py` |
| 애플리케이션 | `{sectors.py, facts.py, criteria_block.py}`(신규), `evidence.py` · `pipeline.py` · `judgement.py` · `verdict_parser.py` · `positions.py` · `default_prompts.py` · `commands.py` · `queries.py` · `round_runner.py` · `journal.py` |
| 인프라·API | `models.py` · `repositories.py` · `account_repository.py` · `query_repository.py` · `adapters/agent_creator.py`(PlatformAgentPromptWriter) · `market_analysis_router.py` · `market_analysis_di.py` · `main.py`(배선 1곳) |
| DB | `db/migration/V106__ma_judgement_criteria.sql` (로컬 적용됨) |
| 프론트 | types · service · hooks · utils · constants · SettingsTab · RoleAgentTable · DashboardTab · PositionsTab · ReportDetail · WatchlistTab · `judgementCriteria.test.tsx`(신규) |

## 4. Incomplete Items

### 4.1 Carried Over

| 항목 | 이유 | 다음 할 일 |
|------|------|-----------|
| M-7 진입일 장중 고가가 최고가에 포함될 수 있음 | 확신도 <80%, 실회차 관찰 필요 | 평일 회차에서 트레일링 활성 시점 확인 |
| 평일 실회차 1회 | 실측일이 일요일이라 회차 실행기 대신 같은 부품을 직접 호출 | 평일에 수동 회차로 회차 전체 흐름 확인 |
| 업종별 재무 해석(금융·지주·적자 바이오) | Plan 범위 밖 | 다음 사이클 후보 |
| 주도·소외 섹터 매크로 판단 | Plan 범위 밖 | 다음 사이클 후보 |
| 손익비 하한 2.0 조정 검토 | 실측 3종목이 모두 RR 미달로 skip(강세장 표본 없음) | 회차 데이터가 쌓인 뒤 설정값으로 조정 |
| 배포 | 머지 완료(agent_mcp #6 → #156, 2026-11-30), 운영 미배포 | agent_mcp KIS 먼저 → idt(V106) → idt_front |

> **아카이브 시점 추가 (2026-11-30)**: master 머지 후 실행 서버로 E2E — API 19/19(설정 저장·검증 422·대시보드 섹터 분포·리포트 `judgement_facts`·지침 초기화), 화면(설정 카드·초기화 확인창·판단 사실 카드·관심종목 게이트 사유) 통과. 보류 사유 중복 표시(모델 코드와 서버 `GATE:` 에 같은 코드가 오면 두 줄 + React key 중복)를 발견해 #157 로 수정했다.

### 4.2 Cancelled/On Hold

없음.

## 5. Quality Metrics

### 5.1 Final Analysis Results

| 지표 | 값 |
|------|----|
| Match Rate | 98.6% (S 98 · F 98 · C 99) |
| Critical / Important | 0 / 0 (Act-1 후) |
| 남은 Minor | 1 (M-7, 관찰) |
| 함수 길이 | 이번 변경으로 40줄 넘긴 함수 0 (Act-1 분리) |

### 5.2 Resolved Issues

| 이슈 | 발견 | 해결 |
|------|------|------|
| 업종 지수 마스터 끝 특수 행(`EE199ETN` 등)으로 마스터 전체 실패 | m1 실호출 | 숫자 4자리 아닌 행 건너뜀 |
| 일봉 근거가 오래된 쪽부터 잘려 기술 섹션이 일봉을 다시 받음(80k~160k 토큰) | m7 실측 | 최근 60봉 표 + 지침 1줄 → ~10.5k |
| 매수 판단이 재무 섹션을 못 봐 F1~F4 no_data | m7 실측 | 재무·기업 섹션을 판단 참고 자료로 |
| 섹터 미확인 사유·조회 실패 상태 미기록(I-1) | Check | `SectorInfo.reason`, `evidence_status.sector` |
| 판단 상세 재검증 표시 없음(I-2) | Check | `decisionGateNotes` |
| 복기 라벨·시세 실패 기록·장함수(M-2·M-3·M-6) | Check | 수정 |

## 6. Lessons Learned & Retrospective

### 6.1 What Went Well (Keep)
- **실제 파일·실호출을 설계 전에 봤다.** KIS 마스터 업종 위치와 코스닥 공백(12%)을 Design 단계에서 실측해 DART 보충을 설계에 넣었다. m1 실호출은 단위 테스트로는 못 잡을 특수 행 결함을 잡았다.
- **실측이 비용 결함을 드러냈다.** "점수 편차 0" 같은 지표만 봤으면 지나쳤을 토큰 낭비(근거 잘림)와 재무 확인 공백을 역할별 토큰·판단 JSON 을 직접 열어 찾았다.
- **기준 수치를 지침 밖에 둔 결정.** 지침 4,000자 상한을 피했고, 운영자가 설정만 바꾸면 모델과 서버가 같은 값을 본다(정렬 테스트로 고정).

### 6.2 What Needs Improvement (Problem)
- **근거 블록 잘림은 기존부터 있던 결함이었다.** 이전 사이클 리포트도 기술 섹션이 7k~222k 토큰으로 들쭉날쭉했는데 원인을 보지 않았다. 일봉을 250봉으로 늘린 이번 변경이 악화시켰다.
- **가장 작은 단위로 갈라 놓은 근거가 판단 단계에 안 갔다.** 섹션에 재무 확인 재료를 정리하게 해 놓고 정작 매수 판단에는 넘기지 않았다 — 데이터 흐름 끝까지 따라가 보는 테스트가 없었다.
- I-2 프론트 수정은 테스트와 구현을 한 번에 적용해 실패 확인 단계를 건너뛰었다.

### 6.3 What to Try Next (Try)
- 근거 블록을 넣는 곳마다 "잘리면 어느 쪽이 남는가"를 테스트로 고정한다.
- 새 판단 재료를 만들면, 그 재료를 실제로 받는 에이전트의 참고 자료에 들어가는지 확인하는 테스트를 같이 쓴다.
- 실측 때 역할별 토큰 분포를 기본으로 뽑는다(평균만 보지 않는다).

## 7. Process Improvement Suggestions

### 7.1 PDCA Process
- 실측(m7)을 Check 전에 둔 순서가 효과적이었다 — 정적 분석이 못 보는 비용·데이터 흐름 결함을 먼저 잡았다.
- gap-detector 는 30턴 한도에 걸리기 쉽다. 파일 목록과 "보고서 전문을 마지막 메시지로"를 처음부터 지정하고, 한도에 걸리면 탐색을 멈추고 쓰게 한다.

### 7.2 Tools/Environment
- 일요일에는 수동 회차가 휴장으로 건너뛴다 — 인프로세스 실측은 `TestClient(app)` + `client.portal.call(...)` 로 같은 부품을 직접 부르는 방식이 통했다.
- `python -I` 는 `PYTHONIOENCODING` 을 무시한다 → `-X utf8`. 셸 히어독의 `\n` 은 실제 개행이 되므로 코드 편집은 스크립트 파일로.
- KIS 컨테이너를 1분 안에 두 번 띄우면 토큰 발급 제한에 걸린다.

## 8. Next Steps

### 8.1 Immediate
- [ ] 커밋·PR — agent_mcp KIS(`wt/mcp-kis-sector`) 먼저, 그다음 idt+idt_front(`wt/ma-judgement-criteria`)
- [ ] 평일 수동 회차 1회로 회차 전체 흐름 확인(M-7 관찰 포함)
- [ ] `/pdca archive ma-judgement-criteria`

### 8.2 Next PDCA Cycle 후보
| 항목 | 이유 |
|------|------|
| 업종별 재무 해석(금융·지주 판별) | 에코프로(지주)가 KIS 에서 '금융'으로 분류됨, F2 부채비율이 금융업에 맞지 않음 |
| 주도 섹터 판단 | 지금은 업종 지수 수치만 씀 |
| 손익비·최소 점수 기본값 보정 | 회차 데이터 축적 후 |

## 9. Changelog

### v1.0.0 (2026-11-30)
**Added**
- KIS `get_sector_info`, 업종 지수 마스터, `get_index_history` 업종 코드
- 섹터 확정(KIS + DART 보충), 섹터 한도(종목 수 + 비율)
- 판단 사실 계산, 모멘텀 신호 5종, 추세 게이트, 근거 상태 코드
- 판단 기준 블록, 매수 JSON v2(F1~F4 · 신호 수 · 미진입 코드)
- 청산 v2(트레일링 · 추세 약화 · 손절 래칫 · 목표가 마일스톤)
- reset-prompt API와 '기본 지침으로 바꾸기' 버튼, 섹터 분포 카드, 판단 사실 카드, 재검증 표시
- V106 (ma_setting 10 · ma_position 4 · ma_decision 1 컬럼)

**Changed**
- 지침 11개 재작성(기준 수치는 블록으로), 일봉 수집 250봉, 일봉 근거는 최근 60봉 표
- 매수 판단 참고 자료에 재무·기업 섹션

**Fixed**
- 일봉 근거 앞부분 잘림으로 인한 토큰 낭비(기존 결함)

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 1.0 | 2026-11-30 | 완료 보고서 | 배상규 |
