// excel-multi-source-join Design §5.3 — 엑셀 첨부 사전 검증 (순수 함수)
import { describe, expect, it } from 'vitest';
import {
  ATTACHMENT_ERROR_MESSAGES,
  EXCEL_ATTACHMENT_LIMITS,
  EXCEL_REJECT_REASON,
} from '@/types/agentAttachment';
import { excelRejectReasonMessage, validateExcelFiles } from './excelAttachmentValidators';

const file = (name: string, bytes = 10) =>
  new File([new Uint8Array(bytes)], name, { type: '' });

describe('validateExcelFiles', () => {
  it('형식이 맞고 상한 안이면 모두 수락한다', () => {
    const files = [file('a.xlsx'), file('b.xls')];
    const { accepted, rejected } = validateExcelFiles(files, 0);
    expect(accepted).toEqual(files);
    expect(rejected).toEqual([]);
  });

  it('이미 3개가 있으면 앞에서부터 2개만 수락하고 나머지는 too_many', () => {
    const files = [file('a.xlsx'), file('b.xlsx'), file('c.xlsx')];
    const { accepted, rejected } = validateExcelFiles(files, 3);
    expect(accepted.map((f) => f.name)).toEqual(['a.xlsx', 'b.xlsx']);
    expect(rejected).toEqual([{ file: files[2], reason: EXCEL_REJECT_REASON.TOO_MANY }]);
  });

  it('엑셀이 아니면 unsupported_type, 크기 초과면 too_large — 개수에 넣지 않는다', () => {
    const big = file('big.xlsx', EXCEL_ATTACHMENT_LIMITS.maxBytes + 1);
    const csv = file('a.csv');
    const ok = file('ok.xlsx');
    const { accepted, rejected } = validateExcelFiles([csv, big, ok], 4);
    expect(accepted).toEqual([ok]);
    expect(rejected).toEqual([
      { file: csv, reason: EXCEL_REJECT_REASON.UNSUPPORTED_TYPE },
      { file: big, reason: EXCEL_REJECT_REASON.TOO_LARGE },
    ]);
  });
});

describe('excelRejectReasonMessage', () => {
  it('사유별 안내 문구', () => {
    expect(excelRejectReasonMessage(EXCEL_REJECT_REASON.TOO_MANY)).toBe(
      '엑셀은 최대 5개까지 첨부할 수 있습니다.',
    );
    expect(excelRejectReasonMessage(EXCEL_REJECT_REASON.TOO_LARGE)).toBe(
      '엑셀은 파일당 10MB 이하여야 합니다.',
    );
    expect(excelRejectReasonMessage(EXCEL_REJECT_REASON.UNSUPPORTED_TYPE)).toBe(
      '엑셀은 .xlsx, .xls 형식만 첨부할 수 있습니다.',
    );
  });
});

describe('ATTACHMENT_LIMIT_EXCEEDED 문구', () => {
  it('이미지·엑셀 공용 문구다 (서버가 같은 코드를 쓴다)', () => {
    expect(ATTACHMENT_ERROR_MESSAGES.ATTACHMENT_LIMIT_EXCEEDED).toBe(
      '첨부 개수 상한을 넘었습니다. 엑셀은 최대 5개, 이미지는 최대 5장입니다.',
    );
  });
});
