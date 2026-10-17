import config from './playwright.config.js'

// Local intercepted API only; no credentials or live resources.
export default {
  ...config,
  testMatch: '**/shared.network.spec.js',
  testIgnore: [],
  use: { ...config.use, baseURL: 'http://127.0.0.1:4175' },
  webServer: {
    command: 'node node_modules/vite/bin/vite.js --host 127.0.0.1 --port 4175 --strictPort',
    url: 'http://127.0.0.1:4175',
    reuseExistingServer: false,
    env: { VITE_USE_MOCK: 'false', VITE_API_BASE: 'http://127.0.0.1:4175/fixture-api', VITE_ENABLE_REGISTER: 'false' },
  },
}
