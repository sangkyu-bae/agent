// agent-builder-edit-mapping (Design §2-1)
// 수정 모드 프라임: GetAgent 응답(저장 형식)을 폼 데이터(카탈로그 형식)로 변환한다.
// - 모델: llm_model_id(id) → model_name 역매핑 (초안 적용 경로와 동일 규칙)
// - 도구: 저장 형식 tool_ids → 카탈로그 형식 (mapDraftToolIdsToCatalog 재사용)
// - RAG 설정: RAG worker tool_config → form.toolConfigs 복원
import type { AgentDetail } from '@/types/agentStore';
import type { LlmModel } from '@/types/llmModel';
import type { CatalogTool } from '@/types/toolCatalog';
import type { AgentBuilderFormData } from '@/types/agentBuilder';
import type { RagToolConfig } from '@/types/ragToolConfig';
import { DEFAULT_RAG_CONFIG } from '@/types/ragToolConfig';
import { MAX_ITERATIONS, TOKEN_LIMIT } from '@/constants/agentSettings';
import { mapDraftToolIdsToCatalog } from './draftToolMapping';
import { draftFromGenerationTypeInfo } from './documentGenerator';
import { draftFromWorkerToolConfig } from '@/utils/presentationGenerator';
import { draftFromImageWorkerToolConfig } from '@/utils/imageGeneration';
import { IMAGE_GENERATE_WORKER_TOOL_ID } from '@/types/imageGeneration';
import { draftArgKeysFromWorkers } from '@/utils/toolConfigPayload';
import { REASONING_EFFORT_LABEL, type ReasoningEffort } from '@/types/reasoningEffort';

/** RAG 도구의 저장 형식 tool_id (worker.tool_id) */
const RAG_WORKER_TOOL_ID = 'internal_document_search';

/** RAG 도구의 카탈로그 형식 tool_id (form.tools / 도구함 / ToolPicker) */
export const RAG_CATALOG_TOOL_ID = 'internal:internal_document_search';

/** 수정 모드 진입 시 서버 detail → 폼 데이터 매핑 (순수 함수). */
export function mapDetailToForm(
  detail: AgentDetail,
  models: LlmModel[] | undefined,
  catalogTools: CatalogTool[] | undefined,
): AgentBuilderFormData {
  // 역매핑 실패(레지스트리에서 삭제된 모델) 시 raw id 유지 → 라벨 폴백이 안내
  const modelName =
    models?.find((m) => m.id === detail.llm_model_id)?.model_name ??
    detail.llm_model_id;

  const ragWorker = detail.workers.find(
    (w) =>
      (w.worker_type ?? 'tool') === 'tool' &&
      w.tool_id === RAG_WORKER_TOOL_ID &&
      w.tool_config,
  );
  // DEFAULT 머지로 서버 저장분에 없는 신규 필드(use_wiki_first 등) 기본값 보장
  const toolConfigs: Record<string, RagToolConfig> = ragWorker
    ? {
        [RAG_CATALOG_TOOL_ID]: {
          ...DEFAULT_RAG_CONFIG,
          ...(ragWorker.tool_config as Partial<RagToolConfig>),
        },
      }
    : {};

  const subAgents = detail.workers
    .filter((w) => w.worker_type === 'sub_agent' && w.ref_agent_id)
    .map((w) => ({
      ref_agent_id: w.ref_agent_id as string,
      name: w.ref_agent_name ?? (w.ref_agent_id as string),
      description: w.description ?? '',
      ...(w.ref_agent_deleted ? { deleted: true } : {}),
    }));

  return {
    name: detail.name,
    description: detail.description,
    model: modelName,
    systemPrompt: detail.system_prompt,
    tools: mapDraftToolIdsToCatalog(detail.tool_ids, catalogTools),
    temperature: detail.temperature,
    // agent-reasoning-effort §5.1: 저장값 복원 — 지원 여부 정리는 모달이 모델 기준으로 한다
    reasoningEffort: toReasoningEffort(detail.reasoning_effort),
    toolConfigs,
    // approval-gate-run-termination §5.1: 승인 필요 도구의 본문 인자 프리필
    draftArgKeys: draftArgKeysFromWorkers(detail.workers),
    subAgents,
    skills: detail.skill_ids ?? [],
    // edit 모드 스케줄은 SchedulePanel이 서버 직결 — staged 미사용
    schedules: [],
    // builtin-tools: edit 모드에선 저장된 워커가 그대로 tools에 매핑되므로 미사용
    excludedBuiltinTools: [],
    // builtin-middleware: create 전용 opt-out — edit 모드 미사용
    excludedBuiltinMiddlewares: [],
    // builtin-middleware: edit 폼 프리필 (전체 교체 전송의 기준선)
    middlewares: detail.middleware_types ?? [],
    // doc-generator FR-12: 활성 문서 유형 프리필 (없으면 null — 저장 시 미전송=무변경)
    documentGeneratorDraft: detail.document_generation_type
      ? draftFromGenerationTypeInfo(detail.document_generation_type)
      : null,
    // golden-sample-blueprint D7: presentation_generator 워커 tool_config 프리필
    presentationGeneratorDraft: draftFromWorkerToolConfig(
      detail.workers.find((w) => w.tool_id === 'presentation_generator')?.tool_config,
    ),
    // image-generation-tool Design §4.2: image_generate 워커 tool_config 프리필
    imageGenerationDraft: draftFromImageWorkerToolConfig(
      detail.workers.find((w) => w.tool_id === IMAGE_GENERATE_WORKER_TOOL_ID)?.tool_config,
    ),
    // agent-settings-tab D5: 서버는 항상 값을 반환 — 폴백은 방어용
    maxIterations: detail.max_iterations ?? MAX_ITERATIONS.DEFAULT,
    // agent-token-limit D12: 구 서버 응답은 필드 부재 → 기본값
    tokenLimit: detail.token_limit ?? TOKEN_LIMIT.DEFAULT,
    // agent-opener FR-10: edit 프라임 (구 서버 응답은 필드 부재 → [])
    openers: detail.openers ?? [],
    // wizard-template-request Act-1 (G3): 저장된 양식 존재 여부 — 상세 응답에는
    // 템플릿 본문이 없고 워커 tool_config.template_id 만 있다. 드래프트로 되돌리지
    // 않는 이유: 원본 파일 id 가 만료돼 재저장 시 실패하므로 "존재 표시"만 한다.
    savedTemplateId: savedTemplateIdFromWorkers(detail.workers),
  };
}

/** 추출기 워커의 저장 형식 tool_id (worker.tool_id) */
const EXTRACTOR_WORKER_TOOL_ID = 'document_extractor';

/** 추출기 워커 tool_config 의 template_id (없으면 null). */
export const savedTemplateIdFromWorkers = (
  workers: AgentDetail['workers'],
): string | null => {
  const worker = workers.find(
    (w) =>
      (w.worker_type ?? 'tool') === 'tool' && w.tool_id === EXTRACTOR_WORKER_TOOL_ID,
  );
  const templateId = (worker?.tool_config as { template_id?: unknown } | undefined)
    ?.template_id;
  return typeof templateId === 'string' && templateId ? templateId : null;
};

/** 서버 문자열 → 폼 값. 모르는 값·없음은 null(모델 기본값). */
function toReasoningEffort(value: string | null | undefined): ReasoningEffort | null {
  return value && value in REASONING_EFFORT_LABEL ? (value as ReasoningEffort) : null;
}
