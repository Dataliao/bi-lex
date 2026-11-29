import path from 'node:path'

import vue from '@vitejs/plugin-vue'
import { defineConfig, loadEnv } from 'vite'

/** 诊断接口会真实调一次模型（10~60 秒），代理超时必须放宽，否则前端先断开、后端还在烧 token。 */
const DIAGNOSE_TIMEOUT_MS = 240_000

export default defineConfig(({ mode }) => {
  /**
   * 后端地址走 `.env` 的 `BI_LEX_API`，前端代码里一律用相对路径 ——
   * 端口只在这一个地方出现，换端口不用改任何组件。
   */
  const env = loadEnv(mode, process.cwd(), '')
  const backend = env.BI_LEX_API ?? 'http://127.0.0.1:5055'
  console.log(`[vite] backend proxy -> ${backend}`)

  return {
    plugins: [vue()],
    resolve: {
      alias: { '@': path.resolve(import.meta.dirname, 'src') },
    },
    server: {
      // 监听所有网卡，局域网内用本机 IP（如 172.17.50.192:5173）可直接访问
      host: '0.0.0.0',
      // 放开开发服务器跨域限制，避免带 IP/域名的来源被 CORS 拦截
      cors: true,
      port: 5173,
      strictPort: true,
      proxy: {
        '/healthz': { target: backend, changeOrigin: true },
        '/api': {
          target: backend,
          changeOrigin: true,
          timeout: DIAGNOSE_TIMEOUT_MS,
          proxyTimeout: DIAGNOSE_TIMEOUT_MS,
        },
      },
    },
    // 生产包本地预演同样支持局域网 IP 访问
    preview: {
      host: '0.0.0.0',
      cors: true,
      port: 4173,
    },
    build: {
      outDir: 'dist',
      chunkSizeWarningLimit: 1200,
    },
  }
})
