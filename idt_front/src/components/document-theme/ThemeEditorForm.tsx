// document-theme Design §5.1·§5.4: 테마 편집 폼 (글꼴·색·용지·머리글/바닥글·로고)
import { useMemo, useState } from 'react';
import type { ChangeEvent, ReactNode } from 'react';
import Button from '@/components/ui/Button';
import Input from '@/components/ui/Input';
import {
  THEME_COLOR_FIELDS,
  THEME_FONT_OPTIONS,
  THEME_LIMITS,
  THEME_LOGO_POSITION_OPTIONS,
  THEME_ORIENTATION_OPTIONS,
  THEME_PAGE_SIZE_OPTIONS,
  THEME_VISIBILITY_OPTIONS,
  WORD_FONT_NOTICE,
} from '@/types/documentTheme';
import type {
  ThemeColorField,
  ThemeFormValues,
  ThemeHeadingSpec,
  ThemeMarginSpec,
  ThemeSpec,
  ThemeVisibility,
} from '@/types/documentTheme';
import type { DepartmentBrief } from '@/types/auth';
import { hasThemeErrors, readLogoFile, validateThemeForm } from '@/utils/documentTheme';

interface ThemeEditorFormProps {
  initial: ThemeFormValues;
  isNew: boolean;
  readOnly: boolean;
  canDelete: boolean;
  usageCount: number;
  departments: DepartmentBrief[];
  isSaving: boolean;
  isDeleting: boolean;
  isPreviewing: boolean;
  saveError: string | null;
  onSave: (values: ThemeFormValues, logoChanged: boolean) => void;
  onDelete: () => void;
  onPreview: (spec: ThemeSpec, logoDataUrl: string | null) => void;
}

const selectClass =
  'h-10 w-full rounded-md border border-border-strong bg-surface px-3 text-base text-fg ' +
  'outline-none transition-colors duration-150 focus:border-brand-400 ' +
  'disabled:cursor-not-allowed disabled:bg-surface-sunken disabled:opacity-60';

const MARGIN_LABELS: Record<keyof ThemeMarginSpec, string> = {
  top: '위 여백(mm)',
  bottom: '아래 여백(mm)',
  left: '왼쪽 여백(mm)',
  right: '오른쪽 여백(mm)',
};

const toNumber = (e: ChangeEvent<HTMLInputElement>) =>
  e.target.value === '' ? Number.NaN : Number(e.target.value);

const numberValue = (value: number) => (Number.isNaN(value) ? '' : value);

const FormSection = ({ title, children }: { title: string; children: ReactNode }) => (
  <fieldset className="space-y-3 rounded-xl border border-border p-4">
    <legend className="px-1 text-sm font-semibold text-fg-secondary">{title}</legend>
    {children}
  </fieldset>
);

interface SelectFieldProps {
  id: string;
  label: string;
  value: string;
  options: readonly { value: string; label: string }[];
  disabled: boolean;
  onChange: (value: string) => void;
}

const SelectField = ({ id, label, value, options, disabled, onChange }: SelectFieldProps) => (
  <div className="flex flex-col gap-1.5">
    <label htmlFor={id} className="text-sm font-medium text-fg-secondary">{label}</label>
    <select
      id={id}
      value={value}
      disabled={disabled}
      onChange={(e) => onChange(e.target.value)}
      className={selectClass}
    >
      {options.map((o) => (
        <option key={o.value} value={o.value}>{o.label}</option>
      ))}
    </select>
  </div>
);

