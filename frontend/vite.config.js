import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

const api = 'http://127.0.0.1:8000'
// The server trusts its own computer (first admin, cameras). A visitor from the network must not look like it.
const forward = {
  target: api,
  configure: (proxy) => proxy.on('proxyReq', (out, req) => {
    const from = req.socket.remoteAddress
    if (!['127.0.0.1', '::1', '::ffff:127.0.0.1'].includes(from)) out.setHeader('x-forwarded-for', from)
  }),
}
export default defineConfig({
  plugins: [react()],
  server: { proxy: { '/api': forward, '/photos': forward } },
})
