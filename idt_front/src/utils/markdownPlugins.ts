import remarkGfm from 'remark-gfm';
import type { Pluggable } from 'unified';

/**
 * GFM(표·체크박스·취소선) 플러그인 — 물결표 한 개 취소선은 끈다.
 *
 * remark-gfm 기본값은 `~글~` 도 취소선으로 바꾼다. 한국어 답변은 범위를 물결표로 써서
 * '1~2월 … 3~6월' 이 '12월 … 36월' 로 읽혔다. `~~글~~` 은 그대로 취소선이다.
 */
export const gfmPlugin: Pluggable = [remarkGfm, { singleTilde: false }];
