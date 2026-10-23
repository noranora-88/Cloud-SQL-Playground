import { confirmModal } from '../lib/confirm.js'
import { sampleSql } from '../lib/sample-sql.js'
import { tableKey, relationshipKey } from '../lib/graph.js'
import { getTableGroupKey, groupTables } from '../lib/schema-group.js'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import MonacoEditor from '@monaco-editor/react'
import monaco, { syncEditorTextStyles } from '../lib/monaco.js'
import { api, auth, USE_MOCK, displayError } from '../lib/api.js'
import { expireMockSession } from '../lib/mock.js'
import { downloadCsv } from '../lib/csv.js'
import { downloadSql, downloadResultJson } from '../lib/exports.js'
import { readDraft, writeDraft, removeDraft } from '../lib/draft.js'
import { formatCountdown, isIdleWarning, remainingSeconds } from '../lib/session.js'
import { resultCount, resultSummary, statementOutcome, truncationNote } from '../lib/result.js'
import { requiresSqlReview } from '../lib/sql-review.js'
import { useExpiryPrompt } from '../lib/use-expiry-prompt.js'
import SchemaGraph from '../components/SchemaGraph.jsx'
import Icon from '../components/Icon.jsx'
import ExercisePanel from '../components/ExercisePanel.jsx'
import ExerciseVerdict from '../components/ExerciseVerdict.jsx'
import { judge, getExpectedForExercise } from '../lib/judge.js'
import { datasetName, datasetSummary, doneKey, exercisesOf, markStorage, needsConfirm, personalDatasetNames, readDone, toggleDone } from '../lib/exercises.js'

const DEFAULT_SQL = 'SELECT * FROM students LIMIT 5;'
function useCountdown(session) {
  const [left, setLeft] = useState(null)
  useEffect(() => {
    if (!session) { setLeft(null); return }
    const initial = remainingSeconds(session)
    const started = performance.now()
    const tick = () => setLeft(Math.max(0, Math.ceil(initial - (performance.now() - started) / 1000)))
    tick()
    const id = setInterval(tick, 1000)
    return () => clearInterval(id)
  }, [session])
  return left
}

