from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # env_file_encoding: utf-8-sig — .env 가 UTF-8 BOM 으로 저장돼 있으면
    # "utf-8" 로는 **첫 키의 이름 앞에 BOM(﻿)이 붙어** 그 한 줄만 조용히
    # 무시된다 (Check G6). BOM 없는 파일도 utf-8-sig 로 문제없이 읽힌다.
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8-sig", extra="ignore"
    )

    # Database
    database_url: str = "mysql+asyncmy://user:password@localhost:3306/idt"

    # Qdrant
    qdrant_host: str = "localhost"
    qdrant_port: int = 6333
    qdrant_collection_name: str = "documents"

    # LLM Wiki (LLM-WIKI-001)
    wiki_collection_name: str = "wiki_knowledge"
    # wiki-agentic-navigation D8: 프롬프트 목차 상한 (초과 시 최신순 절단)
    wiki_toc_max_items: int = 50
    wiki_toc_max_bytes: int = 4000
    # wiki-guided-routing D1: 목차 줄에 붙이는 본문 발췌 글자 수 (0 = 발췌 없음).
    # 소비 지점: src/application/wiki/toc_provider.py (저장소 SUBSTRING 인자로 전달)
    #            → src/application/agent_run/prompt_rendering.py:_toc_line (표시)
    wiki_toc_excerpt_chars: int = 120
    # wiki-folder-summaries D5: 폴더 요약 계층 (기본 off — V053 배포 선행 필요)
    wiki_folder_summaries_enabled: bool = False
    wiki_folder_mode_threshold: int = 30

    # OpenAI
    openai_api_key: str = ""
    openai_embedding_model: str = "text-embedding-3-small"
    openai_llm_model: str = "gpt-4o-mini"

    # Utility LLM Routing (admin-default-llm-routing Design §10.3)
    # 보조 LLM(의도 판정·환각 검사·요약 등)이 사용할 모델명.
    # 미설정(None)이면 관리자가 지정한 기본 모델(is_default=True)을 따라간다
    # — NPU 등 self-host 전면 테스트 시 비워둘 것.
    utility_llm_model_name: str | None = None
    # excel-analysis-llm-provider: 엑셀 분석 노드 temperature (유틸리티 LLM 경유).
    # temperature를 받지 않는 최신 Claude 모델에는 LLMFactory가 전달하지 않는다.
    excel_analysis_temperature: float = 0.3
    # L1 값 캐시 TTL(초). 다중 워커 전환 시 무효화 미전파 구간의 안전장치.
    llm_model_cache_ttl_seconds: float = 60.0
    # L2 인스턴스 캐시 상한. (model_id, updated_at, temperature) 키 기준.
    llm_instance_cache_max_entries: int = 32

    # Agent Composer (nl-agent-composer)
    # compose LLM에 주입하는 후보 도구 상한. 초과분은 절단 + 경고 로그.
    composer_max_candidates: int = 100

    # Anthropic
    anthropic_api_key: str = ""
    # claude-agent-e2e-fixes §5.1: llm_model.max_output_tokens 미설정
    # Anthropic 모델의 출력 한도
    anthropic_default_max_output_tokens: int = 16000

    # LlamaParse
    llama_parse_api_key: str = ""

    # Parser
    parser_type: str = "pymupdf"
    # KB 엑셀 업로드 시트당 행 수 상한 — 초과 시 422 (kb-excel-upload D6)
    kb_excel_max_rows_per_sheet: int = 20000
    # 한글 문서 압축 해제 크기 상한(MB) — 초과 시 422 (hwp-parser Design §7)
    # 소비 지점: HwpDocumentParser.__init__ → 리더의 max_decompressed_bytes
    kb_hwp_max_decompressed_mb: int = 50

    # Chunking
    default_chunk_size: int = 1000
    default_chunk_overlap: int = 100

    # RAG Retrieval
    # 벡터 코사인 유사도 컷오프 전역 기본값 (0.0 = 비활성).
    # 에이전트별 RagToolConfig.score_threshold가 None일 때 사용된다.
    rag_vector_score_threshold: float = 0.0

    # document-revision Design §10.4: 개정 후보 판정 임계값 (판정 로그로 실측 후 조정)
    revision_head_chars: int = 2000
    revision_candidate_top_n: int = 3
    revision_llm_top_m: int = 2
    revision_filename_min: float = 0.6
    revision_content_min: float = 0.5  # Act-1 C1 (SC-3 평가로 보정)
    revision_weight_filename: float = 0.4
    revision_weight_content: float = 0.6
    revision_suggest_min_combined: float = 0.80
    revision_llm_timeout_s: float = 8.0

    # Elasticsearch
    es_host: str = "localhost"
    es_port: int = 9200
    es_scheme: str = "http"
    es_index: str = "documents"
    es_username: str = ""
    es_password: str = ""
    es_ca_certs: str = ""
    es_max_retries: int = 3
    es_retry_on_timeout: bool = True
    es_request_timeout: int = 30

    # Redis
    redis_host: str = "localhost"
    redis_port: int = 6379
    redis_password: str = ""
    redis_db: int = 0
    redis_max_connections: int = 20

    # LangSmith
    langsmith_tracing: bool = False
    langchain_endpoint: str = "https://api.smith.langchain.com"
    langchain_api_key: str = ""

    # Tavily
    tavily_api_key: str = ""

    # Agent Runtime (runtime-datetime-context D11)
    # 런타임 시스템 프롬프트 `[현재 날짜]` 블록의 기준 타임존 (IANA 이름).
    # 소비 지점: src/api/main.py 가 아래 생성자에 agent_timezone= 으로 주입 →
    #   WorkflowCompiler / GeneralChatUseCase / RAGAgentUseCase / ExcelAnalysisWorkflow
    #   → src/application/agent_run/prompt_rendering.py:render_datetime_block(tz)
    # application 레이어는 이 설정을 직접 import하지 않는다 (kwarg 주입만).
    agent_timezone: str = "Asia/Seoul"

    # claude-agent-e2e-fixes §5.4: 수퍼바이저가 같은 워커를 연속 호출할 수 있는 횟수.
    # 상한에서 안내하고, 그래도 같은 워커를 고르면 최종 답변으로 종료한다. 0이면 비활성.
    supervisor_max_consecutive_worker_calls: int = 2

    # Supervisor Early Finish (supervisor-early-finish-fix Design §3.3, D-07)
    # 수집 워커 산출의 '빈 결과' 판정 보조 문구 (콤마 구분).
    # 사이트·언어별 표현은 데이터로 관리한다 — 코어에 하드코딩하지 않는다.
    # 소비 지점: src/api/main.py 가 tuple로 정규화해 WorkflowCompiler 생성자에
    #   empty_result_patterns= 으로 주입 → EmptyResultPolicy.detect(patterns=...)
    # application/domain 레이어는 이 설정을 직접 import하지 않는다 (kwarg 주입만).
    # 과탐 주의: 짧은 상위 문자열("데이터가 없습니다")은 무관한 문맥까지 잡으므로
    # 넣지 않는다. 필요한 표현은 배포 없이 환경변수로 추가한다.
    empty_result_patterns: str = (
        "등록된 데이터가 없습니다,검색 결과가 없습니다,"
        "조회된 데이터가 없습니다,조회 결과가 없습니다"
    )

    # Worker Capability Denial (worker-capability-denial-guard Design §3.3, D-03)
    # 워커 산출의 '에이전트 능력 부정' 판정 문구 (콤마 구분).
    # 소비 지점: src/api/main.py 가 tuple로 정규화해 WorkflowCompiler 생성자에
    #   capability_denial_patterns= 으로 주입 → CapabilityDenialPolicy.detect(patterns=...)
    # application/domain 레이어는 이 설정을 직접 import하지 않는다 (kwarg 주입만).
    # 과탐 주의: "할 수 없습니다"류 짧은 상위 문자열과, 워커의 정당한 범위 표기
    # "이 워커의 범위 밖"은 넣지 않는다. 빈 문자열이면 판정이 꺼진다.
    # 기본값은 실측 워커 산출(런 031564e4)에서 뽑았다.
    capability_denial_patterns: str = (
        "어떤 도구로도,어떤 워커로도,조회할 수 없도록 제한,"
        "제 권한 밖,제 범위 밖,권한/범위 밖"
    )

    # agent-run-source-citations §10.3: 에이전트 답변당 근거 칩 상한.
    # 소비 지점: src/api/runtime_di.py make_run_sources_service → RunSourcesService.
    agent_run_sources_max_items: int = 6

    # agent-run-tool-trace §10.4: 답변당 도구 실행 내역 항목 상한(추론 포함).
    # 초과분은 omitted_count 로만 알린다. 실데이터 런당 최대 도구 호출 15건(2026-11-03).
    # 소비 지점: src/api/runtime_di.py make_run_tool_trace_service → RunToolTraceService.
    agent_run_tool_trace_max_items: int = 50

    # Draft Grounding Check (draft-grounding-check Design §5.4)
    # action 초안·final_answer 를 근거 판정 → 재작성 루프에 통과시킨다.
    # 소비 지점: src/api/main.py 가 GroundedGenerator·WorkflowCompiler 에 주입.
    # false 면 판정·재작성 LLM 호출 0 (기존 동작).
    grounding_check_enabled: bool = True
    draft_grounding_max_retries: int = 2
    answer_grounding_max_retries: int = 1
    grounding_corpus_max_chars: int = 24000
    # 판정 전용 모델(등록된 활성 LLM 모델의 model_name). 못 찾으면 기본 모델로 폴백,
    # 빈 문자열이면 관리자 유틸리티 모델. L3 실측(2026-09-30): gpt-4o-mini 는 조회
    # 결과에 그대로 있는 제목·금액까지 '근거 없음' 으로 판정해 정상 문장을 지웠고,
    # gpt-4.1-mini 는 근거 없는 대표번호를 놓쳤다. gpt-4o 는 양쪽 모두 통과.
    grounding_judge_model: str = "gpt-4o"

    # Analysis
    analysis_max_retries: int = 3
    analysis_retry_on_hallucination: bool = True
    analysis_require_web_search_on_retry: bool = True
    analysis_min_confidence_score: float = 0.7
    analysis_max_hallucination_score: float = 0.3

    # Ollama
    ollama_base_url: str = "http://localhost:11434"
    ollama_default_model: str = "llama3.2"
    ollama_max_tokens: int = 4096
    ollama_temperature: float = 0.7
    ollama_timeout: int = 120

    # Chart Builder
    # chart-builder: 한 응답에 포함할 최대 차트 개수 (Design D1).
    chart_max_count: int = 3

    # Analysis Snapshot (analysis-data-continuity Design §3.8)
    # 분석 원천 데이터 스냅샷 — 항목/총량 상한(문자), 재주입할 최신 스냅샷 수.
    # 상한 근거: compact 후 총량(요약 ≤512자 + 최근 3메시지 + 스냅샷) 기준.
    analysis_snapshot_item_max_chars: int = 4000
    analysis_snapshot_total_max_chars: int = 8000
    analysis_snapshot_retention: int = 2
    # General Chat 스냅샷 수집 제외 도구 (콤마 구분) — 웹 스니펫은 데이터성 낮음.
    analysis_snapshot_excluded_tools: str = "tavily_search"

    # Analysis Source Preservation (analysis-source-preservation Design §3.5)
    # 엑셀 원천 데이터(raw_source)는 비-raw 항목과 독립 budget으로 상한한다.
    analysis_snapshot_raw_source_max_chars: int = 6000        # raw 항목당 상한(직렬화 후)
    analysis_snapshot_raw_source_total_max_chars: int = 8000  # raw 전용 total budget
    analysis_snapshot_raw_source_max_rows: int = 200          # 행 샘플링 임계
    # analysis-source-carryover: 다음 턴에 구조 그대로 이어받을 원천 셀 수 상한(턴당)
    analysis_snapshot_source_max_cells: int = 200_000
    # followup-reinjection-trim: 구조 복원된 원천의 재주입 미리보기 행 수
    analysis_snapshot_carried_preview_rows: int = 5
    # table-compute-worker §3.5: 파일 없는 표 계산 결과 상한(시트당)
    table_compute_max_rows: int = 50
    table_compute_max_cols: int = 10

    # Search Pipeline (search-node-query-pipeline)
    # search 노드 rewrite/validate/compress용 경량 LLM. 빈 값이면 per-run 에이전트 LLM 사용.
    search_pipeline_provider: str = "openai"
    search_pipeline_model_name: str = "gpt-4o-mini"

    # deep-search-pipeline FR-13/AD-2: search 노드 파이프라인 선택.
    # "legacy"=rewrite→search→validate→compress (기본, 무영향)
    # "deep"=요구 분해→병렬 검색→근거 누적→커버리지 검증→선택적 재검색 (웹검색 한정)
    # 알 수 없는 값은 경고와 함께 legacy로 폴백한다.
    search_pipeline_mode: str = "legacy"
    # 검색결과 압축 발동 임계 길이(자). 이하면 원문 그대로 전달.
    search_compress_threshold: int = 4000
    # agent-stream-noise-fix §4.6: 도구 결과 표가 이 행 수를 넘으면 워커 LLM·collect
    # 근거 본문에는 앞 N행 요약만 보인다(엑셀 원천은 원문 전체).
    tool_table_summary_min_rows: int = 50
    tool_table_summary_sample_rows: int = 5

    # Tool Selector (tool-recommender Design §10.3)
    # 바인딩 직전 유저 질의 기준으로 도구를 좁히는 경량 LLM 셀렉터.
    tool_selector_provider: str = "openai"
    tool_selector_model_name: str = "gpt-4o-mini"
    tool_selector_top_k: int = 8            # 선별 상한. 후보가 이하면 LLM 미호출
    tool_selector_timeout_sec: float = 3.0  # 초과 시 필수 세트로 폴백
    tool_selector_enabled: bool = False     # 킬스위치. 결선(module-4)에서 활성화

    # Agent Attachment (ws-agent-excel-attachment Design §10.2)
    # 빈 값이면 main.py에서 {tempdir}/agent_attachments 로 해석한다.
    agent_attachment_upload_dir: str = ""
    agent_attachment_max_bytes: int = 10 * 1024 * 1024  # 10 MiB
    agent_attachment_ttl_seconds: int = 3600  # TTL 백업 정리 기준
    # chat-image-attachment Design §10.3: 채팅 이미지 첨부
    agent_attachment_image_max_count: int = 5        # 턴당 이미지 장수 상한
    agent_attachment_image_max_edge_px: int = 1568   # 업로드 시 긴 변 축소 기준
    agent_attachment_image_jpeg_quality: int = 90    # jpeg/webp 재인코딩 품질
    agent_attachment_image_max_pixels: int = 40_000_000  # 디코딩 폭탄 차단(PIL)
    agent_attachment_image_detail: str = "high"      # openai image detail (high|low|auto)
    # excel-multi-source-join Design §10.3: 엑셀 여러 개 첨부·합치기·연결
    agent_attachment_excel_max_count: int = 5        # 턴당 엑셀 첨부 개수 상한
    excel_join_max_row_ratio: int = 2                # join 결과 행 상한 = 왼쪽 행 × 배수
    excel_analysis_input_max_chars: int = 60_000     # 병합 원천이 넘으면 분석 프롬프트 요약
    # image-generation-tool Design §10.3: 이미지 생성 도구
    image_generation_max_per_turn: int = 4          # 턴당 생성 상한 (서브 그래프는 절반)
    image_generation_default_size: str = "1024x1024"
    image_generation_timeout_sec: float = 60.0      # provider 호출 1건 타임아웃
    image_generation_max_prompt_chars: int = 2000

    # Document Extractor (document-template-extractor Design §5)
    document_extractor_max_file_mb: int = 20          # 업로드 상한 (R8)
    document_extractor_max_slots: int = 30            # 슬롯 개수 상한
    document_extractor_max_regen: int = 10            # refine/재생성 상한 (R5)
    # 슬롯 추출 LLM 입력 HTML 상한(문자) — 모델 TPM 한도 초과(429) 방지
    document_extractor_llm_html_max_chars: int = 20000
    # 원본 영구 보관 디렉토리 (D3). 빈 값이면 main.py에서 uploads/document_templates 해석.
    document_template_dir: str = ""
    # 기본 MCP 변환 도구 id ("mcp_{uuid}") — extract 요청에 미지정 시 폴백 (D5).
    document_extractor_pdf_to_html_tool_id: str = ""
    document_extractor_html_to_doc_tool_id: str = ""
    # 미리보기 전용 layout 변환 (doc-extractor-preview-highlight D9).
    # "layout"=PDF 미리보기 이원화 활성, "off"=비활성(text HTML 폴백).
    document_extractor_preview_mode: str = "layout"
    document_extractor_preview_dpi: int = 120         # 72~300 (MCP 계약)

    # Excel Preview (excel-preview Design §4.3)
    # 소비: src/api/main.py → PreviewExcelUseCase (시트당 프리뷰 상한, FR-03)
    excel_preview_max_rows: int = 100  # 시트당 프리뷰 행 상한 (헤더 제외)
    excel_preview_max_cols: int = 50   # 시트당 프리뷰 열 상한

    # Document Generator (doc-generator Design §4-5)
    document_generator_max_sections: int = 20         # 섹션 개수 상한
    # 작성 LLM 입력(근거/대화 각각) 상한(문자) — 모델 TPM 한도 초과(429) 방지
    document_generator_llm_input_max_chars: int = 20000

    # sub-agent-handoff-quality §10: 하위 에이전트 전달 상한(문자)
    # 참고자료 — 다른 담당 산출을 담당별 앞·뒤 보존으로 자르는 상한(기존 고정 4,000)
    sub_agent_reference_max_chars: int = 12000
    # 하위 결과 — 부모에 넘길 때 이 길이를 넘으면 보조 LLM 요약(실패 시 결정적 자르기)
    sub_agent_answer_max_chars: int = 12000
    sub_agent_answer_summary_timeout_seconds: float = 30.0
    # 기본 MCP 변환 도구 id — 빈 값이면 extractor 키로 폴백 (D5 체인)
    document_generator_html_to_doc_tool_id: str = ""

    # 문서 폰트 임베드 (fix-doc-generator-korean-font Design §10.3)
    # MCP 변환 서버에 한글 폰트가 없어 생성 PDF 한글이 .notdef 로 깨지는 문제 대응.
    # 변환 직전 HTML 에 사용 문자만 서브셋한 폰트를 @font-face data URI 로 심는다.
    document_font_embed_enabled: bool = True          # 사고 시 즉시 차단용 스위치
    document_font_family: str = "Pretendard"          # 임베드 폰트 패밀리명
    document_font_dir: str = "resources/fonts"        # 폰트 자산 디렉토리
    document_font_max_embed_kb: int = 200             # 초과 시 경고(차단 아님)

    # document-theme (Design §7·§10.2): 테마 로고 업로드 상한 (PNG/JPEG, KB)
    document_theme_logo_max_kb: int = 200

    # golden-sample-blueprint (Design §8.3) — 선택 env. 비전 모델·동시성은 multimodal_setting
    blueprint_font_dir: str = ""                      # 서버 설치 폰트 디렉토리(빈 값 = 기본 폰트만)
    blueprint_default_font: str = "NanumGothic"       # 미매핑 폰트 대체 기본 폰트명

    # MCP Registry
    # transport별 인증/서버 config(auth_config/server_config)를 DB 저장 시
    # Fernet 대칭암호화하는 키 (urlsafe base64 32B). 빈 값이면 암호화 비활성(SSE 호환).
    # 키 생성: python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
    mcp_secret_key: str = ""

    # mcp-tool-auto-sync R-03: MCP 서버 등록/수정 직후 수행하는 도구 카탈로그
    # 동기화의 대기 상한(초). 초과하면 sync만 중단하고 등록/수정은 성공시킨다(FR-03).
    # 선례: tool_selector_timeout_sec
    mcp_tool_sync_timeout_sec: float = 10.0

    # Agent Schedule (agent-schedule)
    # 외부 트리거(POST /internal/schedules/trigger) 인증 토큰.
    # 빈 값이면 트리거 비활성(503). 외부 cron 이 X-Scheduler-Token 헤더로 전달.
    scheduler_trigger_token: str = ""

    # Section Summary (card-section-summary Design D17)
    # 섹션 요약 백그라운드 잡 — LLM 동시 호출 상한 / LLM 입력 절단(문자) /
    # stale 판정 기준(초, 서버 재시작 고아 복구) / 문서당 섹션 수 상한(초과 시 잡 failed).
    section_summary_concurrency: int = 3
    section_summary_input_char_cap: int = 12000
    section_summary_stale_seconds: int = 600
    section_summary_max_sections: int = 500

    # Document Summary (document-summary-routing Design D14)
    # 문서 요약 LLM 입력 상한(문자, 단일 패스/배치 분할 기준) / 계층 요약 배치 수 상한.
    document_summary_input_char_cap: int = 24000
    document_summary_max_batches: int = 10

    # Eval Hub — 문서→QA 초안 생성 (eval-hub Design A6)
    # LLM 입력 절단 상한(문자, 429 방지) / 1회 생성 QA 쌍 상한 / 생성 모델 / 업로드 파일 크기 상한(MB)
    eval_qa_gen_max_input_chars: int = 20000
    eval_qa_gen_max_pairs: int = 15
    eval_qa_gen_model: str = "gpt-4o-mini"
    eval_qa_gen_max_file_mb: int = 15

    # PII Masking (pii-masking-integration Design §10.2)
    # 외부 LLM 경계의 가역 PII 마스킹 킬스위치. false면 서비스를 조립하지 않는다.
    pii_masking_enabled: bool = True
    # shadow: 탐지·기록만(LLM 요청 불변), on: 마스킹. 오타는 기동 실패(D-02).
    pii_masking_mode: Literal["shadow", "on"] = "shadow"
    # 활성 PII 타입(쉼표 구분): rrn,phone,email,card,account. 오타는 조립 실패.
    pii_masking_types: str = "rrn,phone,email,card,account"

    # Agent Memory (agent-memory Design §3-4)
    # 사용자당 활성 메모리 개수 상한 / 주입 블록 문자 예산(한글 1자≈1토큰 보수 근사)
    memory_max_active_per_user: int = 30
    memory_inject_token_cap: int = 800
    # agent-memory-org-scope: 부서(org) 공유 메모리 개수 상한
    memory_max_active_per_department: int = 50

    # Agent Memory Extraction (agent-memory-extraction Design §3-4)
    # 대화 후 백그라운드 후보 추출 — 기본 off 배포, 검증 후 on.
    memory_extraction_enabled: bool = False
    memory_extraction_model_name: str = "gpt-4o-mini"
    memory_extraction_max_per_turn: int = 3
    memory_max_pending_per_user: int = 20

    # Agent Eval Gate (agent-eval-gate)
    # 관리자 최근 부정 피드백 조회 상한
    eval_recent_negative_limit: int = 20

    # Recurring Feedback Promotion (recurring-feedback-promotion §3-1)
    # 같은 주제 반복 👎 → 기존 draft 강화(refs 지지·confidence 가중) — 독립 opt-in.
    wiki_feedback_reinforce_enabled: bool = False

    # Eval Feedback Loop (eval-feedback-loop §3-1)
    # 이유(comment) 있는 👎 저장 시 부정 맥락 메모리 추출 트리거.
    # memory_extraction_enabled(매 턴 추출)와 독립 opt-in — 기본 off 배포.
    eval_feedback_extraction_enabled: bool = False

    # Wiki Feedback Loop (wiki-feedback-loop §3-1)
    # 이유 있는 👎 → 위키 draft 환류 — memory 환류와 독립 opt-in, 기본 off.
    wiki_feedback_draft_enabled: bool = False

    # Background Jobs (background-jobs Design §4-4)
    # 워커 루프 기동 스위치 (D13) — 테스트/도구 실행 시 false 로 무회귀 보장.
    background_worker_enabled: bool = True
    background_job_poll_interval_sec: float = 5.0
    background_job_max_concurrency: int = 2
    # 내장 스케줄러 틱 주기 (D1) — 외부 cron 대체
    background_schedule_tick_interval_sec: float = 30.0
    # firewall-agent design §10.2: 바쁨 판정에서 이보다 오래된 status=running 회차는
    # 고아(서버 재시작 등)로 보고 세지 않는다.
    agent_busy_run_stale_seconds: int = 1800
    # firewall-agent design §10.2: 알림 수신(Alertmanager 웹훅) — 본문 상한, 재전송 중복 창(초)
    alert_hook_max_body_bytes: int = 262144
    alert_hook_dedupe_seconds: int = 600
    # approval-gate Check G5: 예약 집행 tick 주기(초). 워커 루프가 호출한다.
    # 집행 지연 상한 = 이 값 (금리 00시 집행이면 최대 이만큼 늦어질 수 있다).
    approval_executor_tick_seconds: float = 60.0
    # approval-edit-before-approve §7: 수정 후 승인 시 필드당 길이 상한(자).
    approval_edit_max_field_chars: int = 20000

    # Prompt Guard (prompt-guard Design §4.3)
    # 소비 지점은 모두 src/api/main.py — get_prompt_guard() / _build_prompt_guard().
    # false 면 팩토리가 None 을 돌려 두 채팅 유스케이스는 가드 없는 기존 동작.
    # 소비: main.py get_prompt_guard() `if not settings.prompt_guard_enabled`.
    prompt_guard_enabled: bool = True
    # "block" | "log_only" — log_only 는 BLOCK 판정이어도 차단하지 않고 로그·스텝만 (FR-11).
    # 소비: main.py _build_prompt_guard() → PromptGuardService(mode=) (잘못된 값은 ValueError
    # → 조립 실패 → 가드 비활성 + warning 1회. 운영 .env 오타 주의).
    prompt_guard_mode: str = "block"
    # REVIEW 구간 LLM 판정 사용 여부. false 면 REVIEW 는 PASS (규칙 BLOCK 은 그대로).
    # 소비: main.py _build_prompt_guard() `judge = LlmInjectionJudge(...) if ... else None`.
    prompt_guard_judge_enabled: bool = True
    # 판정기 타임아웃(초) — 초과 시 fail-open (FR-06).
    # 소비: main.py _build_prompt_guard() → PromptGuardService(judge_timeout_seconds=).
    prompt_guard_judge_timeout_seconds: float = 3.0
    # 판정기에 보내는 최대 글자 수 — 초과분은 머리/꼬리 절반씩 (Design OQ4).
    # 소비: main.py _build_prompt_guard() → PromptGuardService(judge_max_chars=).
    prompt_guard_judge_max_chars: int = 3000

    # Source Passage Viewer (source-passage-viewer Design §11.2 #6)
    # 근거 칩 → 원문 구절 음영. 킬스위치 기본 off — false 면 원본 보관·칩 viewer 키·
    # 원본 API 라우터가 모두 없던 상태. 소비: src/api/source_viewer_di.py build_source_viewer() `if not settings.source_viewer_enabled`.
    source_viewer_enabled: bool = False
    # 원본 파일 보관 루트. 비우면 원본 보관 off(텍스트 뷰어만).
    # 소비: src/api/source_viewer_di.py build_source_viewer() → LocalDiskOriginalStore(root).
    document_original_storage_dir: str = ""

    # Firewall Admin Console (firewall-admin-console Design §10.3)
    # fireware 방화벽 관리 화면용 백엔드. 킬스위치 기본 off — false 면 조립하지 않고
    # /api/v1/admin/firewall/* 라우터가 없다(404).
    # 소비: src/api/firewall_admin_di.py build_firewall_admin()
    # `if not settings.firewall_admin_enabled`.
    firewall_admin_enabled: bool = False
    # fwctl(차단 집행 API) base URL. idt 를 컨테이너로 띄우면 host.docker.internal 사용.
    # 소비: firewall_admin_di.build_firewall_admin() → FwctlClient(base_url=).
    firewall_admin_fwctl_url: str = "http://127.0.0.1:8070"
    # fwctl Bearer 토큰(fireware .env 의 FWCTL_TOKEN 과 같은 값). 비면 차단 계열이
    # FWCTL_AUTH_FAILED 로 실패하고 status 가 configured=false 를 돌려준다.
    # 소비: firewall_admin_di.build_firewall_admin() → FwctlClient(token=).
    firewall_admin_fwctl_token: str = ""
    # Grafana base URL — 알림 룰 상태와 Loki 쿼리(데이터소스 프록시), 대시보드 링크.
    # 소비: firewall_admin_di.build_firewall_admin() → GrafanaClient(base_url=), dashboard_url.
    firewall_admin_grafana_url: str = "http://127.0.0.1:3000"
    # Grafana 서비스 계정 토큰(Viewer). 비면 탐지·감사 조회가 GRAFANA_UNAVAILABLE.
    # 소비: firewall_admin_di.build_firewall_admin() → GrafanaClient(token=).
    firewall_admin_grafana_token: str = ""
    # firewall-agent design §4.4: 방화벽 화면 자동 점검 토글 대상 보안 에이전트 ID.
    # 비어 있으면 화면에 "보안 에이전트 미설정" 안내만 나온다.
    # 소비: firewall_admin_di._automation_factory() → FirewallAutomationService(agent_id=).
    firewall_admin_agent_id: str = ""

    # Windows Desktop Agent (windows-desktop-agent 설계서 §10). 킬스위치 기본 off — false 면
    # /api/v1/desktop/* 라우터가 없다(404).
    # 소비: src/api/desktop_agent_di.py wire_desktop_agent().
    desktop_agent_enabled: bool = False
    # 요청문을 해석할 모델 llm_model.id. 관리자 기본 모델과 분리한다. 비면 직접 선택만 가능하다.
    # 소비: desktop_agent_di.wire_desktop_agent() → LlmPolicy(model_id=).
    desktop_agent_llm_model_id: str = ""
    # 외부 LLM 을 허용할 "사용자ID:장치ID" 목록(쉼표 구분). 개발자 PC 테스트용이며,
    # 내부 LLM 으로 전환하면 비운다.
    # 소비: desktop_agent_di.wire_desktop_agent() → LlmPolicy(test_devices=).
    desktop_agent_external_llm_test_devices: str = ""
    # 내부 LLM 호스트 이름 목록(쉼표 구분, 포트 제외). 목록에 없으면 외부로 본다.
    # 소비: desktop_agent_di.wire_desktop_agent() → LlmPolicy(internal_hosts=).
    desktop_agent_internal_llm_hosts: str = ""

    # stock-analysis-agents §15: 시장 분석 모듈. 킬스위치 기본 off — false 면 조립하지 않고
    # /api/v1/market-analysis/* 라우터가 없다(404). 자동 분석 on/off 는 DB 설정(화면)이다.
    # 소비: src/api/market_analysis_di.py build_market_analysis().
    market_analysis_enabled: bool = False
    # 회차 실행기(lifespan task) — 모듈이 켜졌을 때만 의미가 있다. 여러 인스턴스 중 일부만
    # 회차를 돌리고 싶을 때 false 로 둔다(회차는 DB UNIQUE 로 1회만 실행된다, design DD6).
    # 소비: market_analysis_di.build_market_analysis() → MarketAnalysisParts.ticker_enabled.
    market_analysis_ticker_enabled: bool = True

    # Answer Citation Verification (answer-citation-verification Design §10.1)
    # 답변 [n] 인용 + 근거 판정 같은 호출로 검증 + 칩 인용 표시. 킬스위치 기본 off —
    # false 면 검색 머리말·답변 프롬프트·판정 호출·칩 payload 가 모두 기존과 같다.
    # 소비: src/api/answer_citation_di.py build_answer_citation()
    # `if not settings.answer_citation_enabled`.
    answer_citation_enabled: bool = False
    # 실행 단위 번호 레지스트리 보존 시간·최대 실행 수(프로세스 메모리).
    # 소비: src/api/answer_citation_di.py build_answer_citation()
    # → CitationRegistry(...).
    answer_citation_registry_ttl_seconds: float = 1800.0
    answer_citation_registry_max_runs: int = 1000

    # Judgment Backend (judgment-backend Design §4.3)
    # 소비 지점은 전부 src/api/main.py get_judgment_backend()
    # → src/infrastructure/judgment/factory.py build_judgment_backend().
    # "jev" | "anyjev" | "off". off(기본)면 팩토리가 None → search_decision 은 기존
    # LLM 어댑터 그대로. 오타는 ValueError → 조립 실패 → None + warning 1회
    # (prompt_guard_mode 와 같은 함정 — 기동 로그 확인).
    judgment_backend: str = "off"
    # 판정 1회 타임아웃(초). 두 어댑터 모두 적용, 초과 시 JudgmentTimeoutError →
    # 소비 지점 폴백. 소비: factory.py → *JudgmentAdapter(timeout_seconds=).
    judgment_timeout_seconds: float = 3.0
    # Jev(TypeSafe) — 소비: factory.py _build_jev(). 키 없으면 조립 실패 → None.
    typesafe_api_key: str | None = None
    # None 이면 SDK 기본(https://api.typesafe.ai).
    typesafe_base_url: str | None = None
    typesafe_model: str = "jev-latest"
    # AnyJev(`python -m anyjev.serve`) — 소비: factory.py _build_anyjev().
    # URL 없으면 조립 실패 → None. 서버는 인증이 없다 — 내부망 주소만 넣을 것
    # (스킴 http/https 만 검증, 호스트는 검증하지 않는다 — Design D16).
    anyjev_base_url: str | None = None
    # 응답 model 표기용(요청엔 안 실림 — 서버 --model 이 결정, Design D4).
    anyjev_model: str | None = None
    # search_decision Noul 확률 → bool 임계값 (p >= thr 이면 웹검색 필요, Design D13).
    # 소비: main.py create_analyze_excel_use_case()
    # → JudgmentSearchDecisionAdapter(threshold=). 0~1 밖이면 ValueError.
    search_decision_judgment_threshold: float = 0.5

    # Graph RAG (graph-rag-foundation Design §10.2) — 소비 지점은 전부
    # src/api/graph_rag_di.py wire_graph_rag(). 노출 단계·추출 on/off 같은 운영값은
    # DB(graph_rag_setting)에 있고, 여기는 접속·인프라 값만 둔다.
    # "off"(기본) | "neo4j". 오타·드라이버 미설치·접속 정보 누락은 경고 후 off.
    graph_backend: str = "off"
    # 자체 호스팅 bolt://host:7687 또는 Aura neo4j+s://xxxx.databases.neo4j.io
    # (D1-a: 주소만 바꾸면 전환, 코드 분기 없음). 비밀번호는 .env 에만.
    neo4j_uri: str | None = None
    neo4j_user: str = "neo4j"
    neo4j_password: str | None = None
    neo4j_database: str = "neo4j"
    neo4j_max_pool_size: int = 10
    neo4j_connect_timeout_s: float = 5.0
    # 엔티티 이름 임베딩 — None 이면 openai_embedding_model. 차원은 벡터 인덱스와 같아야
    # 한다(불일치면 기동 시 모듈 비활성). Aura Free 용량 때문에 512 로 축소(Design §3.2).
    graph_entity_embedding_model: str | None = None
    graph_entity_embedding_dimensions: int = 512
    # 관리자 health 표시용 Aura Free 한도 (가입 시 가격 페이지에서 재확인).
    graph_aura_free_node_limit: int = 200000
    graph_aura_free_rel_limit: int = 400000

    # ma-round-stall-guard §3.7: 시장 분석 회차 단계 상한·유예(초)
    ma_brief_max_s: float = 90.0
    ma_manage_max_s: float = 600.0
    ma_scan_chunk_max_s: float = 90.0
    ma_stock_max_s: float = 900.0
    ma_round_max_s: float = 3600.0
    ma_step_grace_s: float = 10.0
    ma_stock_grace_s: float = 15.0
    ma_round_grace_s: float = 30.0

    # ma-outcome-tracking §10: 매수 판단 사후 성과 갱신 상한(초)
    ma_outcome_max_s: float = 900.0
    ma_outcome_stock_max_s: float = 60.0

    # ma-round-stall-guard §3.6: 이벤트 루프 멈춤 감지 (로그만 남긴다)
    loop_lag_monitor_enabled: bool = True
    loop_lag_warn_s: float = 10.0

    # Application
    debug: bool = False


settings = Settings()
