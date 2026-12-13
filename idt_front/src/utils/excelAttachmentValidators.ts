// excel-multi-source-join Design §5.3 — 엑셀 첨부 사전 검증 (순수 함수, 서버 검증과 별개의 UX 가드)
import {
  EXCEL_ATTACHMENT_LIMITS,
  EXCEL_REJECT_REASON,
  type ExcelRejectReason,
} from '@/types/agentAttachment';
import { isExcelFile } from './imageAttachmentValidators';

export interface ExcelValidationResult {
  accepted: File[];
  rejected: Array<{ file: File; reason: ExcelRejectReason }>;
}

/**
 * 형식 → 크기 → 개수 순으로 검사한다. 개수는 현재 첨부된 엑셀 수와 합산하며
 * 앞에서부터 상한까지만 수락한다 (이미지 검증기와 같은 규칙).
 */
export const validateExcelFiles = (
  files: File[],
  currentExcelCount: number,
): ExcelValidationResult => {
  const accepted: File[] = [];
  const rejected: ExcelValidationResult['rejected'] = [];
  let count = currentExcelCount;
  for (const file of files) {
    if (!isExcelFile(file)) {
      rejected.push({ file, reason: EXCEL_REJECT_REASON.UNSUPPORTED_TYPE });
      continue;
    }
    if (file.size > EXCEL_ATTACHMENT_LIMITS.maxBytes) {
      rejected.push({ file, reason: EXCEL_REJECT_REASON.TOO_LARGE });
      continue;
    }
    if (count >= EXCEL_ATTACHMENT_LIMITS.maxCount) {
      rejected.push({ file, reason: EXCEL_REJECT_REASON.TOO_MANY });
      continue;
    }
    accepted.push(file);
    count += 1;
  }
  return { accepted, rejected };
};

export const excelRejectReasonMessage = (reason: ExcelRejectReason): string => {
  switch (reason) {
    case EXCEL_REJECT_REASON.UNSUPPORTED_TYPE:
      return `엑셀은 ${EXCEL_ATTACHMENT_LIMITS.extensions.join(', ')} 형식만 첨부할 수 있습니다.`;
    case EXCEL_REJECT_REASON.TOO_LARGE:
      return '엑셀은 파일당 10MB 이하여야 합니다.';
    case EXCEL_REJECT_REASON.TOO_MANY:
      return `엑셀은 최대 ${EXCEL_ATTACHMENT_LIMITS.maxCount}개까지 첨부할 수 있습니다.`;
    default:
      return '첨부할 수 없는 파일입니다.';
  }
};
