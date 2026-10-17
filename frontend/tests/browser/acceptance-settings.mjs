// Owner-run only. Never defaults to a production URL or real account credentials.
export function settings(env = process.env) {
  if (env.RUN_BROWSER_ACCEPTANCE !== '1') throw new Error('Set RUN_BROWSER_ACCEPTANCE=1 for two dedicated empty accounts')
  const required = ['BROWSER_FRONTEND_URL', 'BROWSER_API_URL', 'BROWSER_DEPLOYED_SHA', 'BROWSER_FRONTEND_SHA', 'BROWSER_A_EMAIL', 'BROWSER_A_PASSWORD', 'BROWSER_B_EMAIL', 'BROWSER_B_PASSWORD']
  if (required.some((key) => !env[key])) throw new Error('Missing browser acceptance environment variables')
  let frontend, api
  try { frontend = new URL(env.BROWSER_FRONTEND_URL); api = new URL(env.BROWSER_API_URL) }
  catch { throw new Error('Invalid acceptance URL') }
  for (const url of [frontend, api]) {
    if (!['http:', 'https:'].includes(url.protocol) || url.username || url.password || url.search || url.hash) throw new Error('Invalid acceptance URL')
  }
  if (frontend.pathname !== '/' || (api.protocol !== 'https:' && !['127.0.0.1', 'localhost'].includes(api.hostname))) throw new Error('Frontend must be an origin; external API must use HTTPS')
  if (!/^[a-f0-9]{40}$/i.test(env.BROWSER_DEPLOYED_SHA)) throw new Error('BROWSER_DEPLOYED_SHA must be the full owner-reported backend SHA')
  if (!/^[a-f0-9]{40}$/i.test(env.BROWSER_FRONTEND_SHA)) throw new Error('BROWSER_FRONTEND_SHA must be the full owner-reported frontend source SHA')
  if (env.BROWSER_A_EMAIL.trim().toLowerCase() === env.BROWSER_B_EMAIL.trim().toLowerCase()) throw new Error('Two distinct accounts required')
  return { frontend: frontend.origin, api: api.href.replace(/\/$/, ''), apiOrigin: api.origin,
    sha: env.BROWSER_DEPLOYED_SHA, frontendSha: env.BROWSER_FRONTEND_SHA, accounts: { A: { email: env.BROWSER_A_EMAIL, password: env.BROWSER_A_PASSWORD },
      B: { email: env.BROWSER_B_EMAIL, password: env.BROWSER_B_PASSWORD } } }
}
