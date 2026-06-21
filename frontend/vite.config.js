import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import Components from 'unplugin-vue-components/vite'
import { VantResolver } from '@vant/auto-import-resolver'

export default defineConfig({
  plugins: [
    vue(),
    Components({
      resolvers: [VantResolver()]
    })
  ],
  server: {
    host: '0.0.0.0',
    port: 5173,
    allowedHosts: ['myocr.mjhome.top', '.mjhome.top'],
    proxy: {
      '/api': {
        // 端口必须与 backend/.env 的 PORT 一致（默认 8000；config.py 默认是 8080，
        // 实际生效值由 .env 决定）。保持单一事实源：以后只改 .env 即可。
        target: 'http://localhost:8000',
        changeOrigin: true
      },
      '/uploads': {
        target: 'http://localhost:8000',
        changeOrigin: true
      }
    }
  }
})
