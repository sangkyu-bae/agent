import { memo, useMemo } from 'react';
import ReactMarkdown, { type Components } from 'react-markdown';
import remarkBreaks from 'remark-breaks';
import type { PluggableList } from 'unified';
import { FileText } from 'lucide-react';
import { documentExtractorService } from '@/services/documentExtractorService';
import { useExcelPreviewStore } from '@/store/excelPreviewStore';
import { useDocumentPreviewStore } from '@/store/documentPreviewStore';
import { FILE_PREVIEW_TRIGGER } from '@/types/filePreview';
import type { CitationRow } from '@/utils/citationView';
import { previewKindOf } from '@/utils/previewKind';
import { gfmPlugin } from '@/utils/markdownPlugins';
import { remarkCitationRefs } from '@/utils/remarkCitationRefs';
import AuthenticatedImage from './AuthenticatedImage';
import CitationRef from './CitationRef';

interface MarkdownRendererProps {
  content: string;
  /** answer-citation-verification — 검증된 인용 행. 있으면 본문 [n] 을 위첨자로 바꾼다 */
  citations?: CitationRow[];
}

// document-template-extractor GB3: 산출 파일 링크는 JWT가 필요해
// <a href> 직행 대신 인증 클라이언트로 blob 다운로드한다.
const DOC_EXTRACTOR_FILE_PREFIX = '/api/v1/document-extractor/files/';

const extractText = (children: unknown): string =>
  typeof children === 'string'
    ? children
    : Array.isArray(children)
      ? children.filter((c) => typeof c === 'string').join('')
      : '';

