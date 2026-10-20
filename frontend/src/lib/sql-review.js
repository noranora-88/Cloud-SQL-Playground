// A conservative UI review step, not SQL parsing or an authorization boundary.
// Only a simple SELECT without calls/subqueries/multiple statements skips review.
// Commands the backend always refuses still go directly to its security error.
export function requiresSqlReview(sql) {
  if (/\b(ALTER\s+SYSTEM|DROP\s+DATABASE|CREATE\s+DATABASE|CREATE\s+ROLE|ALTER\s+ROLE|ALTER\s+USER|DROP\s+ROLE|GRANT\b|REVOKE\b|SET\s+ROLE|RESET\s+ROLE)\b/i.test(sql)) return false
  const plain = sql.trim().replace(/;\s*$/, '')
  return !/^SELECT\b[^();]*$/i.test(plain) || /\b(INTO|UPDATE|DELETE|INSERT|DROP|TRUNCATE|MERGE|ALTER|CREATE|CALL|DO|COPY|EXECUTE)\b/i.test(plain)
}
