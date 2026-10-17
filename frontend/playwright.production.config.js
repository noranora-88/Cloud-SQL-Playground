import config from './playwright.config.js'

// The same behavior gate against the actual minified mock production build.
export default {
  ...config,
  webServer: {
    command: 'node node_modules/vite/bin/vite.js preview --host 127.0.0.1 --port 4173 --strictPort',
    url: config.webServer.url,
    reuseExistingServer: false,
  },
}
