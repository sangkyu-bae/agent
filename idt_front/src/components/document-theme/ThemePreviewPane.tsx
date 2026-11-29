// document-theme Design §5.3: 견본 PDF 미리보기 (기존 PdfPreviewView 재사용)
import PdfPreviewView from '@/components/chat/PdfPreviewView';

interface ThemePreviewPaneProps {
  blob: Blob | null;
  isPending: boolean;
  errorMessage: string | null;
}

const PREVIEW_FILENAME = 'theme-preview.pdf';

const ThemePreviewPane = ({ blob, isPending, errorMessage }: ThemePreviewPaneProps) => {
  if (isPending) {
    return (
      <p role="status" className="rounded-xl border border-border bg-surface-muted px-4 py-6 text-center text-sm text-fg-muted">
        견본 PDF를 만드는 중입니다…
      </p>
    );
  }
  if (errorMessage) {
    return (
      <p role="alert" className="rounded-xl border border-danger-border bg-danger-bg px-4 py-3 text-sm text-danger">
        미리보기를 만들지 못했습니다: {errorMessage}
      </p>
    );
  }
  if (!blob) {
    return (
      <p className="rounded-xl border border-dashed border-border px-4 py-6 text-center text-sm text-fg-subtle">
        미리보기를 누르면 지금 입력한 값으로 견본 문서를 PDF로 보여 줍니다.
      </p>
    );
  }
  return <PdfPreviewView blob={blob} filename={PREVIEW_FILENAME} />;
};

export default ThemePreviewPane;
