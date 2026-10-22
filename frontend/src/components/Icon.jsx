const paths = {
  database: 'M20 6c0 2.2-3.6 4-8 4S4 8.2 4 6s3.6-4 8-4 8 1.8 8 4Zm0 0v12c0 2.2-3.6 4-8 4s-8-1.8-8-4V6m0 6c0 2.2 3.6 4 8 4s8-1.8 8-4',
  code: 'm8 7-5 5 5 5m8-10 5 5-5 5m-3-13-2 16',
  history: 'M3 12a9 9 0 1 0 2.6-6.4M3 3v6h6m3-2v5l3 2',
  arrow: 'M5 12h14m-6-6 6 6-6 6',
  play: 'm8 5 11 7-11 7V5Z',
  logout: 'M9 4H4v16h5m5-12 4 4-4 4m-6-4h13',
  table: 'M3 4h18v16H3V4Zm0 6h18M9 10v10',
  key: 'M14 4a6 6 0 1 1-4.5 10L3 20H1v-3l6-6A6 6 0 0 1 14 4Zm2 4h.01',
  network: 'M3 3h6v6H3V3Zm12 12h6v6h-6v-6ZM6 9v9h9m0-15h6v6h-6V3Zm3 6v6',
  chevron: 'm9 5 7 7-7 7',
  list: 'M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01',
  eye: 'M2 12s3-7 10-7 10 7 10 7-3 7-10 7-10-7-10-7Zm10 3a3 3 0 1 0 0-6 3 3 0 0 0 0 6Z',
  eyeOff: 'M9.88 9.88a3 3 0 1 0 4.24 4.24M10.73 5.08A10.43 10.43 0 0 1 12 5c7 0 10 7 10 7a13.16 13.16 0 0 1-1.67 2.68M6.61 6.61A13.526 13.526 0 0 0 2 12s3 7 10 7a9.74 9.74 0 0 0 5.39-1.61M2 2l20 20',
}
export default function Icon({ name, size = 20 }) {
  return <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={paths[name] ?? paths.code} /></svg>
}
