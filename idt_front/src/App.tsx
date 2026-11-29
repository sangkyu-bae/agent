import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom';
import AgentChatLayout from '@/components/layout/AgentChatLayout';
import ProtectedRoute from '@/components/common/ProtectedRoute';
import AdminRoute from '@/components/common/AdminRoute';
import ChatPage from '@/pages/ChatPage';
import EvalDatasetPage from '@/pages/EvalDatasetPage';
import AgentBuilderPage from '@/pages/AgentBuilderPage';
import AgentCreateEntryPage from '@/pages/AgentCreateEntryPage';
import UtilityPage from '@/pages/UtilityPage';
import ToolAdminPage from '@/pages/ToolAdminPage';
import WorkflowDesignerPage from '@/pages/WorkflowDesignerPage';
import WorkflowBuilderPage from '@/pages/WorkflowBuilderPage';
import AgentStorePage from '@/pages/AgentStorePage';
import CollectionPage from '@/pages/CollectionPage';
import CollectionDocumentsPage from '@/pages/CollectionDocumentsPage';
import KnowledgeBasesPage from '@/pages/KnowledgeBasesPage';
import KnowledgeBaseDetailPage from '@/pages/KnowledgeBaseDetailPage';
import LoginPage from '@/pages/LoginPage';
import RegisterPage from '@/pages/RegisterPage';
import AdminUsersPage from '@/pages/AdminUsersPage';
import AdminDepartmentsPage from '@/pages/AdminDepartmentsPage';
import AdminMcpServersPage from '@/pages/AdminMcpServersPage';
import AdminLlmModelsPage from '@/pages/AdminLlmModelsPage';
import AdminChunkingProfilesPage from '@/pages/AdminChunkingProfilesPage';
import AdminMultimodalPage from '@/pages/AdminMultimodalPage';
import AdminGraphRagPage from '@/pages/AdminGraphRagPage';
import AdminKbDefaultsPage from '@/pages/AdminKbDefaultsPage';
import AdminBlueprintsPage from '@/pages/AdminBlueprintsPage';
import AdminSkillsPage from '@/pages/AdminSkillsPage';
import DocumentThemesPage from '@/pages/DocumentThemesPage';
import AdminRagasPage from '@/pages/AdminRagasPage';
import AdminAgentRunsPage from '@/pages/AdminAgentRunsPage';
import AdminDashboardPage from '@/pages/AdminDashboardPage';
import AdminToolsPage from '@/pages/AdminToolsPage';
import AdminToolAccessPage from '@/pages/AdminToolAccessPage';
import AdminFirewallPage from '@/pages/AdminFirewallPage';
import AdminMiddlewarePage from '@/pages/AdminMiddlewarePage';
import WikiPage from '@/pages/WikiPage';
import AgentKnowledgePage from '@/pages/AgentKnowledgePage';
import AgentWorkspacePage from '@/pages/AgentWorkspacePage';
import KnowledgeArticlePage from '@/pages/KnowledgeArticlePage';
import AgentRunDetailPage from '@/pages/AgentRunDetailPage';
import UsageMePage from '@/pages/UsageMePage';
import JobsPage from '@/pages/JobsPage';
import MarketAnalysisPage from '@/pages/MarketAnalysisPage';
import SettingsPage from '@/pages/SettingsPage';
import AdminLayout from '@/components/layout/AdminLayout';
import { useInitAuth } from '@/hooks/useAuth';

const AuthInitializer = ({ children }: { children: React.ReactNode }) => {
  useInitAuth();
  return <>{children}</>;
};

