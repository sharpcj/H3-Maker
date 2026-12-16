import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// 开发期 Vite 与 API 分开运行，代理 /api 请求（技术方案第 3 节）
export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    port: 5173,
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8737',
        changeOrigin: true,
      },
    },
  },
  build: {
    outDir: 'dist',
  },
})
