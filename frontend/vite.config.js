import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// `npm run dev` forwards API calls to the backend. The built app is served by FastAPI itself.
const api = 'http://127.0.0.1:8000'
export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      '/merchant': api,
      '/demo': api,
      '/reviewer/queue': api,
      '/reviewer/cases': api,
      '/reviewer/documents': api,
    },
  },
})