export default function Editor() {
  const location = useLocation()
  const navigate = useNavigate()
  const userId = auth.userId
  const draftKey = `sqlpg_draft_${userId ?? 'unknown'}`
  const [session, setSession] = useState(null)
  const [datasets, setDatasets] = useState([])
  const [datasetsError, setDatasetsError] = useState('')
  const [datasetId, setDatasetId] = useState('')
  const [meta, setMeta] = useState(null)
  const [sql, setSql] = useState(() => readDraft(draftKey) ?? DEFAULT_SQL)
  const recoveryKey = `${draftKey}_history_backup`
  const [recoverySql, setRecoverySql] = useState(() => readDraft(recoveryKey))
  const [recoverySaved, setRecoverySaved] = useState(true)
  const historyApplied = useRef(null)
  const [explain, setExplain] = useState(false)
  const [result, setResult] = useState(null)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [draftSaved, setDraftSaved] = useState(true)
  const [shareUrl, setShareUrl] = useState('')
  const [busy, setBusy] = useState(true)
  const [panelTab, setPanelTab] = useState('schema')
  const [editorExpanded, setEditorExpanded] = useState(false)
  const [erExpanded, setErExpanded] = useState(false)
  const [showCountdown, setShowCountdown] = useState(true)
  const erTogglePending = useRef(false)
  // SQL brought from History counts as run only when History says it ran with success.
  const [lastRunSql, setLastRunSql] = useState(() => (location.state?.ran ? location.state.sql : ''))
  const epoch = useRef(0)
  const runRef = useRef(null)
  const editorRef = useRef(null)
  const queryPanelRef = useRef(null)
  const dataPanelRef = useRef(null)
  useEffect(() => {
    if (!erTogglePending.current) return
    erTogglePending.current = false
    dataPanelRef.current?.querySelector('.er-expand')?.scrollIntoView({ block: 'nearest', behavior: 'instant' })
  }, [erExpanded])
  const insertedRef = useRef('')
  const activeRef = useRef(null)
  const [done, setDone] = useState(() => readDone(markStorage(), userId))
  const [activeId, setActiveId] = useState(null)
  const [assessment, setAssessment] = useState(null)
  const [selectedTable, setSelectedTable] = useState(null)
  const [explorerOpen, setExplorerOpen] = useState(false)
  const [openGroups, setOpenGroups] = useState({})
  const tableRefs = useRef({})
  const tableGroups = useMemo(() => groupTables(meta?.tables ?? [], meta?.schema), [meta?.tables, meta?.schema])
  const isGroupOpen = (gKey) => {
    if (openGroups[gKey] !== undefined) return openGroups[gKey]
    const hasUserGroup = tableGroups.some((g) => g.isUser)
    return hasUserGroup ? gKey === 'user' : false
  }
  const toggleGroup = (gKey) => {
    setOpenGroups((prev) => ({ ...prev, [gKey]: !isGroupOpen(gKey) }))
  }
  const [reveal, setReveal] = useState(0)
  const left = useCountdown(session)
  const warning = isIdleWarning(session, left)

  // Persist recovery separately, before autosaving the working SQL. Keep the first draft until restored.
  useEffect(() => {
    setRecoverySaved(recoverySql === null ? removeDraft(recoveryKey) : writeDraft(recoveryKey, recoverySql))
  }, [recoveryKey, recoverySql])
  useEffect(() => { setDraftSaved(writeDraft(draftKey, sql)) }, [draftKey, sql])
  // Another tab of this browser can change the marks of this account: follow it.
  useEffect(() => {
    setDone(readDone(markStorage(), userId))
    const follow = (event) => { if (event.key === doneKey(userId)) setDone(readDone(markStorage(), userId)) }
    window.addEventListener('storage', follow)
    return () => window.removeEventListener('storage', follow)
  }, [userId])
  // The exercise list is far below the editor. After an exercise is started or a solution is inserted, focus the
  // editor for Ctrl+Enter and bring it into view, together with the exercise above it when both fit on screen.
  useEffect(() => {
    if (!reveal) return
    editorRef.current?.focus()
    const card = activeRef.current
    const panel = queryPanelRef.current
    const both = card && panel && panel.getBoundingClientRect().bottom - card.getBoundingClientRect().top <= window.innerHeight
    const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches
    ;(both ? card : panel)?.scrollIntoView({ block: both ? 'start' : 'nearest', behavior: reduceMotion ? 'auto' : 'smooth' })
  }, [reveal])
  // Reveal an off-screen result without moving the keyboard focus away from SQL.
  useEffect(() => {
    if (!result || !dataPanelRef.current) return
    const panel = dataPanelRef.current
    const bounds = panel.getBoundingClientRect()
    if (bounds.top < 0 || bounds.top + Math.min(bounds.height, 200) > window.innerHeight) {
      panel.scrollIntoView({ block: 'nearest', behavior: 'instant' })
    }
  }, [result])
  useEffect(() => {
    if (location.state?.sql !== undefined && historyApplied.current !== location.key) {
      historyApplied.current = location.key
      if (sql !== location.state.sql && recoverySql === null) setRecoverySql(sql)
      setSql(location.state.sql)
      setLastRunSql(location.state.ran ? location.state.sql : '')
      setNotice('นำ SQL จากประวัติมาแล้ว กดรันเมื่อพร้อม')
      // Consume this handoff so reload/Back cannot silently replay it over later edits.
      navigate({ pathname: location.pathname, search: location.search, hash: location.hash }, { replace: true, state: null })
    }
  }, [location, navigate, sql, recoverySql])

  const clearPlayground = useCallback((message) => {
    epoch.current += 1
    setSession(null)
    setMeta(null)
    setResult(null)
    setAssessment(null)
    setShareUrl('')
    setNotice(message)
  }, [])
  const refreshSession = useCallback(async () => {
    const version = epoch.current
    try {
      const s = await api.getSession()
      if (version === epoch.current) setSession(s)
      return s
    } catch (e) {
      if (e.status === 404) {
        if (version === epoch.current) clearPlayground('Playground หมดอายุหรือถูกลบแล้ว สร้างใหม่เพื่อเริ่มใช้งาน')
        return null
      }
      throw e
    }
  }, [clearPlayground])
  const refreshMeta = useCallback(async () => { setMeta(await api.metadata()) }, [])
  const guard = useCallback(async (fn) => {
    setBusy(true)
    setError('')
    try { return await fn() }
    catch (e) {
      if (e.status === 404 && e.body?.error === 'No active playground found') {
        clearPlayground('Playground หมดอายุหรือถูกลบแล้ว สร้างใหม่เพื่อเริ่มใช้งาน')
      } else {
        setError(displayError(e) || 'ไม่สามารถติดต่อระบบได้ กรุณาลองอีกครั้ง')
        // A handler can fail with 400/500 after scheduled cleanup. Confirm status.
        if (e.status && e.status !== 401 && e.status !== 403) await refreshSession().catch(() => {})
      }
    } finally { setBusy(false) }
  }, [clearPlayground, refreshSession])

  const applyDatasets = useCallback((d) => {
    if (d.failed) { setDatasetsError(displayError(d.failed) || 'ไม่ทราบสาเหตุ'); return }
    setDatasetsError('')
    setDatasets(d.list)
    setDatasetId((cur) => d.list.some((x) => x.dataset_id === cur) ? cur : (d.list.find((x) => x.dataset_id === 'school') ?? d.list[0])?.dataset_id ?? '')
  }, [])
  const retryDatasets = async () => {
    setDatasetsError('')
    applyDatasets(await api.datasets().then((r) => ({ list: r.datasets ?? [] }), (e) => ({ failed: e })))
  }

  useEffect(() => {
    let cancelled = false
    const load = async () => {
      try {
        // A failed datasets request must not discard a successful session response.
        const [s, d] = await Promise.all([
          api.getSession().catch((e) => { if (e.status === 404) return null; throw e }),
          api.datasets().then((r) => ({ list: r.datasets ?? [] }), (e) => ({ failed: e })),
        ])
        if (cancelled) return
        setSession(s)
        applyDatasets(d)
        if (s) {
          const metadata = await api.metadata()
          if (!cancelled) setMeta(metadata)
        }
      } catch (e) { if (!cancelled) setError(displayError(e)) }
      finally { if (!cancelled) setBusy(false) }
    }
    load()
    return () => { cancelled = true }
  }, [])

  // GET /session does not refresh idle activity. Never delete based on the clock.
  useEffect(() => {
    if (!session || busy) return
    const id = setInterval(() => refreshSession().catch((e) => setError(displayError(e))), 15000)
    return () => clearInterval(id)
  }, [Boolean(session), busy, refreshSession])
  useEffect(() => {
    if (left === 0) refreshSession().catch((e) => setError(displayError(e)))
  }, [left, refreshSession])

  const startSession = () => guard(async () => {
    epoch.current += 1
    const s = await api.createSession()
    setSession(s)
    setNotice('สร้าง Playground แล้ว เลือกชุดข้อมูลและกดนำเข้า')
    await refreshMeta()
  })
  const loadDataset = (reset) => guard(async () => {
    if (reset && !await confirmModal({
      title: 'รีเซ็ตตารางส่วนตัว',
      message: `การรีเซ็ตจะลบตารางส่วนตัวทั้งหมด แล้วนำเข้าชุด ${datasetName(datasets.find((d) => d.dataset_id === datasetId))} ยืนยันหรือไม่?`,
      confirmText: 'รีเซ็ตและนำเข้า',
      danger: true,
    })) return
    const target = datasets.find((d) => d.dataset_id === datasetId)
    const replacing = meta?.tables?.some((t) => !t.read_only && (target?.tables ?? []).includes(t.table_name ?? t.name))
    if (!reset && replacing && !await confirmModal({
      title: 'แทนที่ชุดข้อมูล',
      message: `นำเข้าชุด ${datasetName(target)} จะลบและแทนตารางส่วนตัวของชุดนี้ ข้อมูลที่แก้ไว้จะหาย ยืนยันนำเข้าหรือไม่?`,
      confirmText: 'นำเข้าและแทนที่',
      danger: true,
    })) return
    const r = await (reset ? api.resetDataset(datasetId) : api.importDataset(datasetId))
    setResult(null)
    setAssessment(null)
    setPanelTab('schema')
    setShareUrl('')
    const counts = Object.entries(r.rows_imported ?? {}).map(([t, n]) => `${t}: ${n}`).join(', ')
    setNotice(`${reset ? 'รีเซ็ตพื้นที่ส่วนตัวและนำเข้า' : 'นำเข้า'}ชุด ${datasetName(datasets.find((d) => d.dataset_id === datasetId))} แล้ว${counts ? ` (${counts})` : ''}`)
    const s = await refreshSession()
    if (s) await refreshMeta()
  })
  const extendSession = () => guard(async () => {
    const renewed = await api.createSession()
    setSession(renewed)
    setNotice(renewed.created_at === session.created_at
      ? 'ต่อเวลา Playground แล้ว ตารางและร่าง SQL ยังอยู่'
      : 'Playground เดิมถูกลบไปแล้ว สร้างพื้นที่ว่างใหม่ให้แล้ว นำเข้าชุดข้อมูลก่อนรัน SQL')
    if (renewed.created_at !== session.created_at) { setResult(null); await refreshMeta() }
  })
  const run = async () => {
    if (busy || !session || !sql.trim()) return
    if (requiresSqlReview(sql) && !await confirmModal({
      title: 'ยืนยันการรัน SQL',
      message: 'คำสั่งนี้อาจเปลี่ยนหรือลบข้อมูล หรือมีการเรียกฟังก์ชัน ตรวจคำสั่ง SQL ใน Editor แล้ว ยืนยันรันทันทีหรือไม่?',
      confirmText: 'ยืนยันรัน SQL',
      cancelText: 'กลับไปแก้ไข',
      danger: true,
    })) return
    return guard(async () => {
      setNotice('')
      setResult(null)
      setAssessment(null)
      const expected = getExpectedForExercise(activeId, { mock: USE_MOCK })
      let r
      try {
        r = await api.execute(sql, explain)
      } catch (e) {
        if (expected) setAssessment({ exerciseId: activeId, datasetId, sql,
          verdict: judge({ status: 'error', error: e.message }, expected) })
        setPanelTab('results')
        throw e
      }
      if (expected) setAssessment({ exerciseId: activeId, datasetId, sql, verdict: judge(r, expected) })
      // Only a statement that ran: a failed attempt is still work the user may want to keep.
      setLastRunSql(sql)
      setResult(r)
      setNotice(`รัน SQL สำเร็จ · ${resultSummary(r)}`)
      setPanelTab('results')
      const s = await refreshSession()
      if (s) await refreshMeta()
    })
  }
  runRef.current = run
  const exportFile = (download) => {
    try { download() } catch { setError('สร้างไฟล์ดาวน์โหลดไม่ได้ ลองอีกครั้ง หรือคัดลอก SQL ที่ต้องการเก็บ') }
  }
  const share = () => guard(async () => {
    const r = await api.share({ sql, dataset_id: datasetId, title: 'My query' })
    setShareUrl(`${window.location.origin}/share/${encodeURIComponent(r.share_id)}`)
    setNotice('สร้างลิงก์แชร์แล้ว ผู้ที่มีลิงก์สามารถอ่าน SQL ที่แชร์ได้')
    await refreshSession()
  })
  const copyShare = () => guard(async () => {
    if (!navigator.clipboard) { setNotice('เลือกและคัดลอกลิงก์ด้านล่างได้เลย'); return }
    await navigator.clipboard.writeText(shareUrl)
    setNotice('คัดลอกลิงก์แชร์แล้ว')
  })
  const endSession = () => guard(async () => {
    if (!await confirmModal({
      title: 'ลบ Playground',
      message: 'ลบ Playground นี้และตารางส่วนตัวทั้งหมดทันทีหรือไม่? ข้อมูลทั้งหมดที่สร้างไว้จะถูกล้าง',
      confirmText: 'ลบ Playground',
      danger: true,
    })) return
    epoch.current += 1
    const r = await api.deleteSession()
    const failed = (r.actions ?? []).filter((a) => /_err:/.test(a))
    if (failed.length) throw new Error(`ลบไม่สมบูรณ์: ${failed.join('; ')}`)
    clearPlayground('ลบ Playground แล้ว สร้างใหม่ได้เมื่อต้องการ')
  })
  const rehearseExpiry = () => guard(async () => {
    expireMockSession(auth.token)
    await refreshSession()
  })
  const selectedDataset = datasets.find((d) => d.dataset_id === datasetId)
  const presentDatasets = personalDatasetNames(datasets, meta)
  const exercises = exercisesOf(selectedDataset)
  const exerciseCount = exercises.length
  // The exercise being worked on is shown above the editor, so it stays in view while the lower panel shows the result.
  const activeExercise = exercises.find((exercise) => exercise.id === activeId) ?? null
  const toggleExercise = (id) => setDone(toggleDone(markStorage(), userId, id, done))
  const startExercise = (exercise) => {
    setActiveId(exercise.id)
    setNotice(`เลือกโจทย์ “${exercise.title}” แล้ว โจทย์อยู่เหนือ editor`)
    setReveal((count) => count + 1)
  }
  const handleSelectTable = (tableId) => {
    setSelectedTable((prev) => {
      const next = prev === tableId ? null : tableId
      if (next) {
        setExplorerOpen(true)
        const target = meta?.tables?.find((t) => tableKey(t, meta.schema) === next)
        if (target) {
          const gKey = getTableGroupKey(target, meta.schema)
          setOpenGroups((prevGroups) => ({ ...prevGroups, [gKey]: true }))
        }
      }
      return next
    })
    if (erExpanded) setErExpanded(false)
    setTimeout(() => {
      const el = tableRefs.current[tableId]
      if (el) {
        let parent = el.parentElement
        while (parent) {
          if (parent.tagName === 'DETAILS' && !parent.open) {
            parent.open = true
          }
          parent = parent.parentElement
        }
        el.open = true
        el.scrollIntoView({ block: 'nearest', behavior: 'smooth' })
      }
    }, 50)
  }
  const copyInspectorName = async (text, label) => {
    try {
      await navigator.clipboard.writeText(text)
      setNotice(`คัดลอก ${label} "${text}" แล้ว สามารถกด Ctrl/⌘ + V เพื่อวางใน Editor`)
    } catch {
      setNotice(`ชื่อ ${label}: ${text}`)
    }
  }
  const insertSample = async (table) => {
    const next = sampleSql(table)
    if (sql === next) {
      setNotice('เลือกตัวอย่างเดิม จึงไม่ได้แทน SQL ซ้ำ')
      setReveal((count) => count + 1)
      return
    }
    if (needsConfirm(sql, lastRunSql, DEFAULT_SQL, insertedRef.current)
      && !await confirmModal({
        title: 'แทนที่คำสั่ง SQL',
        message: 'แทนที่ SQL ใน Editor ด้วยตัวอย่างตารางนี้หรือไม่? SQL ที่ยังไม่ได้รันสำเร็จจะถูกแทนที่',
        confirmText: 'แทนที่คำสั่ง',
      })) return
    editorRef.current?.focus()
    // Separate the replacement from the last typing; the controlled editor closes its other undo boundary.
    editorRef.current?.pushUndoStop()
    insertedRef.current = next
    setSql(next)
    setNotice('ใส่ตัวอย่างลง editor แล้ว กดรันเมื่อพร้อม กด Ctrl/⌘ + Z ใน editor เพื่อย้อนกลับ')
    setReveal((count) => count + 1)
  }
  const restoreHistoryDraft = () => {
    editorRef.current?.pushUndoStop()
    setSql(recoverySql)
    setRecoverySql(null)
    setLastRunSql('')
    setNotice('คืนร่างก่อนใช้ประวัติแล้ว ยังไม่รัน SQL กด Ctrl/⌘ + Z ใน editor เพื่อย้อนกลับ')
    setReveal((count) => count + 1)
  }
  const insertSolution = async (exercise) => {
    if (needsConfirm(sql, lastRunSql, DEFAULT_SQL, insertedRef.current)
      && !await confirmModal({
        title: 'แทนที่คำสั่ง SQL',
        message: 'แทนที่ SQL ใน Editor ด้วยเฉลยข้อนี้หรือไม่? SQL ที่ยังไม่ได้รันสำเร็จจะถูกแทนที่',
        confirmText: 'ใส่เฉลย',
      })) return
    editorRef.current?.focus()
    insertedRef.current = exercise.solution
    // Close the undo group of the last typing first: otherwise one Ctrl+Z undoes the replacement and the last typed word.
    editorRef.current?.pushUndoStop()
    setSql(exercise.solution)
    setActiveId(exercise.id)
    const undo = 'กด Ctrl/⌘ + Z ใน editor เพื่อย้อนกลับ'
    setNotice(session ? `ใส่เฉลยลง editor แล้ว กดรันเมื่อพร้อม ${undo}` : `ใส่เฉลยลง editor แล้ว สร้าง Playground และนำเข้าชุดข้อมูลก่อนรัน ${undo}`)
    setReveal((count) => count + 1)
  }

  useExpiryPrompt({ kind: 'playground', userId, expiresAt: session?.expires_at,
    active: Boolean(session) && warning && left > 0 && !busy, onContinue: extendSession })

  return (
    <main id="main-content" className={`editor${erExpanded && panelTab === 'schema' ? ' is-er-expanded' : ''}`} tabIndex={-1}>
      <aside id="playground-settings" className="sidebar">
        <h2>Playground</h2>
        {session ? <div className={`session-card ${warning ? 'idle-warning' : ''}`}>
          <div className="session-card-header">
            <span className="schema-name" title={session.schema_name}>
              <Icon name="database" size={13} />
              <span>{session.schema_name}</span>
            </span>
            <span className="session-status-badge">● พร้อมใช้งาน</span>
          </div>
          <div className="session-timer-panel">
            <div className="session-time">
              <span className="small muted">หมดอายุเมื่อไม่ใช้งาน</span>
              <span className="countdown" role="timer" aria-live="off" aria-label="เวลาที่เหลือก่อน Playground หมดอายุ">
                {showCountdown ? formatCountdown(left) : '••:••'}
              </span>
            </div>
            <button
              type="button"
              className="link small session-toggle-btn"
              aria-pressed={!showCountdown}
              onClick={() => setShowCountdown((shown) => !shown)}
            >
              <Icon name={showCountdown ? 'eyeOff' : 'eye'} size={13} />
              <span>{showCountdown ? 'ซ่อนเวลานับถอยหลัง' : 'แสดงเวลานับถอยหลัง'}</span>
            </button>
            {!showCountdown && <p className="small muted" style={{ margin: 0, fontSize: '11px' }}>ซ่อนตัวเลขแล้ว ระบบยังนับเวลา idle ปกติ</p>}
          </div>
          {warning && <div className="session-warning-box">
            <p role="status" className="small" style={{ margin: '0 0 8px' }}>{left === 0
              ? 'ครบเวลา idle แล้ว กำลังรอระบบตรวจและลบ Playground'
              : 'ใกล้หมดเวลา กดต่อเวลา Playground เพื่อเก็บตารางไว้ หรือ Export CSV เพื่อเก็บผลลัพธ์'}</p>
            {left > 0 && <button style={{ width: '100%', justifyContent: 'center' }} onClick={extendSession} disabled={busy}>ต่อเวลา Playground</button>}
          </div>}
          <button className="danger" onClick={endSession} disabled={busy}>
            <Icon name="logout" size={13} />
            <span>ลบ Playground</span>
          </button>
        </div> : <div className="session-card">
          <p className="small muted" style={{ margin: 0 }}>ยังไม่มี Playground</p>
          <button className="primary" onClick={startSession} disabled={busy} style={{ width: '100%', justifyContent: 'center' }}>
            <Icon name="play" size={14} />
            <span>สร้าง Playground</span>
          </button>
        </div>}
        <h2>ชุดข้อมูลและตาราง</h2>
        <label className="small" htmlFor="dataset">เลือกชุดข้อมูล</label>
        {datasetsError && <div className="error message" role="alert">
          <p className="small" style={{ margin: 0 }}>โหลดรายการชุดข้อมูลไม่ได้ ({datasetsError})</p>
          <button onClick={retryDatasets} disabled={busy}>ลองอีกครั้ง</button>
        </div>}
        <select id="dataset" aria-describedby="dataset-selection-help dataset-current" value={datasetId} disabled={!datasets.length} onChange={(e) => setDatasetId(e.target.value)}>
          {datasets.map((d) => <option key={d.dataset_id} value={d.dataset_id}>{datasetName(d)}</option>)}
        </select>
        {datasetSummary(selectedDataset) && <p className="small muted dataset-summary">{datasetSummary(selectedDataset)}</p>}
        <p id="dataset-selection-help" className="small muted">เลือกเพื่อดูโจทย์และเตรียมนำเข้า ตารางที่มีอยู่ยังไม่เปลี่ยน</p>
        <p id="dataset-current" className="small">{!session ? 'ยังไม่มีพื้นที่ส่วนตัว' : !meta ? 'กำลังอ่านรายการตาราง…' : presentDatasets.length
          ? `ตารางส่วนตัวครบชุด: ${presentDatasets.join(', ')}`
          : `ตารางส่วนตัวที่พบ: ${(meta.tables ?? []).filter((table) => table && !table.read_only).length} ตาราง`}</p>
        <div className="row">
          <button aria-describedby="import-impact" onClick={() => loadDataset(false)} disabled={busy || !session || !datasetId}>นำเข้า</button>
          <button aria-describedby="reset-impact" onClick={() => loadDataset(true)} disabled={busy || !session || !datasetId} className="danger">รีเซ็ต</button>
        </div>
        <p className="small muted"><span id="import-impact">นำเข้า: แทนตารางและข้อมูลของชุดที่เลือก</span><br /><span id="reset-impact">รีเซ็ต: ลบตารางส่วนตัวทั้งหมด แล้วนำเข้าชุดที่เลือก</span></p>
        <details><summary>ผลของนำเข้าและรีเซ็ต</summary><p className="small muted">ตารางที่ถูกแทนหรือลบจะทำให้ view ที่อ้างตารางนั้นถูกลบด้วย</p></details>
        <details className="table-explorer" open={window.matchMedia('(min-width: 601px)').matches || explorerOpen} onToggle={(e) => setExplorerOpen(e.currentTarget.open)}>
        <summary>ตารางที่ใช้งานได้ ({meta?.tables?.length ?? 0})</summary>
        {!meta?.tables?.length && <p className="muted small">ยังไม่มีตาราง เลือกชุดข้อมูลแล้วกดนำเข้า</p>}
        <p id="sample-sql-help" className="muted small">ตัวอย่างจะแทนที่ SQL ใน Editor · กด "คัดลอก" เพื่อนำชื่อไปพิมพ์ต่อ</p>
        {(() => {
          const renderTableDetails = (t) => {
            const key = tableKey(t, meta.schema)
            const isSelected = selectedTable === key
            const outgoingFks = (meta?.relationships ?? []).filter((r) => relationshipKey(r, 'from', meta) === key)
            return (
              <details
                key={key}
                ref={(el) => {
                  if (el) tableRefs.current[key] = el
                  else delete tableRefs.current[key]
                }}
                open
                style={isSelected ? {
                  borderLeft: '3px solid var(--accent, #2563eb)',
                  background: '#eff6ff',
                  borderRadius: '6px',
                  padding: '4px 6px',
                  margin: '4px 0',
                } : undefined}
              >
                <summary style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
                  <span>
                    <Icon name="table" size={16} />
                    <strong>{t.name}</strong>
                    {t.read_only && <span className="muted small"> — ตัวอย่างกลาง · อ่านอย่างเดียว</span>}
                    {isSelected && <span className="small" style={{ color: 'var(--accent, #2563eb)', marginLeft: '6px' }}>● เลือกจาก ER</span>}
                  </span>
                  <button
                    type="button"
                    className="link small"
                    title={`คัดลอกชื่อตาราง ${t.name}`}
                    onClick={(e) => { e.stopPropagation(); copyInspectorName(t.name, 'ตาราง') }}
                    style={{ fontSize: '11.5px', textDecoration: 'none' }}
                  >
                    คัดลอกชื่อ
                  </button>
                </summary>
                <div style={{ display: 'flex', alignItems: 'center', gap: '8px', margin: '4px 0' }}>
                  <button className="link small" aria-describedby="sample-sql-help" disabled={busy} onClick={() => insertSample(t)}>ใส่ตัวอย่าง SQL</button>
                </div>
                <ul>
                  {t.columns.map((c) => {
                    const fk = outgoingFks.find((r) => r.from_column === c.name)
                    return (
                      <li key={c.name} style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: '8px' }}>
                        <span>
                          {c.is_primary_key && <span title="Primary key"><Icon name="key" size={13} /><span className="sr-only">Primary key: </span></span>}
                          <code>{c.name}</code> <span className="muted small">{c.type}</span>
                          {fk && <span className="muted small" title={`Foreign key to ${fk.to_table}.${fk.to_column}`} style={{ color: 'var(--accent, #2563eb)', fontWeight: 500 }}>{isSelected ? ` → ${fk.to_table}(${fk.to_column})` : ' (FK)'}</span>}
                        </span>
                        <button
                          type="button"
                          className="link small"
                          title={`คัดลอกชื่อคอลัมน์ ${c.name}`}
                          onClick={() => copyInspectorName(c.name, 'คอลัมน์')}
                          style={{ fontSize: '11px', textDecoration: 'none', color: 'var(--muted)' }}
                        >
                          คัดลอก
                        </button>
                      </li>
                    )
                  })}
                </ul>
              </details>
            )
          }

          if (tableGroups.length <= 1) {
            return (meta?.tables ?? []).map(renderTableDetails)
          }

          return tableGroups.map((g) => {
            const isOpen = isGroupOpen(g.key)
            return (
              <div
                key={g.key}
                className="schema-dataset-group"
                style={{
                  margin: '8px 0',
                  border: '1px solid var(--line, #e2e8f0)',
                  borderRadius: '8px',
                  background: g.isUser ? '#f8fafc' : '#ffffff',
                  overflow: 'hidden',
                }}
              >
                <button
                  type="button"
                  className="link"
                  aria-expanded={isOpen}
                  onClick={() => toggleGroup(g.key)}
                  style={{
                    width: '100%',
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'space-between',
                    padding: '7px 10px',
                    background: isOpen ? (g.isUser ? '#f1f5f9' : '#f8fafc') : 'transparent',
                    borderBottom: isOpen ? '1px solid var(--line, #e2e8f0)' : 'none',
                    cursor: 'pointer',
                    textAlign: 'left',
                    fontWeight: 600,
                    fontSize: '12.5px',
                    color: 'var(--text, #0f172a)',
                    textDecoration: 'none',
                  }}
                >
                  <span style={{ display: 'inline-flex', alignItems: 'center', gap: '6px' }}>
                    <span style={{ fontSize: '10px', color: '#64748b', display: 'inline-block', transform: isOpen ? 'rotate(90deg)' : 'none', transition: 'transform 0.15s' }}>▶</span>
                    <span>{g.title}</span>
                  </span>
                  <span className="muted small" style={{ fontWeight: 500, fontSize: '11px', background: '#e2e8f0', padding: '1px 6px', borderRadius: '10px' }}>{g.tables.length}</span>
                </button>
                {isOpen && (
                  <div style={{ padding: '4px 6px' }}>
                    {g.tables.map(renderTableDetails)}
                  </div>
                )}
              </div>
            )
          })
        })()}
        </details>
        {USE_MOCK && <details className="mock-tools">
          <summary>ซ้อมกรณีหมดอายุด้วย mock</summary>
          <p className="small muted">จำลองเฉพาะหน้าเว็บ ไม่ใช่ผลทดสอบ cleanup บน AWS</p>
          <button className="secondary" onClick={rehearseExpiry} disabled={busy || !session}>จำลอง Playground หมดอายุ</button>
        </details>}
      </aside>

      <section className="main" aria-label="SQL workspace">
        <div className="workspace-heading"><div><h1>SQL Editor</h1><p className="muted">เขียน query ทดลองกับข้อมูล แล้วดูผลลัพธ์</p></div><span className="shortcut"><kbd>Ctrl / ⌘</kbd><kbd>Enter</kbd></span></div>
        {!session && !busy && <p className="empty-state">เริ่มจากสร้าง Playground แล้วนำเข้าชุดข้อมูลเพื่อทดลอง SQL</p>}
        {activeExercise && <section className="active-exercise" ref={activeRef} aria-label="โจทย์ที่กำลังทำ">
          <div className="exercise-head" style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: '12px' }}>
            <h2 style={{ margin: 0, fontSize: '15px', fontWeight: 600 }}>{activeExercise.title}</h2>
            <span className="active-tools" style={{ display: 'flex', alignItems: 'center', gap: '14px' }}>
              <label className="inline small" style={{ margin: 0, cursor: 'pointer', display: 'inline-flex', alignItems: 'center', gap: '6px' }}><input type="checkbox" checked={done.has(activeExercise.id)} aria-label={`ทำแล้ว: ${activeExercise.title}`}
                onChange={() => toggleExercise(activeExercise.id)} /> ทำแล้ว</label>
              <button className="link small" style={{ padding: '2px 6px' }} onClick={() => { setActiveId(null); editorRef.current?.focus() }}>ปิดโจทย์</button>
            </span>
          </div>
          <p style={{ margin: '8px 0 0', fontSize: '13.5px', color: 'var(--text)', lineHeight: 1.5 }}>{activeExercise.prompt}</p>
          {activeExercise.hint && <details style={{ marginTop: '10px' }}>
            <summary style={{ cursor: 'pointer', color: 'var(--accent)', fontWeight: 500, fontSize: '13px' }}>ดูคำใบ้</summary>
            <p className="small" style={{ margin: '6px 0 0 12px', padding: '6px 10px', background: 'var(--surface-subtle)', borderRadius: '6px', borderLeft: '3px solid var(--accent)', color: 'var(--text)' }}>{activeExercise.hint}</p>
          </details>}
        </section>}
        <div id="sql-workbench" className="workbench"><div className="query-column">
        <div className={`query-panel ${editorExpanded ? 'is-expanded' : ''}`} ref={queryPanelRef}><div className="query-panel-header"><span><Icon name="code" size={17} />Query.sql</span><div className="query-panel-tools"><span className="small muted">PostgreSQL</span><button className="secondary" aria-expanded={editorExpanded} aria-controls="sql-input-area" onClick={() => setEditorExpanded((expanded) => !expanded)}>{editorExpanded ? 'ย่อพื้นที่ SQL' : 'ขยายพื้นที่ SQL'}</button></div></div><div id="sql-input-area" className="monaco">
          <MonacoEditor height="100%" defaultLanguage="sql" theme="sqlpg-light"
            value={sql} onChange={(v) => setSql(v ?? '')}
            onMount={(editor) => { editorRef.current = editor; syncEditorTextStyles(editor); editor.addCommand(monaco.KeyMod.CtrlCmd | monaco.KeyCode.Enter, () => runRef.current?.()) }}
            options={{ minimap: { enabled: false }, fontSize: 14, scrollBeyondLastLine: false, wordWrap: 'on', wrappingStrategy: 'advanced', automaticLayout: true, editContext: false, ariaLabel: 'SQL editor — ออกจาก editor ด้วย Ctrl+M แล้ว Tab (macOS: Ctrl+Shift+M แล้ว Tab)' }} />
        </div>
        <p className="editor-keyboard-help small muted">ออกจาก editor: <kbd>Ctrl+M</kbd> แล้ว <kbd>Tab</kbd> (macOS: <kbd>Ctrl+Shift+M</kbd> แล้ว <kbd>Tab</kbd>)</p>
        <div className="row toolbar">
          <button onClick={run} disabled={busy || !session || !sql.trim()}><Icon name="play" size={16} />รัน SQL</button>
          <label className="inline"><input type="checkbox" aria-describedby="explain-help" checked={explain} onChange={(e) => setExplain(e.target.checked)} /> Explain</label>
          <button className="secondary" aria-describedby="share-scope" onClick={share} disabled={busy || !session || !sql.trim()}>แชร์ SQL สาธารณะ</button>
          <button className="secondary" aria-describedby="export-scope" title="เก็บคำสั่งใน Editor เป็นไฟล์ .sql ไม่ใช่สำรองฐานข้อมูล" onClick={() => exportFile(() => downloadSql(sql))} disabled={busy || !sql.trim()}>Download SQL</button>
          <button className="secondary" aria-describedby="export-scope" title="เก็บเฉพาะแถวผลลัพธ์ที่แสดง" onClick={() => downloadCsv(result.columns, result.rows)} disabled={busy || !result?.columns?.length}>Export CSV</button>
          <button className="secondary" aria-describedby="export-scope" title="เก็บเฉพาะแถวผลลัพธ์ที่แสดง พร้อมสถานะผลลัพธ์ถูกตัด" onClick={() => exportFile(() => downloadResultJson(result))} disabled={busy || !result?.columns?.length}>Export JSON</button>
          <span id="export-scope" className="sr-only">SQL เก็บคำสั่งใน Editor · CSV/JSON เก็บเฉพาะผลลัพธ์ที่แสดง ไม่ใช่สำรองฐานข้อมูล</span>
          {busy && <span className="muted small" role="status">กำลังดำเนินการ…</span>}
        </div>
        <div className="query-panel-footer">
          <p id="share-scope" className="editor-keyboard-help small muted">แชร์สำเนาข้อความ SQL และชื่อชุดที่เลือก ({datasetName(selectedDataset)}) ใครมีลิงก์อ่านได้โดยไม่ต้องเข้าสู่ระบบ ไม่รวมแถวผลลัพธ์ ตรวจข้อมูลส่วนตัวใน SQL ก่อนแชร์</p>
          <p id="explain-help" className="editor-keyboard-help small muted">Explain แสดงแผนการประมวลผลของ PostgreSQL เมื่อกดรัน SQL</p>
        </div>
        </div>
        {error && <div className="error message" role="alert">ข้อผิดพลาด: {error}</div>}
        <div className={notice ? 'ok message' : 'sr-only'} role="status" aria-live="polite" aria-atomic="true">{notice}</div>
        {recoverySql !== null && <div className="message draft-recovery">
          <p id="draft-recovery-help">เก็บร่างก่อนใช้ประวัติไว้แล้ว ปุ่มคืนร่างจะแทน SQL ใน editor และยังไม่รัน กด Ctrl/⌘ + Z เพื่อย้อนกลับได้</p>
          {!recoverySaved && <p role="status">เก็บร่างไว้ในแท็บไม่ได้ คืนร่างก่อนเปลี่ยนหน้าหรือโหลดใหม่</p>}
          <button className="secondary" aria-describedby="draft-recovery-help" onClick={restoreHistoryDraft}>คืนร่างก่อนใช้ประวัติ</button>
        </div>}
        {!draftSaved && <div className="message" role="status">บันทึก SQL ไว้ในแท็บไม่ได้ SQL ยังอยู่ใน editor แต่จะหายเมื่อโหลดหน้าใหม่</div>}
        {shareUrl && <div className="share-link"><a href={shareUrl} target="_blank" rel="noreferrer">{shareUrl}</a><button className="link" onClick={copyShare} disabled={busy}>คัดลอกลิงก์</button></div>}
        </div><div className="data-panel" ref={dataPanelRef}><div className="data-tabs" role="tablist" aria-label="ข้อมูล Playground" onKeyDown={(event) => {
          const tabs = [...event.currentTarget.querySelectorAll('[role="tab"]')]
          const current = tabs.indexOf(event.target)
          let next
          if (event.key === 'ArrowRight') next = (current + 1) % tabs.length
          if (event.key === 'ArrowLeft') next = (current + tabs.length - 1) % tabs.length
          if (event.key === 'Home') next = 0
          if (event.key === 'End') next = tabs.length - 1
          if (next !== undefined) { event.preventDefault(); tabs[next].focus(); tabs[next].click() }
        }}>
          <button id="results-tab" role="tab" tabIndex={panelTab === 'results' ? 0 : -1} aria-selected={panelTab === 'results'} aria-controls="results-panel" onClick={() => setPanelTab('results')}><Icon name="table" size={17} />ผลลัพธ์{result && resultCount(result) !== null && <span className="tab-count">{resultCount(result)}</span>}</button>
          <button id="schema-tab" role="tab" tabIndex={panelTab === 'schema' ? 0 : -1} aria-selected={panelTab === 'schema'} aria-controls="schema-panel" onClick={() => setPanelTab('schema')}><Icon name="network" size={17} />ER diagram</button>
          <button id="exercises-tab" role="tab" tabIndex={panelTab === 'exercises' ? 0 : -1} aria-selected={panelTab === 'exercises'} aria-controls="exercises-panel" onClick={() => setPanelTab('exercises')}><Icon name="list" size={17} />โจทย์ฝึก{exerciseCount > 0 && <span className="tab-count">{exerciseCount}</span>}</button>
        </div>
        <div id="results-panel" role="tabpanel" aria-labelledby="results-tab" hidden={panelTab !== 'results'}>
        <ExerciseVerdict exerciseId={activeExercise?.id} datasetId={datasetId} sql={sql} mock={USE_MOCK} assessment={assessment} />
        {!result && <div className="results-empty"><Icon name="table" size={30} /><h2>ผลลัพธ์จะอยู่ตรงนี้</h2><p className="muted">กดรัน SQL เพื่อดูข้อมูลและ Export CSV</p></div>}
        {result && <section aria-label="ผลลัพธ์ query">
          <div className="result-heading"><h2>ผลลัพธ์</h2><p className="muted small">{resultSummary(result)}</p></div>
          {result.truncated && <p className="small idle-warning">{truncationNote(result)}</p>}
          {result.columns?.length ? <div className="table-wrap"><table>
            <thead><tr>{result.columns.map((c, index) => <th key={index}>{c}</th>)}</tr></thead>
            <tbody>{result.rows.map((r, i) => <tr key={i}>{r.map((v, j) => <td key={j}>{v === null ? <em>NULL</em> : typeof v === 'object' ? JSON.stringify(v) : String(v)}</td>)}</tr>)}</tbody>
          </table></div> : <p>{statementOutcome(result)}</p>}
          {result.explain && <details><summary>Execution plan</summary><pre className="explain">{JSON.stringify(result.explain, null, 2)}</pre></details>}
        </section>}
        </div><section id="schema-panel" role="tabpanel" aria-labelledby="schema-tab" className="graph-panel" aria-label="แผนภาพฐานข้อมูล" hidden={panelTab !== 'schema'}><div className="er-tools"><button className="secondary er-expand" aria-expanded={erExpanded} aria-controls="sql-workbench playground-settings" onClick={() => { erTogglePending.current = true; setErExpanded((expanded) => !expanded) }}>{erExpanded ? 'ย่อพื้นที่ ER' : 'ขยายพื้นที่ ER'}</button><span className="small muted">{erExpanded ? 'ย่อเพื่อกลับไปยังแผงชุดข้อมูล' : 'ขยายเต็มพื้นที่ทำงานและซ่อนแผงชุดข้อมูลชั่วคราว'}</span></div><SchemaGraph metadata={meta} selectedTable={selectedTable} onSelectTable={handleSelectTable} /></section><section id="exercises-panel" role="tabpanel" aria-labelledby="exercises-tab" className="exercise-panel" hidden={panelTab !== 'exercises'}><ExercisePanel dataset={selectedDataset} metadata={meta} done={done} activeId={activeExercise?.id} mock={USE_MOCK} onToggleDone={toggleExercise} onStart={startExercise} onUse={insertSolution} /></section></div></div>
      </section>
    </main>
  )
}
