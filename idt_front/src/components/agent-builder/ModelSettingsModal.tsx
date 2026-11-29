import { useEffect, useState } from 'react';
import type { LlmModel } from '@/types/llmModel';
import type { ModelSettingsValue } from '@/types/agentBuilder';
import Dropdown from '@/components/common/Dropdown';
import Modal from '@/components/common/Modal';
import { REASONING_EFFORT_LABEL, type ReasoningEffort } from '@/types/reasoningEffort';
import { keepIfSupported, supportedEffortsOf } from '@/utils/reasoningEffort';

/** 추론 강도 '모델 기본값'(null) 을 Dropdown 문자열 값으로 표현 */
const EFFORT_DEFAULT = 'default';

interface ModelSettingsModalProps {
  isOpen: boolean;
  models?: LlmModel[];
  current: ModelSettingsValue;
  isLoading?: boolean;
  isError?: boolean;
  onRetry?: () => void;
  onApply: (value: ModelSettingsValue) => void;
  onClose: () => void;
}

/**
 * 모델 설정 팝업 (chat_model.png).
 * - 모델 선택 + 온도(temperature)만 form에 적용.
 * - 최대 토큰 / Top P / Top K 는 UI 표시 전용(비활성·미저장) — Design §5.3.
 */
const ModelSettingsModal = ({
  isOpen,
  models,
  current,
  isLoading = false,
  isError = false,
  onRetry,
  onApply,
  onClose,
}: ModelSettingsModalProps) => {
  const [model, setModel] = useState(current.model);
  const [temperature, setTemperature] = useState(current.temperature);
  const [reasoningEffort, setReasoningEffort] = useState(current.reasoningEffort ?? null);

  // 열릴 때마다 현재 form 값으로 로컬 상태 초기화.
  useEffect(() => {
    if (isOpen) {
      setModel(current.model);
      setTemperature(current.temperature);
      setReasoningEffort(current.reasoningEffort ?? null);
    }
  }, [isOpen, current.model, current.temperature, current.reasoningEffort]);

  if (!isOpen) return null;

  const hasActiveKey = (models ?? []).some((m) => m.is_active);
  const findModel = (name: string) => (models ?? []).find((m) => m.model_name === name);
  const effortsOf = (name: string) => supportedEffortsOf(findModel(name));
  // Design Ref: agent-reasoning-effort §5.1 — 지원 단계가 없으면 행 자체를 숨긴다
  const supportedEfforts = effortsOf(model);

  // 모델을 바꿔 현재 값이 새 모델에서 무효가 되면 '모델 기본값'으로 되돌린다
  const handleModelChange = (name: string) => {
    setModel(name);
    setReasoningEffort((prev) => keepIfSupported(prev, effortsOf(name)));
  };

  const handleSave = () => {
    // Act-1 M-2: 목록을 못 읽었거나(로딩·오류) 현재 모델이 목록에 없으면 판단할 근거가
    // 없으므로 저장값을 그대로 둔다 — 빈 목록으로 판정해 조용히 지우지 않는다.
    const effort = findModel(model)
      ? keepIfSupported(reasoningEffort, supportedEfforts)
      : reasoningEffort;
    onApply({ model, temperature, reasoningEffort: effort });
    onClose();
  };

  return (
    <Modal
      title="모델 설정"
      size="md"
      onClose={onClose}
      footer={
        <>
          <button
            type="button"
            onClick={onClose}
            className="rounded-xl border border-zinc-200 bg-zinc-50 px-4 py-2.5 text-[13.5px] font-medium text-zinc-600 transition-all hover:border-zinc-300 hover:bg-zinc-100"
          >
            취소
          </button>
          <button
            type="button"
            onClick={handleSave}
            className="rounded-xl bg-zinc-900 px-5 py-2.5 text-[13.5px] font-medium text-white transition-all hover:bg-zinc-800 active:scale-95"
          >
            저장
          </button>
        </>
      }
    >
      <>
        {/* 모델 선택 */}
        <div className="mt-1">
          <label className="mb-1.5 block text-[13px] font-semibold text-zinc-700">모델 선택</label>
          {isLoading ? (
            <div className="h-[44px] animate-pulse rounded-xl border border-zinc-200 bg-zinc-100" />
          ) : isError ? (
            <div className="flex flex-col items-center gap-2 rounded-xl border border-zinc-200 bg-zinc-50 py-5">
              <p className="text-[13px] text-zinc-500">모델 목록을 불러올 수 없습니다</p>
              {onRetry && (
                <button
                  type="button"
                  onClick={onRetry}
                  className="rounded-lg bg-violet-600 px-3.5 py-1.5 text-[12px] font-medium text-white transition-all hover:bg-violet-700 active:scale-95"
                >
                  다시 시도
                </button>
              )}
            </div>
          ) : (
            <>
              <Dropdown
                variant="model"
                ariaLabel="모델"
                value={model}
                onChange={handleModelChange}
                placeholder="모델 선택"
                options={(models ?? []).map((m) => ({
                  value: m.model_name,
                  label: `${m.provider}:${m.display_name}`,
                  badge: m.is_active ? undefined : 'API 키 미등록',
                }))}
              />
              {!hasActiveKey && (
                <p className="mt-2 text-[12px] leading-relaxed text-amber-600">
                  모든 모델에 필요한 API 키가 등록되지 않았습니다. 설정 &gt; Secrets에서 키를 등록하세요.
                </p>
              )}
            </>
          )}
        </div>

        <hr className="my-5 border-zinc-100" />

        {/* 파라미터 */}
        <p className="mb-3 text-[12.5px] font-semibold text-zinc-500">파라미터</p>

        {/* 추론 강도 — 지원 모델만 (agent-reasoning-effort §5.1) */}
        {supportedEfforts.length > 0 && (
          <div className="mb-4">
            <label className="mb-1.5 block text-[13px] font-semibold text-zinc-700">추론 강도</label>
            <Dropdown
              ariaLabel="추론 강도"
              value={reasoningEffort ?? EFFORT_DEFAULT}
              onChange={(v) =>
                setReasoningEffort(v === EFFORT_DEFAULT ? null : (v as ReasoningEffort))
              }
              options={[
                { value: EFFORT_DEFAULT, label: '모델 기본값' },
                ...supportedEfforts.map((e) => ({ value: e, label: REASONING_EFFORT_LABEL[e] })),
              ]}
            />
            <p className="mt-1.5 text-[11.5px] text-zinc-400">
              높을수록 답이 깊어지고 비용·시간이 늘어납니다
            </p>
          </div>
        )}

        {/* 온도 (활성) */}
        <div className="mb-4">
          <div className="mb-1.5 flex items-center justify-between">
            <label className="text-[13px] font-semibold text-zinc-700">온도</label>
            <span className="rounded-lg bg-zinc-100 px-2.5 py-1 text-[12.5px] font-semibold tabular-nums text-zinc-700">
              {temperature.toFixed(1)}
            </span>
          </div>
          <input
            type="range"
            min="0"
            max="1"
            step="0.1"
            value={temperature}
            onChange={(e) => setTemperature(parseFloat(e.target.value))}
            aria-label="온도"
            className="h-2 w-full cursor-pointer appearance-none rounded-full bg-zinc-200 accent-violet-600"
          />
        </div>

        {/* 비활성 파라미터 (UI만, 미저장) */}
        {(['최대 토큰', 'Top P', 'Top K'] as const).map((label) => (
          <div className="mb-3" key={label}>
            <label className="mb-1 block text-[13px] font-semibold text-zinc-400">{label}</label>
            <input
              type="text"
              disabled
              placeholder="(선택)"
              title="준비중 — 현재 적용되지 않습니다"
              className="w-full cursor-not-allowed rounded-xl border border-zinc-200 bg-zinc-50 px-3.5 py-2.5 text-[13.5px] text-zinc-400"
            />
          </div>
        ))}

        <div className="mt-2">
          <button
            type="button"
            disabled
            title="준비중"
            className="cursor-not-allowed text-[12.5px] font-medium text-violet-300"
          >
            ↗ 모델 관리
          </button>
          <p className="mt-1 text-[11.5px] text-zinc-400">
            모델 설정 페이지에서 모델 정의를 추가하거나 편집하세요
          </p>
        </div>
      </>
    </Modal>
  );
};

export default ModelSettingsModal;
