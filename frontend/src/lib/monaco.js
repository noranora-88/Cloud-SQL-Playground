// Bundle the editor and worker locally: mock rehearsals never need a CDN.
import { loader } from '@monaco-editor/react'
import * as monaco from 'monaco-editor/editor/editor.api.js'
import 'monaco-editor/editor/contrib/toggleTabFocusMode/browser/toggleTabFocusMode.js'
import 'monaco-editor/languages/definitions/sql/register.js'
import EditorWorker from 'monaco-editor/editor/editor.worker.js?worker'

self.MonacoEnvironment = { getWorker: () => new EditorWorker() }
// The stock light SQL string/operator colors do not reach4.5:1 on white.
monaco.editor.defineTheme('sqlpg-light', {
  base: 'vs', inherit: true,
  rules: [
    { token: 'string.sql', foreground: 'A31515' },
    { token: 'operator.sql', foreground: '40546A' },
    { token: 'predefined.sql', foreground: '65358A' },
    { token: 'number', foreground: '075E45' },
    { token: 'number.sql', foreground: '075E45' },
    { token: 'comment', foreground: '216B36' },
  ],
  colors: {
    'editor.background': '#FFFFFF', 'editor.foreground': '#19283D',
    'editor.selectionBackground': '#D5E4FF', 'editor.selectionForeground': '#19283D',
    'editor.inactiveSelectionBackground': '#E8EEF7',
    'editor.findMatchBackground': '#FFE7A8', 'editor.findMatchHighlightBackground': '#FFF3DB',
    'editor.lineHighlightBackground': '#F5F7FB',
    'editorLineNumber.foreground': '#596B83', 'editorLineNumber.activeForeground': '#19283D',
    'editorCursor.foreground': '#245BCC', 'focusBorder': '#245BCC',
  },
})
loader.config({ monaco })

// User styles can change spacing without changing the editor's container width.
// Keep Monaco's measured font/wrapping in step with the rendered CSS; otherwise
// its fixed-cell line breaks can clip the final characters at increased spacing.
export function syncEditorTextStyles(editor) {
  let frame = 0
  let previous = ''
  let disposed = false
  const sync = () => {
    frame = 0
    if (disposed) return
    const node = editor.getDomNode()?.querySelector('.view-line, .view-lines')
    if (!node) return
    const css = getComputedStyle(node)
    const key = [css.fontSize, css.lineHeight, css.letterSpacing, css.wordSpacing].join('|')
    if (key === previous) return
    previous = key
    const options = { wrappingStrategy: 'advanced', letterSpacing: parseFloat(css.letterSpacing) || 0 }
    const fontSize = parseFloat(css.fontSize), lineHeight = parseFloat(css.lineHeight)
    if (Number.isFinite(fontSize)) options.fontSize = fontSize
    if (Number.isFinite(lineHeight)) options.lineHeight = lineHeight
    // Word spacing has no standalone option; force DOM-based remeasurement.
    editor.updateOptions({ wrappingStrategy: 'simple' })
    editor.updateOptions(options)
  }
  const schedule = () => { if (!frame && !disposed) frame = requestAnimationFrame(sync) }
  const observer = new MutationObserver(schedule)
  observer.observe(document.head, { childList: true, subtree: true, characterData: true })
  observer.observe(document.documentElement, { attributes: true, attributeFilter: ['style', 'class'] })
  observer.observe(document.body, { attributes: true, attributeFilter: ['style', 'class'] })
  window.addEventListener('resize', schedule)
  document.fonts?.addEventListener('loadingdone', schedule)
  schedule()
  editor.onDidDispose(() => {
    disposed = true
    cancelAnimationFrame(frame)
    observer.disconnect()
    window.removeEventListener('resize', schedule)
    document.fonts?.removeEventListener('loadingdone', schedule)
  })
}

export default monaco
