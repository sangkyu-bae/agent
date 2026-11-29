import { describe, expect, it } from 'vitest';
import { DEFAULT_THEME_SPEC } from '@/types/documentTheme';
import type { ThemeSpec } from '@/types/documentTheme';
import {
  hasThemeErrors,
  readLogoFile,
  validateThemeForm,
} from './documentTheme';

const spec = (patch: Partial<ThemeSpec> = {}): ThemeSpec => ({ ...DEFAULT_THEME_SPEC, ...patch });

describe('validateThemeForm', () => {
  it('기본값은 오류가 없다', () => {
    const errors = validateThemeForm('여신 보고서', '', spec());
    expect(hasThemeErrors(errors)).toBe(false);
  });

  it('이름이 비면 오류', () => {
    expect(validateThemeForm('  ', '', spec()).name).toBeTruthy();
  });

  it('범위 밖 숫자는 항목별 오류', () => {
    const errors = validateThemeForm('x', '', spec({
      body_size_pt: 15,
      line_height: 0.5,
      h1: { size_pt: 40, bold: true },
      margin_mm: { top: 60, bottom: 25, left: 20, right: 20 },
    }));
    expect(errors.body_size_pt).toContain('8');
    expect(errors.line_height).toBeTruthy();
    expect(errors.h1).toBeTruthy();
    expect(errors['margin_mm.top']).toBeTruthy();
    expect(errors['margin_mm.left']).toBeUndefined();
  });

  it('숫자가 아니면(NaN) 오류', () => {
    expect(validateThemeForm('x', '', spec({ body_size_pt: Number.NaN })).body_size_pt).toBeTruthy();
  });

  it('색은 #RRGGBB만 허용', () => {
    const errors = validateThemeForm('x', '', spec({ color_accent: 'red', table_header_bg: '#12345' }));
    expect(errors.color_accent).toBeTruthy();
    expect(errors.table_header_bg).toBeTruthy();
    expect(errors.color_heading).toBeUndefined();
  });

  it('머리글·바닥글 60자 초과는 오류', () => {
    const errors = validateThemeForm('x', '', spec({ header_text: '가'.repeat(61) }));
    expect(errors.header_text).toBeTruthy();
  });
});

const fileOf = (bytes: number[], type: string, size?: number) => {
  const data = new Uint8Array(size ?? bytes.length);
  data.set(bytes);
  return new File([data], 'logo', { type });
};

describe('readLogoFile', () => {
  it('PNG를 data URL로 읽는다', async () => {
    const url = await readLogoFile(fileOf([0x89, 0x50, 0x4e, 0x47], 'image/png'));
    expect(url.startsWith('data:image/png;base64,')).toBe(true);
  });

  it('PNG/JPEG가 아니면 거부', async () => {
    await expect(readLogoFile(fileOf([0x47, 0x49, 0x46], 'image/gif'))).rejects.toThrow('PNG');
  });

  it('200KB 초과는 거부', async () => {
    await expect(
      readLogoFile(fileOf([0x89], 'image/png', 201 * 1024)),
    ).rejects.toThrow('200KB');
  });
});
