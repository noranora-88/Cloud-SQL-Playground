// Drafts are optional: blocked storage or a full quota must not crash the editor.
export function readDraft(key) {
  try { return sessionStorage.getItem(key) } catch { return null }
}

export function writeDraft(key, sql) {
  try {
    sessionStorage.setItem(key, sql)
    return true
  } catch { return false }
}

export function removeDraft(key) {
  try { sessionStorage.removeItem(key); return true } catch { return false }
}
