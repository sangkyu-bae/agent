import axios, { type AxiosInstance, type InternalAxiosRequestConfig } from 'axios';
import { API_BASE_URL, API_ENDPOINTS } from '@/constants/api';
import { useAuthStore } from '@/store/authStore';
import { ApiError } from './ApiError';

interface RetryConfig extends InternalAxiosRequestConfig {
  _retry?: boolean;
}

const authApiClient: AxiosInstance = axios.create({
  baseURL: API_BASE_URL,
  headers: { 'Content-Type': 'application/json' },
  timeout: 30000,
});

// Request interceptor — Access Token + X-User-Id 주입
authApiClient.interceptors.request.use((config) => {
  const { accessToken, user } = useAuthStore.getState();
  if (accessToken) {
    config.headers.Authorization = `Bearer ${accessToken}`;
  }
  if (user?.id) {
    config.headers['X-User-Id'] = String(user.id);
  }
  return config;
});

// Response interceptor — 401 시 Token 갱신 후 재시도 (1회)
authApiClient.interceptors.response.use(
  (response) => response,
  async (error) => {
    const originalRequest = error.config as RetryConfig;

    if (error.response?.status === 401 && !originalRequest._retry) {
      originalRequest._retry = true;
      const { refreshToken, updateAccessToken, logout } = useAuthStore.getState();

      if (refreshToken) {
        try {
          // refresh 요청은 순수 axios 사용 (authApiClient 순환 참조 방지)
          const { data } = await axios.post(
            `${API_BASE_URL}${API_ENDPOINTS.AUTH_REFRESH}`,
            { refresh_token: refreshToken },
            { headers: { 'Content-Type': 'application/json' } }
          );
          updateAccessToken(data.access_token);
          originalRequest.headers.Authorization = `Bearer ${data.access_token}`;
          return authApiClient(originalRequest);
        } catch {
          logout();
          window.location.href = '/login';
        }
      } else {
        logout();
        window.location.href = '/login';
      }
    }

    // responseType: 'blob' 요청(문서 미리보기 등)은 오류 본문도 Blob으로 온다.
    // JSON 오류면 풀어서 아래 detail 해석을 그대로 쓴다 (document-theme G-9).
    if (error.response?.data instanceof Blob && error.response.data.type.includes('json')) {
      try {
        error.response.data = JSON.parse(await error.response.data.text());
      } catch {
        // 해석 실패 시 기본 메시지로 진행
      }
    }

    // FastAPI 검증 에러는 detail 필드로 내려온다 (agent-schedule 등).
    // detail이 {code, message} 객체인 라우터(document-extractor 등)도 지원.
    const detail = error.response?.data?.detail;
    const message =
      error.response?.data?.message ??
      (typeof detail === 'string' ? detail : detail?.message) ??
      '알 수 없는 오류가 발생했습니다.';
    const status = error.response?.status ?? 0;
    // approval-edit-before-approve Check G2: 코드 기반 문구 매핑이 가능하도록 보존
    const code =
      detail && typeof detail === 'object' && typeof detail.code === 'string'
        ? detail.code
        : undefined;
    // tool-access-control: 객체 detail 은 원본도 보존 (tool_ids 등 추가 필드용)
    const rawDetail = detail && typeof detail === 'object' ? detail : undefined;
    return Promise.reject(new ApiError(message, status, code, rawDetail));
  }
);

export default authApiClient;