// Design Ref: ui-redesign-chat §5.4 — 어시스턴트 본문 톤(text-md leading-[1.7] text-fg)에 맞춘 요소 매핑. 로직 변경 없음.
const components: Components = {
  h1: ({ children }) => (
    <h1 className="mb-3 mt-5 text-xl font-bold text-fg first:mt-0">{children}</h1>
  ),
  h2: ({ children }) => (
    <h2 className="mb-2.5 mt-5 text-lg font-bold text-fg first:mt-0">{children}</h2>
  ),
  h3: ({ children }) => (
    <h3 className="mb-2 mt-4 text-md font-semibold text-fg first:mt-0">{children}</h3>
  ),
  h4: ({ children }) => (
    <h4 className="mb-2 mt-3 text-base font-semibold text-fg first:mt-0">{children}</h4>
  ),
  p: ({ children }) => <p className="mb-3 last:mb-0">{children}</p>,
  ul: ({ children }) => <ul className="mb-3 list-disc space-y-1 pl-5 last:mb-0">{children}</ul>,
  ol: ({ children }) => <ol className="mb-3 list-decimal space-y-1 pl-5 last:mb-0">{children}</ol>,
  li: ({ children }) => <li className="leading-[1.7]">{children}</li>,
  blockquote: ({ children }) => (
    <blockquote className="mb-3 border-l-4 border-brand-200 pl-4 text-fg-muted last:mb-0">
      {children}
    </blockquote>
  ),
  // 인라인 코드 스타일. 블록 코드는 pre 의 [&>code] reset 으로 무효화됨
  code: ({ children }) => (
    <code className="rounded-md bg-surface-sunken px-1.5 py-0.5 font-mono text-sm text-fg-secondary">
      {children}
    </code>
  ),
  pre: ({ children }) => (
    <pre className="mb-3 overflow-x-auto rounded-xl bg-fg p-4 font-mono text-sm leading-relaxed text-surface-sunken last:mb-0 [&>code]:bg-transparent [&>code]:p-0 [&>code]:text-inherit">
      {children}
    </pre>
  ),
  table: ({ children }) => (
    <div className="mb-3 overflow-x-auto last:mb-0">
      <table className="min-w-full border-collapse text-base">{children}</table>
    </div>
  ),
  thead: ({ children }) => <thead className="bg-surface-muted">{children}</thead>,
  th: ({ children }) => (
    <th className="border border-border px-3 py-2 text-left font-semibold text-fg">{children}</th>
  ),
  td: ({ children }) => <td className="border border-border px-3 py-2">{children}</td>,
  a: ({ href, children }) => {
    if (href?.startsWith(DOC_EXTRACTOR_FILE_PREFIX)) {
      const fileId = href.slice(DOC_EXTRACTOR_FILE_PREFIX.length);
      const filename = extractText(children);
      // excel-preview §5.3 / document-file-preview §2.1: 종류 판별은 링크 텍스트(=파일명) 확장자.
      // 모달 상태는 종류별 스토어가 소유 — 여기서는 open()만 호출 (memo 트리 밖).
      const kind = previewKindOf(filename);
      const openPreview = () => {
        if (kind === 'xlsx') {
          useExcelPreviewStore.getState().open({ fileId, filename });
        } else if (kind) {
          useDocumentPreviewStore.getState().open({ fileId, filename, kind });
        }
      };
      const download = () =>
        void documentExtractorService.downloadGeneratedFile(fileId, filename);
      // FR-09/FR-11: 'link' 모드면 링크 클릭=미리보기, 다운로드는 모달 안에서만
      const linkOpensPreview = kind !== null && FILE_PREVIEW_TRIGGER === 'link';
      return (
        <>
          <a
            href={href}
            onClick={(e) => {
              e.preventDefault();
              if (linkOpensPreview) {
                openPreview();
              } else {
                download();
              }
            }}
            className="inline-flex items-center gap-1 font-medium text-brand-600 underline underline-offset-2 hover:text-brand-700"
          >
            <FileText className="h-3.5 w-3.5 shrink-0" strokeWidth={1.75} aria-hidden="true" />
            {children}
          </a>
          {kind !== null && FILE_PREVIEW_TRIGGER === 'button' && (
            <button
              type="button"
              aria-label={`${filename} 미리보기`}
              onClick={openPreview}
              className="ml-1.5 inline-flex items-center rounded-md border border-brand-200 bg-brand-50 px-2 py-0.5 text-xs font-medium text-brand-700 transition-colors duration-150 hover:bg-brand-100"
            >
              미리보기
            </button>
          )}
        </>
      );
    }
    return (
      <a
        href={href}
        target="_blank"
        rel="noopener noreferrer"
        className="font-medium text-brand-600 underline underline-offset-2 hover:text-brand-700"
      >
        {children}
      </a>
    );
  },
  // image-generation-tool Design §5.3 / D-10: 산출 파일 경로 이미지는 JWT 가 필요해
  // 인증 fetch → object URL 로 위임한다. 외부 URL 은 기본 <img>.
  img: ({ src, alt }) => {
    if (typeof src === 'string' && src.startsWith(DOC_EXTRACTOR_FILE_PREFIX)) {
      const fileId = src.slice(DOC_EXTRACTOR_FILE_PREFIX.length);
      return <AuthenticatedImage fileId={fileId} alt={alt ?? 'image'} />;
    }
    return <img src={src} alt={alt ?? ''} loading="lazy" className="my-2 block max-w-full rounded-xl" />;
  },
  hr: () => <hr className="my-4 border-border" />,
  strong: ({ children }) => <strong className="font-semibold text-fg">{children}</strong>,
};

const BASE_PLUGINS: PluggableList = [gfmPlugin, remarkBreaks];

/**
 * answer-citation-verification §5.3 — 인용이 있는 메시지만 [n] 플러그인과 sup 매핑을 더한다.
 * 인용이 없으면 기존 플러그인·컴포넌트 그대로(FR-15).
 */
const citationRendering = (citations?: CitationRow[]) => {
  if (!citations || citations.length === 0) return { plugins: BASE_PLUGINS, mapping: components };
  const nos = citations.map((c) => c.no);
  const mapping: Components = {
    ...components,
    sup: (props) => {
      const no = Number((props as Record<string, unknown>)['data-citation']);
      if (!no) return <sup>{props.children}</sup>;
      return <CitationRef no={no} rows={citations} />;
    },
  };
  const plugins: PluggableList = [...BASE_PLUGINS, [remarkCitationRefs, { nos }]];
  return { plugins, mapping };
};

const MarkdownRenderer = ({ content, citations }: MarkdownRendererProps) => {
  const { plugins, mapping } = useMemo(() => citationRendering(citations), [citations]);
  return (
    <div className="min-w-0">
      <ReactMarkdown remarkPlugins={plugins} components={mapping}>
        {content}
      </ReactMarkdown>
    </div>
  );
};

/** 스트리밍 중 완료된 과거 메시지의 재파싱 차단 — content 동일 시 재렌더 생략 */
export default memo(MarkdownRenderer);
