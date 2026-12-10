import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, it, expect, vi } from 'vitest';
import type { UseAgentRunStreamOptions } from '@/hooks/useAgentRunStream';
import { documentExtractorService } from '@/services/documentExtractorService';
import { useDocumentPreviewStore } from '@/store/documentPreviewStore';
import TestChatView from './TestChatView';

// Analysis G-3: 산출 파일 링크는 JWT 다운로드 서비스로 내려받는다.
vi.mock('@/services/documentExtractorService', () => ({
  documentExtractorService: { downloadGeneratedFile: vi.fn().mockResolvedValue(undefined) },
}));

// 미리보기 모달은 React Query 로 파일을 읽으므로 마운트 여부만 stub 으로 확인한다.
vi.mock('@/components/chat/DocumentPreviewModal', () => ({
  default: () => <div data-testid="document-preview-modal" />,
}));
vi.mock('@/components/chat/ExcelPreviewModal', () => ({
  default: () => <div data-testid="excel-preview-modal" />,
}));

// useAgentRunStream을 모킹하여 WS 없이 스트림 완료 상태를 구동한다.
// enabled + streamId가 있으면 즉시 완료(answer 확정) 상태를 반환한다.
// run-stream-subagent-noise F-1~4: 답변 본문·완료 여부를 테스트마다 바꾼다.
const mockStream = vi.hoisted(() => ({
  answer: '테스트 응답입니다',
  tokens: '테스트 ',
  done: true,
}));

vi.mock('@/hooks/useAgentRunStream', () => ({
  useAgentRunStream: (opts: UseAgentRunStreamOptions) => ({
    status: opts.enabled ? 'open' : 'idle',
    steps: [],
    tokens: opts.enabled ? mockStream.tokens : '',
    answer: opts.enabled && opts.streamId && mockStream.done ? mockStream.answer : null,
    charts: [],
    error: null,
    isDone: !!(opts.enabled && opts.streamId && mockStream.done),
    streamId: opts.streamId ?? '',
  }),
}));

describe('TestChatView', () => {
  beforeEach(() => {
    mockStream.answer = '테스트 응답입니다';
    mockStream.tokens = '테스트 ';
    mockStream.done = true;
  });

  it('생성 모드에서는 입력이 비활성이고 안내를 표시한다', () => {
    render(<TestChatView mode="create" agentId={null} agentName="새 에이전트" />);
    expect(screen.getByText('저장 후 테스트할 수 있습니다')).toBeInTheDocument();
    expect(screen.getByLabelText('테스트 입력')).toBeDisabled();
  });

  it('수정 모드에서 질의 전송 시 사용자 메시지와 스트림 응답을 렌더한다', async () => {
    render(<TestChatView mode="edit" agentId="agent-1" agentName="문서 분석가" />);

    const input = screen.getByLabelText('테스트 입력');
    expect(input).not.toBeDisabled();

    await userEvent.type(input, '안녕하세요{Enter}');

    // 사용자 메시지 + 스트림 완료 후 확정된 어시스턴트 응답
    expect(await screen.findByText('안녕하세요')).toBeInTheDocument();
    expect(await screen.findByText('테스트 응답입니다')).toBeInTheDocument();
  });

  it('"새 대화" 클릭 시 메시지를 초기화한다', async () => {
    render(<TestChatView mode="edit" agentId="agent-1" agentName="문서 분석가" />);

    await userEvent.type(screen.getByLabelText('테스트 입력'), '첫 질문{Enter}');
    expect(await screen.findByText('첫 질문')).toBeInTheDocument();

    await userEvent.click(screen.getByRole('button', { name: /새 대화/ }));
    expect(screen.queryByText('첫 질문')).toBeNull();
    expect(screen.getByText('에이전트와 대화를 시작하세요')).toBeInTheDocument();
  });

  describe('답변 마크다운 렌더 (run-stream-subagent-noise D-2)', () => {
    const send = async (text: string) => {
      render(<TestChatView mode="edit" agentId="agent-1" agentName="보고서" />);
      await userEvent.type(screen.getByLabelText('테스트 입력'), `${text}{Enter}`);
    };

    const FILE_URL = '/api/v1/document-extractor/files/abc123';

    it('F-1 완료 답변의 산출 파일 링크를 링크로 렌더하고 클릭 시 인증 다운로드한다', async () => {
      mockStream.answer = `보고서를 만들었습니다. [삼성전자.docx](${FILE_URL})`;
      await send('보고서');
      const link = await screen.findByRole('link', { name: '삼성전자.docx' });
      expect(link).toHaveAttribute('href', FILE_URL);
      expect(screen.queryByText(/\[삼성전자\.docx\]/)).toBeNull();

      await userEvent.click(link);
      expect(documentExtractorService.downloadGeneratedFile).toHaveBeenCalledWith(
        'abc123',
        '삼성전자.docx',
      );
    });

    it('F-6 미리보기 버튼이 테스트 탭에 마운트된 모달을 연다', async () => {
      useDocumentPreviewStore.getState().close();
      mockStream.answer = `[삼성전자.docx](${FILE_URL})`;
      await send('보고서');
      expect(screen.getByTestId('document-preview-modal')).toBeInTheDocument();
      expect(screen.getByTestId('excel-preview-modal')).toBeInTheDocument();

      await userEvent.click(await screen.findByRole('button', { name: '삼성전자.docx 미리보기' }));
      expect(useDocumentPreviewStore.getState().target).toMatchObject({
        fileId: 'abc123',
        kind: 'docx',
      });
    });

    it('F-2 완료 답변의 표를 표로 렌더한다', async () => {
      mockStream.answer = '| 항목 | 값 |\n|---|---|\n| 매출 | 100 |';
      await send('표');
      expect(await screen.findByRole('table')).toBeInTheDocument();
      expect(screen.getByRole('cell', { name: '100' })).toBeInTheDocument();
    });

    it('F-3 사용자 메시지는 마크다운으로 해석하지 않는다', async () => {
      await send('**굵게** 요청');
      expect(await screen.findByText('**굵게** 요청')).toBeInTheDocument();
    });

    it('F-4 스트리밍 중 토큰도 마크다운으로 렌더하고 커서를 보인다', async () => {
      mockStream.done = false;
      mockStream.tokens = '진행 중 **강조**';
      await send('진행');
      const strong = await screen.findByText('강조');
      expect(strong.tagName).toBe('STRONG');
      expect(screen.getByText('▍')).toBeInTheDocument();
    });
  });
});
