# ma-missing-price-levels Analysis Report

> **Analysis Type**: Gap Analysis (Design v0.2 ↔ 구현, 정적 분석)
>
> **Project**: sangplusbot (idt · idt_front)
> **Analyst**: 배상규 (gap-detector 보조)
> **Date**: 2026-12-23
> **Design Doc**: [ma-missing-price-levels.design.md](ma-missing-price-levels.design.md)
> **대상**: worktree `wt/ma-missing-price-levels` (미커밋)

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 기술적 분석 섹션이 최근 고점·저점에서만 지지·저항을 골라, 현재가가 최근 고점에 있으면 목표가가 비고 손익비를 계산하지 못한다 |
| **WHO** | 시장 분석 기능을 운영하며 진입 기준을 조정하는 관리자 |
| **RISK** | 먼 고점이 목표가가 되면 손익비가 부풀어 진입이 늘어난다 — shadow 로 먼저 기록하고 사후 추적으로 확인한 뒤 전환한다 |
| **SUCCESS** | 12월 누락 12건을 저장된 일봉으로 다시 계산했을 때 목표가 누락 10건 모두에 후보가 나온다 · off 일 때 판단 결과가 지금과 같다 |
| **SCOPE** | 서버 후보 계산 → 매수 판단 기록·채움 → 설정(V123)·집계 표시. 신고가 목표가 규칙과 지침 문구 변경은 제외 |

---

## 1. 결과 요약

| 축 | 일치율 | 근거 |
|---|:-:|---|
| Structural | 98% | Design §11.1 파일이 모두 있다. `DeviceTable.tsx` 는 고쳤는데 목록에 없다(문서 누락) |
| Functional | 94% | D1~D11·J1~J9·A1~A4·U1~U3 이 구현·테스트됐다. 감점은 G-1·G-2·G-5 |
| Contract | 97% | 설정 필드, gate-stats 8개 필드, `gate.level_candidates`, 장치 종류가 백엔드·프론트 타입에서 일치한다. 감점은 G-7·G-8 |
| **Overall (정적)** | **95%** | Structural×0.2 + Functional×0.4 + Contract×0.4 |

런타임 검증(L1~L3)은 하지 않았다. 실행 중인 서버가 master 코드라 이 기능을 싣고 있지 않다.

실행한 검사:

| 검사 | 결과 |
|---|---|
| 백엔드 시장 분석 테스트 (application·domain·api·infrastructure) | 1,613건 통과 |
| 프론트 MarketAnalysisPage 테스트 | 148건 통과 |
| ruff · eslint | 통과 |
| tsc | 새 오류 없음 (`index.test.tsx` 131행 1건은 master 에도 있음) |
| 12월 12건 재계산 (구현 함수, 로컬 DB 읽기) | Design §1.3 표와 일치 |

---

## 2. 전략 정합성

- **WHY 해결 여부**: 서버가 250봉에서 후보를 계산해 기록한다. 12월 누락 12건 모두에서 후보가 나왔다.
- **실제 효과의 한계**: 채워도 진입까지 가는 건은 0건이다. 매수 판단이 가격을 못 정하면 skip 하므로 `DECISION_SKIP` 이 남는다. 이 기능의 효과는 보류 사유를 정확히 하는 데 있다. Design v0.2 §3.3 에 적혀 있다.
- **Design 결정 준수**: C안(서버 채움만, 판단 입력·지침 불변), 양쪽 3봉, 기본 shadow, 판단 값 덮어쓰지 않음 — 모두 지켰다. J9 테스트가 세 모드의 판단 입력이 같음을 확인한다.

---

## 3. Plan Success Criteria

| SC | 내용 | 상태 | 근거 |
|---|---|:-:|---|
| SC-1 | 목표가 누락 10건 모두 저항 후보 1개 이상 | ✅ | 구현 함수 재계산 10/10 (2026-12-23) |
| SC-2 | 손절가 누락 2건은 지지 후보가 나오거나 `NO_SUPPORT_BELOW` | ✅ | 2건 모두 지지 후보 (10,690 · 25,100) |
| SC-3 | off 에서 입력·판정이 변경 전과 같다 | ✅ | `test_lc_j1`, `test_lc_j9`, 기존 테스트 전체 통과 |
| SC-4 | shadow 에서 결정이 off 와 같고 기록만 추가 | ✅ | `test_lc_j2` (기록 위치는 Design 에서 `gate.level_candidates` 로 변경) |
| SC-5 | live 에서 채운 값에도 가격 검사 적용 | ✅ | `test_lc_j3` |
| SC-6 | 판단이 고른 값 유지 | ✅ | `test_lc_j5`, 도메인 D9 |
| SC-7 | 로컬 회차 1회로 shadow 기록 확인 | ✅ | 병합 뒤 회차 #1524, 판단 3건 모두 기록 |
| SC-8 | 설정 화면·카드 화면 확인 | ✅ | 병합 뒤 화면 확인 |

