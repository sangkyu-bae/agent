// builder-doc-type-guard Design §8.3 F-2·F-3 — 위저드 문서 유형 카드 (MSW)
import { StrictMode, useState } from 'react';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterAll, afterEach, beforeAll, describe, expect, it, vi } from 'vitest';
import { http, HttpResponse } from 'msw';
import { server } from '@/__tests__/mocks/server';
import { createWrapper } from '@/__tests__/mocks/wrapper';
import { API_ENDPOINTS } from '@/constants/api';
import {
  OUTLINE_DEGRADED_MESSAGE,
  OUTLINE_LOADING_MESSAGE,
  GENERATOR_SKIPPED_NOTICE,
} from '@/types/documentGenerator';
import type {
  DocumentGeneratorDraft,
  OutlineDraftResponse,
} from '@/types/documentGenerator';
import GenerationTypeRequestCard from './GenerationTypeRequestCard';

beforeAll(() => server.listen());
afterEach(() => server.resetHandlers());
afterAll(() => server.close());

const OK: OutlineDraftResponse = {
  name: '투자 검토 보고서',
  description: '종목 검토',
  sections: [
    { title: '공시와 재무', guidance: '최근 공시 요약' },
    { title: '주가 흐름', guidance: '3개월 추이' },
    { title: '종합 의견', guidance: '' },
  ],
  output_format: 'docx',
  degraded: false,
};

const stubOutline = (body: OutlineDraftResponse | null, status = 200) => {
  const bodies: unknown[] = [];
  server.use(
    http.post(`*${API_ENDPOINTS.DOCUMENT_GENERATOR_OUTLINE_DRAFT}`, async ({ request }) => {
      bodies.push(await request.json());
      return body === null
        ? HttpResponse.json({ detail: 'boom' }, { status: 500 })
        : HttpResponse.json(body, { status });
    }),
  );
  return bodies;
};

/** 부모 상태를 흉내 내는 하네스 — 카드는 상태를 들지 않는다. */
const Harness = ({
  onConfirmed,
  locked = false,
  initialDraft = null,
  initialConfirmed = false,
}: {
  onConfirmed?: (d: DocumentGeneratorDraft | null, c: boolean) => void;
  locked?: boolean;
  initialDraft?: DocumentGeneratorDraft | null;
  initialConfirmed?: boolean;
}) => {
  const [draft, setDraft] = useState<DocumentGeneratorDraft | null>(initialDraft);
  const [confirmed, setConfirmed] = useState(initialConfirmed);
  return (
    <GenerationTypeRequestCard
      userRequest="종목 공시·재무·시세로 Word 보고서"
      purpose="투자 검토"
      agentName="투자 검토 보고서"
      draft={draft}
      confirmed={confirmed}
      locked={locked}
      onDraftChange={(d) => {
        setDraft(d);
        onConfirmed?.(d, confirmed);
      }}
      onConfirmedChange={(c) => {
        setConfirmed(c);
        onConfirmed?.(draft, c);
      }}
    />
  );
};

const renderCard = (props: Parameters<typeof Harness>[0] = {}) => {
  const Wrapper = createWrapper();
  return render(
    <Wrapper>
      <Harness {...props} />
    </Wrapper>,
  );
};

describe('GenerationTypeRequestCard', () => {
  it('서버 길이 제한(요청 1000·목적 300·이름 200)으로 잘라 보낸다 (Act-1 G-2)', async () => {
    const bodies = stubOutline(OK);
    const Wrapper = createWrapper();
    render(
      <Wrapper>
        <GenerationTypeRequestCard
          userRequest={'가'.repeat(1500)}
          purpose={'나'.repeat(400)}
          agentName={'다'.repeat(250)}
          draft={null}
          confirmed={false}
          onDraftChange={() => {}}
          onConfirmedChange={() => {}}
        />
      </Wrapper>,
    );
    await waitFor(() => expect(bodies).toHaveLength(1));
    const body = bodies[0] as { user_request: string; purpose: string; agent_name: string };
    expect(body.user_request).toHaveLength(1000);
    expect(body.purpose).toHaveLength(300);
    expect(body.agent_name).toHaveLength(200);
  });

  it('마운트 시 초안을 1회 요청해 섹션을 채운다', async () => {
    const bodies = stubOutline(OK);
    renderCard();
    expect(await screen.findByDisplayValue('공시와 재무')).toBeInTheDocument();
    expect(screen.getByDisplayValue('종합 의견')).toBeInTheDocument();
    expect(bodies).toEqual([
      {
        user_request: '종목 공시·재무·시세로 Word 보고서',
        purpose: '투자 검토',
        agent_name: '투자 검토 보고서',
      },
    ]);
  });

  it('StrictMode 이중 마운트에서도 응답을 반영하고 로딩이 끝난다 (화면 결함 회귀)', async () => {
    const bodies = stubOutline({ ...OK, sections: [], degraded: true });
    const Wrapper = createWrapper();
    render(
      <StrictMode>
        <Wrapper>
          <Harness />
        </Wrapper>
      </StrictMode>,
    );
    expect(await screen.findByText(OUTLINE_DEGRADED_MESSAGE)).toBeInTheDocument();
    expect(screen.queryByText(OUTLINE_LOADING_MESSAGE)).not.toBeInTheDocument();
    expect(bodies).toHaveLength(1);
  });

  it('[확정] 후 요약이 보이고 onConfirmedChange(true)', async () => {
    stubOutline(OK);
    const onConfirmed = vi.fn();
    renderCard({ onConfirmed });
    await screen.findByDisplayValue('공시와 재무');
    await userEvent.click(screen.getByRole('button', { name: '확정' }));
    expect(onConfirmed).toHaveBeenLastCalledWith(expect.anything(), true);
    expect(screen.getByText(/문서 유형 확정 · 섹션 3 · DOCX/)).toBeInTheDocument();
  });

  it('degraded 면 안내 + 빈 패널, [확정] 비활성', async () => {
    stubOutline({ ...OK, sections: [], degraded: true });
    renderCard();
    expect(await screen.findByText(OUTLINE_DEGRADED_MESSAGE)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: '확정' })).toBeDisabled();
  });

  it('서버 오류도 degraded 와 같은 안내', async () => {
    stubOutline(null);
    renderCard();
    expect(await screen.findByText(OUTLINE_DEGRADED_MESSAGE)).toBeInTheDocument();
  });

  it('[다시 만들기] 는 재호출한다', async () => {
    const bodies = stubOutline(OK);
    renderCard();
    await screen.findByDisplayValue('공시와 재무');
    await userEvent.click(screen.getByRole('button', { name: '다시 만들기' }));
    await waitFor(() => expect(bodies).toHaveLength(2));
  });

  it('잠긴 상태 + 미확정이면 건너뜀 안내만, 요청하지 않는다', async () => {
    const bodies = stubOutline(OK);
    renderCard({ locked: true });
    expect(screen.getByText(GENERATOR_SKIPPED_NOTICE)).toBeInTheDocument();
    expect(bodies).toHaveLength(0);
  });
});
