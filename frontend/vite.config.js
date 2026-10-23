import { defineConfig, loadEnv } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig(({ command, mode }) => {
  const env = loadEnv(mode, process.cwd(), 'VITE_')
  // A production build talks to the real API unless the mock is asked for (src/lib/api.js).
  // Without an API address such a build cannot log anyone in, so stop here and say why.
  if (command === 'build' && env.VITE_USE_MOCK !== 'true' && !env.VITE_API_BASE) {
    throw new Error(
      'Set VITE_API_BASE to the API Gateway URL, or VITE_USE_MOCK=true for a build with mock data (see frontend/README.md).',
    )
  }
  return {
    plugins: [react()],
    // Reduce the shipped editor payload without removing editor features.
    build: { minify: 'terser', terserOptions: { compress: { passes: 2 } } },
    test: { include: ['src/**/*.test.js'] },
  }
})
