// kb-scope-publish-sync §5 — 409 구조화 detail 을 화면용 타입으로 꺼낸다.
import { ApiError } from '@/services/api/ApiError';
import {
  KB_SCOPE_NARROWING_BLOCKED_CODE,
  KB_SCOPE_TOO_NARROW_CODE,
  type KbScopeNarrowingBlockedDetail,
  type KbScopeTooNarrowDetail,
} from '@/types/knowledgeBase';

const detailWithCode = (err: unknown, code: string): unknown =>
  err instanceof ApiError && err.code === code ? err.detail : null;

/** 에이전트 공개가 KB 범위로 막혔으면 detail, 아니면 null */
export const kbScopeTooNarrow = (err: unknown): KbScopeTooNarrowDetail | null =>
  (detailWithCode(err, KB_SCOPE_TOO_NARROW_CODE) as KbScopeTooNarrowDetail | null) ?? null;

/** KB 범위 좁히기가 막혔으면 detail, 아니면 null */
export const kbScopeNarrowingBlocked = (err: unknown): KbScopeNarrowingBlockedDetail | null =>
  (detailWithCode(err, KB_SCOPE_NARROWING_BLOCKED_CODE) as KbScopeNarrowingBlockedDetail | null) ??
  null;