8/8 충족 (SC-7·SC-8 은 PR #294 병합 뒤 실측).

---

## 4. 차이 목록

| # | 심각도 | 확신도 | 내용 | 근거 | 권장 조치 |
|---|---|:-:|---|---|---|
| G-1 | Minor | 85% | 서버가 채운 뒤 `LEVELS_INVALID` 가 나면 `rr` 이 없다. 화면은 `rr` 이 없으면 "다른 쪽 가격이 없어 손익비를 계산하지 못함"이라고 적어 실제 사유(가격 위치 오류)를 가린다 | `idt_front/src/utils/marketAnalysis.ts` `fillSentence`, `account.py` `_level_reasons` | 사유가 있으면 사유 라벨을 먼저 보인다. 테스트 추가 |
| G-2 | Important | 70% | RISK 문장은 "shadow 로 기록하고 사후 추적으로 확인한 뒤 전환"이다. 사후 추적은 `ma_decision.target_price/stop_loss` 열만 읽는다. shadow 에서는 이 열이 비어 있어 "서버가 채웠을 목표가에 먼저 닿았는지"를 계산하지 못한다 | `outcome_repository.py`, Design §3.3 | 사후 추적이 `gate.level_candidates.fill` 을 읽게 하는 후속 작업을 잡거나, 전환 판단 근거를 `price_ok` 건수와 수익률로 문서에 고쳐 적는다 |
| G-3 | Minor | 60% | live 에서 한쪽만 채워지는 경우(예: 목표가는 채웠고 아래 지지가 없음), 판정은 `PRICE_LEVELS_MISSING` 으로 막히는데 채운 목표가가 판단 열에 저장되고 `applied=true` 다 | `judgement.py` `_gate_and_enter`, `level_candidates_check.py` | 양쪽이 다 갖춰질 때만 채운 값을 적용한다. 또는 지금 동작을 Design 에 명시한다 |
| G-4 | Minor | 40% | 고가·저가가 0 이하인 봉을 그대로 받는다. 0원이 지지 후보가 될 수 있다. 실제 응답에 0이 오는지는 확인하지 못했다 | `level_candidates_check.py` `level_bars_from_payload` | 0 이하인 행을 버리고 테스트 1건 추가 |
| G-5 | Minor | 90% | 화면 문구 3곳이 Design §5.1·§5.4 와 다르다 (적용 문장, 후보 없음 문장, 여러 줄 → 한 줄) | `utils/marketAnalysis.ts`, `types/marketAnalysis.ts` | Design 을 구현에 맞춘다 |
| G-6 | Minor | 95% | Design §5.3 은 DeviceTable 을 "라벨만 추가"라 했는데 실제로는 상세 표시 분기를 추가했다. §11.1 파일 목록에도 빠졌다 | `DeviceTable.tsx` | Design 수정 |
| G-7 | Minor | 80% | 잘못된 모드의 422 메시지가 Design 문장과 다르다. 라우터 `Literal` 검증이 먼저 걸린다 (다른 모드 설정과 같은 기존 방식) | `market_analysis_router.py` | Design 수정 |
| G-8 | Minor | 80% | Design §4.1 경로가 `/setting` 인데 실제는 `/settings` 다 | `test_market_analysis_api.py` | Design 수정 |
| G-9 | Minor | 90% | 테스트 공백: 열이 NULL 일 때 기본 shadow, `PipelineResult.level_bars` 싣기, 봉 5개 경계 | 테스트 파일 | 2~3건 추가 |

Critical 은 없다.

---

## 4.1 수정 결과 (Act-1, 2026-12-23)

사용자 결정: 작은 것만 지금 고치고, 사후 추적 연결(G-2)은 후속 작업으로 둔다.

| # | 처리 | 내용 |
|---|:-:|---|
| G-1 | 수정 | 손익비가 없을 때 사유가 있으면 사유 라벨을 보인다. 화면 테스트 2건 추가 |
| G-2 | 이월 | Design §3.3 에 범위를 적었다. live 전환 판단은 `price_ok` 건수와 보류 종목 사후 수익률로 한다. `fill` 을 사후 추적에 잇는 일은 후속 작업 |
| G-3 | 수정 | 채운 뒤에도 한쪽이 비면 적용하지 않는다 (`applied=false`, 판단 값 불변). 테스트 수정 |
| G-4 | 수정 | 고가·저가가 0 이하인 봉을 버린다. 테스트 보강 |
| G-5~G-8 | 문서 수정 | Design v0.3 — 화면 문구, DeviceTable 설명·파일 목록, 422 설명, `/settings` 경로 |
| G-9 | 수정 | 열이 비었을 때 기본 shadow, `PipelineResult.level_bars`, 봉 5개 경계·첫 봉 제외 테스트 추가 |

수정 뒤 검사: 백엔드 시장 분석 1,618건 통과, 프론트 MarketAnalysisPage 150건 통과, ruff·eslint 통과, tsc 새 오류 없음.

수정 뒤 일치율: Structural 100% · Functional 97% · Contract 100% → **Overall 98.8%** (G-2 이월분만 감점).

## 5. 직접 확인해 문제없던 것

- 고점·저점 판정 경계가 Design §3.2 문장과 맞다 (첫 봉·최근 3봉 제외, 앞은 같아도 됨, 뒤는 초과).
- shadow 에서 verdict·사유·저장 값이 바뀌지 않는다.
- live 에서 판단 기록·게이트·시장 브리프 재계산·포지션이 모두 채운 값을 쓴다. `gate.levels` 진단은 원래 값으로 남는다.
- 시세가 없으면 후보 기록을 남기지 않는다. 계산 예외는 경고 로그와 오류 기록만 남긴다.
- 일봉 변환은 미확정 봉을 빼고 날짜순으로 정렬한다.

## 6. 확인하지 못한 것

- 실제 KIS 일봉 응답에 0값 봉이 오는지 (G-4).
- `MA_GATE_STATS` 목 데이터에 `level_candidates` 기본값이 있는지 — 없어도 화면은 줄을 숨긴다.
- 런타임(L1~L3)·회차 실측·화면 확인.

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-12-23 | 정적 분석 95%, 차이 9건 (Important 1 · Minor 8) | 배상규 |
| 0.2 | 2026-12-23 | Act-1 — 8건 처리, G-2 이월, 98.8% | 배상규 |
