import type { CatalogTool } from '@/types/toolCatalog';
import type { LlmModel } from '@/types/llmModel';
import type { RagToolConfig } from '@/types/ragToolConfig';
import type { AgentBuilderFormData, RightTabId } from '@/types/agentBuilder';
import type { ComposeAgentDraftResponse } from '@/types/agentComposer';
import type { StagedSchedule } from '@/types/agentSchedule';
import type { ToolAccessInfo } from '@/types/toolAccess';
import StudioHeader from './StudioHeader';
import LeftConfigPanel from './LeftConfigPanel';
import AgentTestPanel from './AgentTestPanel';

interface StudioLayoutProps {
  mode: 'create' | 'edit';
  agentId: string | null;
  form: AgentBuilderFormData;
  onChange: (form: AgentBuilderFormData) => void;
  onToolToggle: (toolId: string) => void;
  onSkillToggle: (skillId: string) => void;
  onRagConfigChange: (config: RagToolConfig) => void;
  /** approval-gate-run-termination §5.1: 승인 필요 도구의 본문 인자 입력 */
  onDraftArgKeyChange?: (toolId: string, value: string) => void;
  /** builtin-tools D8: 빌트인 수동 해제/복원 (create 모드 전용) */
  onBuiltinToggle: (toolId: string) => void;
  /** builtin-middleware D10: 미들웨어 토글 (create=opt-out, edit=전체 교체) */
  onMiddlewareToggle: (middlewareType: string) => void;
  onStagedScheduleAdd: (item: StagedSchedule) => void;
  onStagedScheduleRemove: (localId: string) => void;
  /** agent-settings-tab D6: 설정 탭 반복 한도 확정값 반영 */
  onMaxIterationsChange: (value: number) => void;
  /** agent-token-limit D12 */
  onTokenLimitChange: (value: number) => void;
  /** agent-opener §5.1: 오프너 탭 staged 목록 반영 */
  onOpenersChange: (next: string[]) => void;
  onApplyDraft: (draft: ComposeAgentDraftResponse) => void;
  onSave: () => void;
  onCancel: () => void;
  isSaving: boolean;
  /** agent-instruction-required: 지침 미입력 시 인라인 에러 메시지 */
  systemPromptError?: string | null;
  catalogTools?: CatalogTool[];
  isToolsLoading: boolean;
  isToolsError: boolean;
  onRetryTools: () => void;
  models?: LlmModel[];
  isModelsLoading: boolean;
  isModelsError: boolean;
  onRetryModels: () => void;
  /** tool-access-control FR-13: 에이전트 상세의 붙은 도구별 허용 여부 (edit 전용) */
  toolAccess?: ToolAccessInfo[] | null;
  /** agent-kb-quick-setup: 지식 문서 블록 → 폼 부착/해제 */
  onKbAttached?: (kbId: string) => void;
  onKbDetached?: () => void;
  /** builder-save-robustness §5: 우측 패널 선택 탭 (없으면 패널이 자체 관리) */
  rightTab?: RightTabId;
  onRightTabChange?: (tab: RightTabId) => void;
}

/**
 * 2-패널 Studio 셸 — 상단 헤더 + (좌)구성 패널 + (우)테스트 패널.
 * 각 패널은 자체 스크롤 컨테이너를 가진다 (AgentChatLayout overflow:hidden 대응).
 * agent-builder-studio-ui Design §5.1.
 */
const StudioLayout = ({
  mode,
  agentId,
  form,
  onChange,
  onToolToggle,
  onSkillToggle,
  onRagConfigChange,
  onDraftArgKeyChange,
  onBuiltinToggle,
  onMiddlewareToggle,
  onStagedScheduleAdd,
  onStagedScheduleRemove,
  onMaxIterationsChange,
  onTokenLimitChange,
  onOpenersChange,
  onApplyDraft,
  onSave,
  onCancel,
  isSaving,
  systemPromptError,
  catalogTools,
  isToolsLoading,
  isToolsError,
  onRetryTools,
  models,
  isModelsLoading,
  isModelsError,
  onRetryModels,
  toolAccess,
  onKbAttached,
  onKbDetached,
  rightTab,
  onRightTabChange,
}: StudioLayoutProps) => {
  return (
    <div style={{ display: 'flex', flexDirection: 'column', height: '100%', overflow: 'hidden', background: '#fff' }}>
      <StudioHeader
        mode={mode}
        form={form}
        onChange={onChange}
        onSave={onSave}
        onCancel={onCancel}
        isSaving={isSaving}
      />

      <div style={{ flex: 1, display: 'flex', overflow: 'hidden' }}>
        {/* 좌측 구성 패널 */}
        <div style={{ flex: 1, minWidth: 0, borderRight: '1px solid #e4e4e7' }}>
          <LeftConfigPanel
            form={form}
            onChange={onChange}
            onToolToggle={onToolToggle}
            onSkillToggle={onSkillToggle}
            onRagConfigChange={onRagConfigChange}
            onDraftArgKeyChange={onDraftArgKeyChange}
            toolAccess={toolAccess}
            onKbAttached={onKbAttached}
            onKbDetached={onKbDetached}
            onBuiltinToggle={onBuiltinToggle}
            onMiddlewareToggle={onMiddlewareToggle}
            isEditMode={mode === 'edit'}
            agentId={agentId}
            systemPromptError={systemPromptError}
            catalogTools={catalogTools}
            isToolsLoading={isToolsLoading}
            isToolsError={isToolsError}
            onRetryTools={onRetryTools}
            models={models}
            isModelsLoading={isModelsLoading}
            isModelsError={isModelsError}
            onRetryModels={onRetryModels}
          />
        </div>

        {/* 우측 테스트 패널 */}
        <div style={{ flex: 1, minWidth: 0 }}>
          <AgentTestPanel
            mode={mode}
            agentId={agentId}
            agentName={form.name}
            form={form}
            models={models}
            onApplyDraft={onApplyDraft}
            selectedSkills={form.skills}
            onSkillToggle={onSkillToggle}
            stagedSchedules={form.schedules}
            onStagedScheduleAdd={onStagedScheduleAdd}
            onStagedScheduleRemove={onStagedScheduleRemove}
            onMaxIterationsChange={onMaxIterationsChange}
            onTokenLimitChange={onTokenLimitChange}
            onOpenersChange={onOpenersChange}
            tab={rightTab}
            onTabChange={onRightTabChange}
          />
        </div>
      </div>
    </div>
  );
};

export default StudioLayout;
