// 판단 근거 상세 — 매수 판단의 재무 확인 F1~F4 · 서버 재검증 수치 · 항목별 rationale.
// 상세 근거는 rationale 밖의 구조화 칸(gate)에 있어 화면에 안 보였다. 관심종목·리포트 판단이 같이 쓴다.
import Badge from '@/components/ui/Badge';
import {
  FUNDAMENTAL_CHECK_LABELS,
  FUNDAMENTAL_RESULT_LABELS,
  type MarketDecision,
} from '@/types/marketAnalysis';
import {
  decisionChecks,
  decisionF2Note,
  decisionF13Note,
  decisionCorrelationNote,
  decisionDistributionNote,
  decisionExtraConfirmationNote,
  decisionFundamentalGateNote,
  decisionHighPositionNote,
  decisionJournalRecallNote,
  decisionLevelCandidatesNotes,
  decisionReentryNote,
  decisionMacroNote,
  decisionServerFacts,
  hasDecisionEvidence,
} from '@/utils/marketAnalysis';

interface DecisionEvidenceProps {
  decision: Pick<MarketDecision, 'id' | 'rationale' | 'gate'>;
  /** 리포트 판단 카드는 rationale 을 이미 보여 주므로 끈다 */
  showRationale?: boolean;
}

const RESULT_TONE: Record<string, 'success' | 'danger'> = { pass: 'success', fail: 'danger' };

const DecisionEvidence = ({ decision, showRationale = true }: DecisionEvidenceProps) => {
  if (!hasDecisionEvidence(decision, showRationale)) return null;
  const checks = decisionChecks(decision.gate);
  const facts = decisionServerFacts(decision.gate);
  const macro = decisionMacroNote(decision.gate);
  const f2 = decisionF2Note(decision.gate);
  const f13 = decisionF13Note(decision.gate);
  const reentry = decisionReentryNote(decision.gate);
  const fundamentalGate = decisionFundamentalGateNote(decision.gate);
  const recall = decisionJournalRecallNote(decision.gate);
  const correlation = decisionCorrelationNote(decision.gate);
  const distribution = decisionDistributionNote(decision.gate);
  const extraConfirmation = decisionExtraConfirmationNote(decision.gate);
  const highPosition = decisionHighPositionNote(decision.gate);
  const levelCandidates = decisionLevelCandidatesNotes(decision.gate);
  return (
    <div data-testid={`decision-evidence-${decision.id}`} className="mt-2 space-y-2 text-sm">
      {showRationale && decision.rationale?.trim() && (
        <p className="whitespace-pre-wrap text-fg-secondary">{decision.rationale}</p>
      )}
      {checks.length > 0 && (
        <div>
          <p className="text-xs font-medium text-fg-subtle">재무 확인</p>
          <ul className="mt-1 space-y-1">
            {checks.map(([key, c]) => (
              <li key={key} className="flex flex-wrap items-baseline gap-2">
                <span className="font-medium text-fg">
                  {`${key} ${FUNDAMENTAL_CHECK_LABELS[key] ?? ''}`.trim()}
                </span>
                <Badge tone={RESULT_TONE[c.result] ?? 'neutral'}>
                  {FUNDAMENTAL_RESULT_LABELS[c.result] ?? c.result}
                </Badge>
                {c.note && <span className="text-fg-muted">{c.note}</span>}
              </li>
            ))}
          </ul>
        </div>
      )}
      {facts.length > 0 && <p className="text-xs text-fg-muted">{facts.join(' · ')}</p>}
      {macro && <p className="text-xs text-fg-muted">{macro}</p>}
      {/* ma-industry-f2 §5 — 재무 건전성 서버 판정 */}
      {f2 && <p className="text-xs text-fg-muted">{f2}</p>}
      {/* ma-server-f1-f3 §5 — F1·F3 서버 판정 */}
      {f13 && <p className="text-xs text-fg-muted">{f13}</p>}
      {/* ma-reentry-guard §5 — 손실 청산 후 재진입 냉각 */}
      {reentry && <p className="text-xs text-fg-muted">{reentry}</p>}
      {/* ma-fundamental-gate §5 — 약세장 재무 미달 게이트 */}
      {fundamentalGate && <p className="text-xs text-fg-muted">{fundamentalGate}</p>}
      {/* ma-journal-recall §5 — 비슷한 과거 거래 */}
      {recall && <p className="text-xs text-fg-muted">{recall}</p>}
      {/* ma-correlation-guard §5 — 보유 종목 가격 동반 등락 */}
      {correlation && <p className="text-xs text-fg-muted">{correlation}</p>}
      {/* ma-distribution-days §5 — 시장 분산일 */}
      {distribution && <p className="text-xs text-fg-muted">{distribution}</p>}
      {/* ma-extra-confirmation §5 — 약세 체제 추가 확인 */}
      {extraConfirmation && <p className="text-xs text-fg-muted">{extraConfirmation}</p>}
      {/* ma-high-position §5.4 — 고점 대비 위치 */}
      {highPosition && <p className="text-xs text-fg-muted">{highPosition}</p>}
      {/* ma-missing-price-levels §5.4 — 서버 가격 후보 */}
      {levelCandidates.map((line) => (
        <p key={line} className="text-xs text-fg-muted">
          {line}
        </p>
      ))}
    </div>
  );
};

export default DecisionEvidence;
