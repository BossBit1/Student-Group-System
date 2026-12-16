import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
// Forward /api calls to the Django server so the browser sees one origin.
export default defineConfig({ plugins: [react()], server: { proxy: { '/api': 'http://127.0.0.1:8000' } } })
