// document-theme Design §5.4·§7: 테마 입력 검증(백엔드 ThemeSpecPolicy와 같은 범위)과 로고 읽기
import { THEME_COLOR_FIELDS, THEME_LIMITS } from '@/types/documentTheme';
import type { ThemeMarginSpec, ThemeSpec } from '@/types/documentTheme';

/** 키: 'name' | spec 필드 | 'margin_mm.top' 형식. 값: 사용자에게 보일 오류 문구. */
export type ThemeFormErrors = Record<string, string>;

const HEX_COLOR = /^#[0-9A-Fa-f]{6}$/;

const inRange = (value: number, [low, high]: readonly [number, number]) =>
  Number.isFinite(value) && value >= low && value <= high;

const rangeMessage = ([low, high]: readonly [number, number], unit: string) =>
  `${low}~${high}${unit} 사이로 입력하세요.`;

export const validateThemeForm = (
  name: string,
  description: string,
  spec: ThemeSpec,
): ThemeFormErrors => {
  const errors: ThemeFormErrors = {};
  if (!name.trim()) errors.name = '이름을 입력하세요.';
  else if (name.length > THEME_LIMITS.nameMax) {
    errors.name = `${THEME_LIMITS.nameMax}자 이내로 입력하세요.`;
  }
  if (description.length > THEME_LIMITS.descriptionMax) {
    errors.description = `${THEME_LIMITS.descriptionMax}자 이내로 입력하세요.`;
  }

  if (!inRange(spec.body_size_pt, THEME_LIMITS.bodySize)) {
    errors.body_size_pt = rangeMessage(THEME_LIMITS.bodySize, 'pt');
  }
  if (!inRange(spec.line_height, THEME_LIMITS.lineHeight)) {
    errors.line_height = rangeMessage(THEME_LIMITS.lineHeight, '');
  }
  (['h1', 'h2', 'h3'] as const).forEach((key) => {
    if (!inRange(spec[key].size_pt, THEME_LIMITS.headingSize)) {
      errors[key] = rangeMessage(THEME_LIMITS.headingSize, 'pt');
    }
  });
  (Object.keys(spec.margin_mm) as (keyof ThemeMarginSpec)[]).forEach((side) => {
    if (!inRange(spec.margin_mm[side], THEME_LIMITS.margin)) {
      errors[`margin_mm.${side}`] = rangeMessage(THEME_LIMITS.margin, 'mm');
    }
  });
  THEME_COLOR_FIELDS.forEach(({ key }) => {
    if (!HEX_COLOR.test(spec[key])) errors[key] = '#RRGGBB 형식으로 입력하세요.';
  });
  (['header_text', 'footer_text'] as const).forEach((key) => {
    if (spec[key].length > THEME_LIMITS.marginTextMax) {
      errors[key] = `${THEME_LIMITS.marginTextMax}자 이내로 입력하세요.`;
    }
  });
  return errors;
};

export const hasThemeErrors = (errors: ThemeFormErrors) => Object.keys(errors).length > 0;

const LOGO_TYPES = ['image/png', 'image/jpeg'];

/** 로고 파일 → data URL. 형식·크기는 백엔드도 다시 검사한다(매직 바이트 포함). */
export const readLogoFile = (file: File): Promise<string> => {
  if (!LOGO_TYPES.includes(file.type)) {
    return Promise.reject(new Error('로고는 PNG 또는 JPEG 파일만 올릴 수 있습니다.'));
  }
  if (file.size > THEME_LIMITS.logoMaxKb * 1024) {
    return Promise.reject(
      new Error(`로고 파일은 ${THEME_LIMITS.logoMaxKb}KB 이하만 올릴 수 있습니다.`),
    );
  }
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result));
    reader.onerror = () => reject(new Error('로고 파일을 읽지 못했습니다.'));
    reader.readAsDataURL(file);
  });
};
