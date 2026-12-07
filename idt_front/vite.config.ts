import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import path from 'path'

export default defineConfig({
  plugins: [
    tailwindcss(),
    react(),
  ],
  resolve: {
    alias: {
      '@': path.resolve(__dirname, './src'),
    },
  },
  server: {
    // Vite 8 은 에이전트 환경(CLAUDECODE)에서 띄우면 브라우저 오류를 HMR 웹소켓으로 전달한다.
    // 웹소켓이 연결되기 전 오류가 나면 'reading send' TypeError 로 원래 오류를 가린다.
    forwardConsole: false,
  },
  test: {
    globals: true,
    environment: 'jsdom',
    setupFiles: ['./src/__tests__/setup.ts'],
  },
})