const ThemeEditorForm = ({
  initial,
  isNew,
  readOnly,
  canDelete,
  usageCount,
  departments,
  isSaving,
  isDeleting,
  isPreviewing,
  saveError,
  onSave,
  onDelete,
  onPreview,
}: ThemeEditorFormProps) => {
  const [values, setValues] = useState<ThemeFormValues>(initial);
  const [logoChanged, setLogoChanged] = useState(false);
  const [logoError, setLogoError] = useState<string | null>(null);
  const [confirmingDelete, setConfirmingDelete] = useState(false);
  // 화면 확인: 새 폼을 열자마자 이름 오류가 보이지 않도록, 이름 칸을 건드린 뒤에만 표시
  const [nameTouched, setNameTouched] = useState(false);

  const errors = useMemo(
    () => validateThemeForm(values.name, values.description, values.spec),
    [values.name, values.description, values.spec],
  );
  // 미리보기는 테마 값(spec)만 쓴다 — 이름·설명 오류와 무관
  const specHasErrors = Object.keys(errors).some((k) => k !== 'name' && k !== 'description');
  const { spec } = values;

  const patch = (partial: Partial<ThemeFormValues>) => setValues((v) => ({ ...v, ...partial }));
  const patchSpec = (partial: Partial<ThemeSpec>) =>
    setValues((v) => ({ ...v, spec: { ...v.spec, ...partial } }));
  const patchHeading = (key: 'h1' | 'h2' | 'h3', partial: Partial<ThemeHeadingSpec>) =>
    patchSpec({ [key]: { ...spec[key], ...partial } });
  const patchMargin = (side: keyof ThemeMarginSpec, value: number) =>
    patchSpec({ margin_mm: { ...spec.margin_mm, [side]: value } });
  const patchColor = (key: ThemeColorField, value: string) => patchSpec({ [key]: value });

  const changeVisibility = (visibility: ThemeVisibility) => {
    const primary = departments.find((d) => d.is_primary) ?? departments[0];
    patch({
      visibility,
      departmentId:
        visibility === 'department' ? (values.departmentId ?? primary?.id ?? null) : values.departmentId,
    });
  };

  const handleLogo = async (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file) return;
    try {
      const dataUrl = await readLogoFile(file);
      setLogoError(null);
      setLogoChanged(true);
      patch({ logoDataUrl: dataUrl });
    } catch (err) {
      setLogoError((err as Error).message);
    }
  };

  const removeLogo = () => {
    setLogoChanged(true);
    patch({ logoDataUrl: null });
  };

  const departmentMissing = values.visibility === 'department' && !values.departmentId;
  const saveDisabled = readOnly || hasThemeErrors(errors) || departmentMissing || isSaving;

  return (
    <form
      className="space-y-4"
      onSubmit={(e) => {
        e.preventDefault();
        if (!saveDisabled) onSave(values, logoChanged);
      }}
    >
      <FormSection title="기본 정보">
        <Input
          label="이름"
          value={values.name}
          maxLength={THEME_LIMITS.nameMax}
          placeholder="예: 여신 보고서 기본"
          disabled={readOnly}
          error={nameTouched ? errors.name : undefined}
          onChange={(e) => {
            setNameTouched(true);
            patch({ name: e.target.value });
          }}
        />
        <Input
          label="설명"
          value={values.description}
          maxLength={THEME_LIMITS.descriptionMax}
          placeholder="어떤 문서에 쓰는 모양인지"
          disabled={readOnly}
          error={errors.description}
          onChange={(e) => patch({ description: e.target.value })}
        />
        <div className="grid gap-3 sm:grid-cols-2">
          <SelectField
            id="theme-visibility"
            label="공개 범위"
            value={values.visibility}
            options={THEME_VISIBILITY_OPTIONS}
            disabled={readOnly}
            onChange={(v) => changeVisibility(v as ThemeVisibility)}
          />
          {values.visibility === 'department' && (
            <SelectField
              id="theme-department"
              label="부서"
              value={values.departmentId ?? ''}
              options={departments.map((d) => ({ value: d.id, label: d.name }))}
              disabled={readOnly}
              onChange={(v) => patch({ departmentId: v || null })}
            />
          )}
        </div>
        {departmentMissing && (
          <p role="alert" className="text-xs text-danger">
            소속 부서가 없어 부서 공개를 쓸 수 없습니다.
          </p>
        )}
      </FormSection>

      <FormSection title="글꼴·글자 크기">
        <div className="grid gap-3 sm:grid-cols-3">
          <SelectField
            id="theme-font"
            label="글꼴"
            value={spec.font}
            options={THEME_FONT_OPTIONS}
            disabled={readOnly}
            onChange={(v) => patchSpec({ font: v as ThemeSpec['font'] })}
          />
          <Input
            label="본문 크기(pt)"
            type="number"
            step={0.5}
            value={numberValue(spec.body_size_pt)}
            disabled={readOnly}
            error={errors.body_size_pt}
            onChange={(e) => patchSpec({ body_size_pt: toNumber(e) })}
          />
          <Input
            label="줄 간격"
            type="number"
            step={0.1}
            value={numberValue(spec.line_height)}
            disabled={readOnly}
            error={errors.line_height}
            onChange={(e) => patchSpec({ line_height: toNumber(e) })}
          />
        </div>
        <div className="grid gap-3 sm:grid-cols-3">
          {(['h1', 'h2', 'h3'] as const).map((key, index) => (
            <div key={key} className="space-y-1.5">
              <Input
                label={`제목 ${index + 1} 크기(pt)`}
                type="number"
                value={numberValue(spec[key].size_pt)}
                disabled={readOnly}
                error={errors[key]}
                onChange={(e) => patchHeading(key, { size_pt: toNumber(e) })}
              />
              <label className="flex items-center gap-1.5 text-sm text-fg-secondary">
                <input
                  type="checkbox"
                  checked={spec[key].bold}
                  disabled={readOnly}
                  onChange={(e) => patchHeading(key, { bold: e.target.checked })}
                />
                {`제목 ${index + 1} 굵게`}
              </label>
            </div>
          ))}
        </div>
        <p className="text-xs text-fg-subtle">{WORD_FONT_NOTICE}</p>
      </FormSection>

      <FormSection title="색">
        <div className="grid gap-3 sm:grid-cols-2">
          {THEME_COLOR_FIELDS.map(({ key, label }) => (
            <div key={key} className="flex items-end gap-2">
              <input
                type="color"
                aria-label={`${label} 고르기`}
                value={/^#[0-9A-Fa-f]{6}$/.test(spec[key]) ? spec[key] : '#000000'}
                disabled={readOnly}
                onChange={(e) => patchColor(key, e.target.value.toUpperCase())}
                className="h-10 w-10 shrink-0 cursor-pointer rounded-md border border-border-strong bg-surface p-1 disabled:cursor-not-allowed"
              />
              <Input
                label={label}
                value={spec[key]}
                maxLength={7}
                disabled={readOnly}
                error={errors[key]}
                wrapperClassName="flex-1"
                onChange={(e) => patchColor(key, e.target.value)}
              />
            </div>
          ))}
        </div>
      </FormSection>

      <FormSection title="용지·여백">
        <div className="grid gap-3 sm:grid-cols-2">
          <SelectField
            id="theme-page-size"
            label="용지"
            value={spec.page_size}
            options={THEME_PAGE_SIZE_OPTIONS}
            disabled={readOnly}
            onChange={(v) => patchSpec({ page_size: v as ThemeSpec['page_size'] })}
          />
          <SelectField
            id="theme-orientation"
            label="방향"
            value={spec.orientation}
            options={THEME_ORIENTATION_OPTIONS}
            disabled={readOnly}
            onChange={(v) => patchSpec({ orientation: v as ThemeSpec['orientation'] })}
          />
        </div>
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          {(Object.keys(MARGIN_LABELS) as (keyof ThemeMarginSpec)[]).map((side) => (
            <Input
              key={side}
              label={MARGIN_LABELS[side]}
              type="number"
              value={numberValue(spec.margin_mm[side])}
              disabled={readOnly}
              error={errors[`margin_mm.${side}`]}
              onChange={(e) => patchMargin(side, toNumber(e))}
            />
          ))}
        </div>
      </FormSection>

      <FormSection title="머리글·바닥글">
        <Input
          label="머리글 문구"
          value={spec.header_text}
          maxLength={THEME_LIMITS.marginTextMax}
          placeholder="예: 대외비"
          disabled={readOnly}
          error={errors.header_text}
          onChange={(e) => patchSpec({ header_text: e.target.value })}
        />
        <div className="grid gap-3 sm:grid-cols-2">
          <div className="flex flex-col gap-1.5">
            <label htmlFor="theme-logo" className="text-sm font-medium text-fg-secondary">
              로고 파일
            </label>
            <input
              id="theme-logo"
              type="file"
              accept="image/png,image/jpeg"
              disabled={readOnly}
              onChange={handleLogo}
              className="text-sm text-fg-muted file:mr-3 file:rounded-md file:border-0 file:bg-surface-sunken file:px-3 file:py-1.5 file:text-sm file:text-fg"
            />
            <p className="text-xs text-fg-subtle">PNG·JPEG, {THEME_LIMITS.logoMaxKb}KB 이하</p>
            {logoError && <p role="alert" className="text-xs text-danger">{logoError}</p>}
          </div>
          <SelectField
            id="theme-logo-position"
            label="로고 위치"
            value={spec.logo_position}
            options={THEME_LOGO_POSITION_OPTIONS}
            disabled={readOnly}
            onChange={(v) => patchSpec({ logo_position: v as ThemeSpec['logo_position'] })}
          />
        </div>
        {values.logoDataUrl && (
          <div className="flex items-center gap-3">
            <img
              src={values.logoDataUrl}
              alt="현재 로고"
              className="h-10 max-w-40 rounded-md border border-border object-contain"
            />
            {!readOnly && (
              <Button type="button" variant="ghost" size="sm" onClick={removeLogo}>
                로고 삭제
              </Button>
            )}
          </div>
        )}
        <Input
          label="바닥글 문구"
          value={spec.footer_text}
          maxLength={THEME_LIMITS.marginTextMax}
          placeholder="예: 회사 이름"
          disabled={readOnly}
          error={errors.footer_text}
          onChange={(e) => patchSpec({ footer_text: e.target.value })}
        />
        <label className="flex items-center gap-1.5 text-sm text-fg-secondary">
          <input
            type="checkbox"
            checked={spec.page_number}
            disabled={readOnly}
            onChange={(e) => patchSpec({ page_number: e.target.checked })}
          />
          쪽 번호 표시
        </label>
      </FormSection>

      {saveError && (
        <p role="alert" className="rounded-md border border-danger-border bg-danger-bg px-3 py-2 text-sm text-danger">
          {saveError}
        </p>
      )}

      {confirmingDelete && (
        <div role="alertdialog" aria-label="테마 삭제 확인" className="space-y-2 rounded-xl border border-warning-border bg-warning-bg p-3 text-sm text-warning">
          <p>
            {usageCount > 0
              ? `이 테마를 쓰는 문서 유형 ${usageCount}개는 삭제 후 기본 모양으로 생성됩니다. 삭제할까요?`
              : '이 테마를 쓰는 문서 유형이 없습니다. 삭제할까요?'}
          </p>
          <div className="flex gap-2">
            <Button type="button" variant="danger" size="sm" isPending={isDeleting} onClick={onDelete}>
              삭제 확인
            </Button>
            <Button type="button" variant="ghost" size="sm" onClick={() => setConfirmingDelete(false)}>
              취소
            </Button>
          </div>
        </div>
      )}

      <div className="flex flex-wrap items-center justify-end gap-2">
        <Button
          type="button"
          variant="secondary"
          isPending={isPreviewing}
          pendingText="만드는 중…"
          disabled={specHasErrors}
          onClick={() => onPreview(values.spec, values.logoDataUrl)}
        >
          미리보기
        </Button>
        {!isNew && canDelete && !confirmingDelete && (
          <Button type="button" variant="danger" onClick={() => setConfirmingDelete(true)}>
            삭제
          </Button>
        )}
        {!readOnly && (
          <Button type="submit" variant="primary" isPending={isSaving} disabled={saveDisabled}>
            저장
          </Button>
        )}
      </div>
    </form>
  );
};

export default ThemeEditorForm;
