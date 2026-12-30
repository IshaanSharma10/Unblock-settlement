import { useCallback, useEffect, useRef, useState } from 'react'
import { api, rupees } from './api.js'
import Shell from './Shell.jsx'
import { TEXT } from './text.js'

const STEP = { documents_needed: 0, action_needed: 0, with_reviewer: 1, approved: 3, rejected: 2 }

export default function Merchant() {
  const [language, setLanguage] = useState('en')
  const [cases, setCases] = useState(null)
  const [caseId, setCaseId] = useState(null)
  const [view, setView] = useState(null)
  const [error, setError] = useState('')
  const latest = useRef(0) // ignores replies that arrive after the case or language changed
  const t = TEXT[language]

  const loadCases = useCallback(async () => {
    const list = await api('/merchant/cases')
    setCases(list)
    setCaseId((current) => current ?? list[0]?.case_id ?? null)
  }, [])

  const load = useCallback(async () => {
    if (!caseId) return
    const request = ++latest.current
    try {
      const next = await api(`/merchant/cases/${caseId}?language=${language}`)
      if (request === latest.current) setView(next)
    } catch (e) {
      if (request === latest.current) setError(e.message)
    }
  }, [caseId, language])

  useEffect(() => { loadCases().catch((e) => setError(e.message)) }, [loadCases])
  useEffect(() => { document.documentElement.lang = language; load() }, [load, language])
  useEffect(() => {
    if (view?.status !== 'with_reviewer') return
    const timer = setInterval(load, 8000) // picks up the reviewer's decision
    return () => clearInterval(timer)
  }, [view?.status, load])

  async function newCase() {
    setError('')
    try {
      const { case_id } = await api('/demo/cases', { method: 'POST' })
      await loadCases()
      setView(null)
      setCaseId(case_id)
    } catch (e) {
      setError(e.message)
    }
  }

  async function act(path, options) {
    setError('')
    const request = ++latest.current
    try {
      const next = await api(`${path}?language=${language}`, { method: 'POST', ...options })
      if (request === latest.current) setView(next)
    } catch (e) {
      setError(e.message)
      load()
    }
  }

  const actions = (
    <>
      <div className="segmented" role="group" aria-label="Language">
        {[['en', 'English'], ['hi', 'हिन्दी']].map(([code, label]) => (
          <button key={code} className={language === code ? 'on' : ''} aria-pressed={language === code}
            onClick={() => setLanguage(code)}>{label}</button>
        ))}
      </div>
      {cases?.length > 0 && (
        <select aria-label={t.case} value={caseId ?? ''}
          onChange={(e) => { setView(null); setError(''); setCaseId(Number(e.target.value)) }}>
          {cases.map((c) => <option key={c.case_id} value={c.case_id}>#{c.case_id} {c.business_name}</option>)}
        </select>
      )}
      <button className="secondary" onClick={newCase}>{t.newCase}</button>
    </>
  )

  const open = view && ['documents_needed', 'action_needed'].includes(view.status)

  return (
    <Shell role={t.role} actions={actions}>
      <main className="narrow">
        {error && <div className="alert danger" role="alert">{error}</div>}
        {!view && (
          <div className="card empty">
            {cases?.length === 0 ? <><p>{t.none}</p><button onClick={newCase}>{t.newCase}</button></> : <p>{t.loading}</p>}
          </div>
        )}
        {view && (
          <>
            <section className="card hero">
              <p className="eyebrow">{view.business_name}</p>
              <h1>{t.title}</h1>
              <p className="label">{t.held}</p>
              <p className="amount">{rupees(view.held_amount_paise)}</p>
              <ol className="steps">
                {t.steps.map((label, i) => (
                  <li key={label} className={i < STEP[view.status] ? 'done' : i === STEP[view.status] ? 'current' : ''}>
                    <span>{i < STEP[view.status] ? '✓' : i + 1}</span>{label}
                  </li>
                ))}
              </ol>
              <div className={`alert status-${view.status}`} role="status">{t.status[view.status]}</div>
            </section>

            {view.reviewer_message && (
              <div className="alert warning"><strong>{t.message}:</strong> {view.reviewer_message}</div>
            )}

            <h2>{t.needed}</h2>
            {view.requirements.map((r) => (
              <Requirement key={`${view.case_id}-${r.id}`} t={t} requirement={r} open={open && r.status !== 'submitted'}
                base={`/merchant/cases/${view.case_id}/requirements/${r.id}`} act={act} />
            ))}
          </>
        )}
      </main>
    </Shell>
  )
}

function Requirement({ t, requirement, open, base, act }) {
  const [file, setFile] = useState(null)
  const [preview, setPreview] = useState('')
  const [busy, setBusy] = useState(false)
  const [over, setOver] = useState(false)

  useEffect(() => {
    if (!file) return setPreview('')
    const url = URL.createObjectURL(file)
    setPreview(url)
    return () => URL.revokeObjectURL(url)
  }, [file])

  async function submit() {
    const body = new FormData()
    body.append('file', file)
    setBusy(true)
    await act(`${base}/documents`, { body })
    setBusy(false)
    setFile(null)
  }

  return (
    <section className="card">
      <div className="row between">
        <h3>{t.doc[requirement.doc_type]}</h3>
        <span className={`chip ${requirement.status}`}>{t.requirement[requirement.status]}</span>
      </div>

      {requirement.messages.map((m) => <div key={m} className="alert danger">{m}</div>)}

      {open && (
        <>
          {busy ? (
            <div className="reading" role="status">
              <span className="spinner" aria-hidden="true" />
              <div><strong>{t.reading}</strong><br /><small>{t.slow}</small></div>
            </div>
          ) : file ? (
            <div className="preview">
              {preview && <img src={preview} alt={file.name} />}
              <div className="row between">
                <span className="muted">{file.name}</span>
                <button className="link" onClick={() => setFile(null)}>{t.remove}</button>
              </div>
            </div>
          ) : (
            <label className={`dropzone ${over ? 'over' : ''}`}
              onDragOver={(e) => { e.preventDefault(); setOver(true) }}
              onDragLeave={() => setOver(false)}
              onDrop={(e) => { e.preventDefault(); setOver(false); setFile(e.dataTransfer.files[0] ?? null) }}>
              <input type="file" accept="image/png" onChange={(e) => setFile(e.target.files[0] ?? null)} />
              <span className="upload-icon" aria-hidden="true">↑</span>
              {t.drop}
            </label>
          )}
          <p className="muted small">{t.samples}</p>
          <div className="row wrap">
            <button onClick={submit} disabled={!file || busy}>{t.submit}</button>
            {requirement.status === 'action_needed' && (
              <button className="secondary" disabled={busy} onClick={() => act(`${base}/send-to-reviewer`)}>
                {t.toReviewer}
              </button>
            )}
          </div>
        </>
      )}
    </section>
  )
}