const App = () => (
  <BrowserRouter>
    <AuthInitializer>
    <Routes>
      {/* 공개 라우트 */}
      <Route path="/login" element={<LoginPage />} />
      <Route path="/register" element={<RegisterPage />} />

      {/* 인증 필요 라우트 */}
      <Route element={<ProtectedRoute />}>
        <Route element={<AgentChatLayout />}>
          <Route path="/" element={<Navigate to="/chatpage" replace />} />
          <Route path="/chatpage" element={<ChatPage />} />
          <Route path="/documents" element={<Navigate to="/collections" replace />} />
          <Route path="/eval-dataset" element={<EvalDatasetPage />} />
          <Route path="/agent-builder" element={<AgentBuilderPage />} />
          {/* agent-create-entry Design §5.2: 에이전트 생성 진입 화면.
              ProtectedRoute 하위 배치 — 비인증 접근 시 로그인 리디렉트(§7). */}
          <Route path="/agent-builder/new" element={<AgentCreateEntryPage />} />
          <Route path="/tool-connection" element={<UtilityPage />} />
          <Route path="/tool-admin" element={<ToolAdminPage />} />
          <Route path="/workflow-designer" element={<WorkflowDesignerPage />} />
          <Route path="/workflow-builder" element={<WorkflowBuilderPage />} />
          <Route path="/agent-store" element={<AgentStorePage />} />
          <Route path="/collections" element={<CollectionPage />} />
          <Route path="/collections/:collectionName/documents" element={<CollectionDocumentsPage />} />
          <Route path="/knowledge-bases" element={<KnowledgeBasesPage />} />
          <Route path="/knowledge-bases/:kbId" element={<KnowledgeBaseDetailPage />} />
          {/* wiki-user-facing: 에이전트 지식 브라우저 + 문서 단독 뷰 */}
          <Route path="/agents/:agentId/knowledge" element={<AgentKnowledgePage />} />
          {/* agent-workspace-view: 에이전트 구성 폴더형 열람 */}
          <Route path="/agents/:agentId/workspace" element={<AgentWorkspacePage />} />
          <Route path="/knowledge/:articleId" element={<KnowledgeArticlePage />} />
          <Route path="/usage" element={<UsageMePage />} />
          {/* background-jobs: 작업함 (내 작업 + 스케줄 실행 이력) */}
          <Route path="/jobs" element={<JobsPage />} />
          {/* stock-analysis-agents: 시장 분석 (권한·모듈 off 는 페이지가 안내) */}
          <Route path="/market-analysis" element={<MarketAnalysisPage />} />
          {/* document-theme D11: 문서 테마 라이브러리 (빌더 모달 링크로 진입) */}
          <Route path="/document-themes" element={<DocumentThemesPage />} />
          {/* agent-memory: AI 메모리 관리 */}
          <Route path="/settings" element={<SettingsPage />} />
        </Route>
      </Route>

      {/* Admin 전용 라우트 */}
      <Route element={<AdminRoute />}>
        <Route element={<AdminLayout />}>
          <Route path="/admin/dashboard" element={<AdminDashboardPage />} />
          <Route path="/admin/users" element={<AdminUsersPage />} />
          <Route path="/admin/departments" element={<AdminDepartmentsPage />} />
          <Route path="/admin/tool-access" element={<AdminToolAccessPage />} />
          {/* firewall-admin-console: 방화벽 관리 (백엔드 모듈이 꺼져 있으면 안내만 표시) */}
          <Route path="/admin/firewall" element={<AdminFirewallPage />} />
          <Route path="/admin/mcp-servers" element={<AdminMcpServersPage />} />
          {/* builtin-tools D9: 도구 카탈로그 + 빌트인 토글 */}
          <Route path="/admin/tools" element={<AdminToolsPage />} />
          {/* builtin-middleware D10: 미들웨어 카탈로그 + 빌트인/강제 토글 */}
          <Route path="/admin/middleware" element={<AdminMiddlewarePage />} />
          <Route path="/admin/llm-models" element={<AdminLlmModelsPage />} />
          <Route path="/admin/chunking-profiles" element={<AdminChunkingProfilesPage />} />
          <Route path="/admin/multimodal" element={<AdminMultimodalPage />} />
          <Route path="/admin/graph-rag" element={<AdminGraphRagPage />} />
          <Route path="/admin/kb-defaults" element={<AdminKbDefaultsPage />} />
          <Route path="/admin/blueprints" element={<AdminBlueprintsPage />} />
          <Route path="/admin/skills" element={<AdminSkillsPage />} />
          <Route path="/admin/ragas" element={<AdminRagasPage />} />
          <Route path="/admin/agent-runs" element={<AdminAgentRunsPage />} />
          <Route path="/admin/agent-runs/:runId" element={<AgentRunDetailPage />} />
          <Route path="/admin/wiki" element={<WikiPage />} />
        </Route>
      </Route>

    </Routes>
    </AuthInitializer>
  </BrowserRouter>
);

export default App;
