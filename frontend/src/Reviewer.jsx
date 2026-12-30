import { useCallback, useEffect, useState } from 'react'
import { api, rupees } from './api.js'
import Shell from './Shell.jsx'

const STATUS = { OPEN: 'Waiting for upload', ACTION_NEEDED: 'With merchant', IN_REVIEW: 'In review', APPROVED: 'Approved', REJECTED: 'Rejected' }
const DOC = { bank_proof: 'Bank proof', trade_licence: 'Trade licence', business_registration: 'Business registration' }
const FIELD = {
  document_type: 'Document type', holder_name: 'Name', owner_name: 'Proprietor', id_number: 'Number', ifsc: 'IFSC',
  bank_name: 'Bank', address: 'Address', issue_date: 'Issued', valid_until: 'Valid until',
  unreadable_fields: 'Unreadable', instruction_quote: 'Instruction quoted', other_text: 'Other text',
}
const when = (iso) => new Date(iso).toLocaleString('en-IN', { dateStyle: 'medium', timeStyle: 'short' })
const tone = (line) => (line.includes('TAMPERING') ? 'danger' : line.includes('All automatic checks passed') ? 'success' : 'warning')

export default function Reviewer() {
  const [session, setSession] = useState(() => JSON.parse(sessionStorage.getItem('reviewer') || 'null'))

  function signIn(next) {
    sessionStorage.setItem('reviewer', JSON.stringify(next))
    setSession(next)
  }

  function signOut() {
    sessionStorage.removeItem('reviewer')
    setSession(null)
  }

  if (!session) return <SignIn onSignIn={signIn} />
  return <Desk session={session} onSignOut={signOut} />
}

function SignIn({ onSignIn }) {
  const [name, setName] = useState('')
  const [token, setToken] = useState('')
  const [error, setError] = useState('')

  async function submit(e) {
    e.preventDefault()
    try {
      await api('/reviewer/queue', { token: token.trim() })
      onSignIn({ name: name.trim(), token: token.trim() })
    } catch (err) {
      setError(err.status === 401 ? 'That access code is not right.' : err.message)
    }
  }

  return (
    <Shell role="Reviewer">
      <main className="narrow">
        <form className="card signin" onSubmit={submit}>
          <h1>Reviewer sign in</h1>
          <label>Your name<input value={name} onChange={(e) => setName(e.target.value)} required autoFocus /></label>
          <label>Access code<input type="password" value={token} onChange={(e) => setToken(e.target.value)} required /></label>
          <p className="muted small">The code is printed in the terminal that runs the demo.</p>
          {error && <div className="alert danger" role="alert">{error}</div>}
          <button disabled={!name.trim() || !token.trim()}>Sign in</button>
        </form>
      </main>
    </Shell>
  )
}

function Desk({ session, onSignOut }) {
  const { name, token } = session
  const [queue, setQueue] = useState([])
  const [all, setAll] = useState(false)
  const [view, setView] = useState(null)
  const [error, setError] = useState('')
  const [done, setDone] = useState('')

  const fail = useCallback((e) => (e.status === 401 ? onSignOut() : setError(e.message)), [onSignOut])

  const loadQueue = useCallback(
    () => api(`/reviewer/queue?include_all=${all}`, { token }).then(setQueue).catch(fail),
    [all, token], // eslint-disable-line react-hooks/exhaustive-deps
  )

  useEffect(() => {
    loadQueue()
    const timer = setInterval(loadQueue, 8000)
    return () => clearInterval(timer)
  }, [loadQueue])

  async function openCase(id) {
    setError('')
    setDone('')
    try {
      setView(await api(`/reviewer/cases/${id}?reviewer=${encodeURIComponent(name)}`, { token }))
    } catch (e) {
      fail(e)
    }
  }

  async function decided(status) {
    await openCase(view.case.id)
    setDone(`Recorded. The case is now ${STATUS[status]}.`)
    loadQueue()
  }

  const actions = (
    <>
      <span className="muted">Signed in as <strong>{name}</strong></span>
      <button className="secondary" onClick={onSignOut}>Sign out</button>
    </>
  )

  return (
    <Shell role="Reviewer" actions={actions}>
      <div className="desk">
        <aside>
          <div className="row between">
            <h2>Queue <span className="count">{queue.length}</span></h2>
            <label className="toggle"><input type="checkbox" checked={all} onChange={(e) => setAll(e.target.checked)} />All cases</label>
          </div>
          {queue.length === 0 && <p className="muted">No cases are waiting.</p>}
          <ul className="queue">
            {queue.map((q) => (
              <li key={q.case_id}>
                <button className={view?.case.id === q.case_id ? 'on' : ''} onClick={() => openCase(q.case_id)}>
                  <span className="row between"><strong>#{q.case_id} {q.business_name}</strong></span>
                  <span className="row between">
                    <span>{rupees(q.held_amount_paise)}</span>
                    <span className={`chip ${q.status}`}>{STATUS[q.status]}</span>
                  </span>
                  {q.flagged && <span className="chip flagged">Flagged</span>}
                </button>
              </li>
            ))}
          </ul>
        </aside>

        <main>
          {error && <div className="alert danger" role="alert">{error}</div>}
          {!view && <div className="card empty"><p>Choose a case from the queue.</p></div>}
          {view && <Case key={view.case.id} view={view} token={token} name={name} done={done} onDecided={decided} />}
        </main>
      </div>
    </Shell>
  )
}

function Case({ view, token, name, done, onDecided }) {
  const c = view.case
  const documents = view.requirements.flatMap((r) => r.documents.map((d) => ({ ...d, doc_type: r.doc_type })))
  return (
    <>
      <section className="card">
        <div className="row between">
          <h1>Case #{c.id}: {c.business_name}</h1>
          <span className={`chip ${c.status}`}>{STATUS[c.status]}</span>
        </div>
        <dl className="facts">
          <div><dt>Amount held</dt><dd>{rupees(c.held_amount_paise)}</dd></div>
          <div><dt>Owner on record</dt><dd>{c.owner_name || '-'}</dd></div>
          <div><dt>Opened</dt><dd>{when(c.created_at)}</dd></div>
        </dl>
        <h2>Summary</h2>
        {view.summary.map((line, i) => <div key={i} className={`alert ${tone(line)}`}>{line.replace(/^\w+/, (type) => DOC[type] || type)}</div>)}
      </section>

      {documents.filter((d) => d.current).map((d) => (
        <section className="card" key={d.id}>
          <h2>Evidence: {DOC[d.doc_type]} <span className="muted small">uploaded {when(d.uploaded_at)}</span></h2>
          <Evidence document={d} token={token} />
        </section>
      ))}
      {documents.filter((d) => !d.current).map((d) => (
        <details className="card" key={d.id}>
          <summary>Earlier attempt: {DOC[d.doc_type]}, {when(d.uploaded_at)}</summary>
          <Evidence document={d} token={token} />
        </details>
      ))}

      <Decision caseId={c.id} status={c.status} token={token} name={name} done={done} onDecided={onDecided} />

      {view.decisions.length > 0 && (
        <details className="card">
          <summary>Past decisions ({view.decisions.length})</summary>
          <table>
            <thead><tr><th>When</th><th>Reviewer</th><th>Action</th><th>Internal reason</th><th>Message to merchant</th></tr></thead>
            <tbody>{view.decisions.map((d) => (
              <tr key={d.id}><td>{when(d.created_at)}</td><td>{d.reviewer}</td><td>{d.action}</td><td>{d.internal_reason}</td><td>{d.merchant_message || '-'}</td></tr>
            ))}</tbody>
          </table>
        </details>
      )}
      <details className="card">
        <summary>Audit log ({view.audit.length})</summary>
        <table>
          <thead><tr><th>When</th><th>Who</th><th>Action</th><th>Details</th></tr></thead>
          <tbody>{view.audit.map((a, i) => (
            <tr key={i}><td>{when(a.at)}</td><td>{a.actor_type}: {a.actor_id}</td><td>{a.action}</td><td className="details">{a.details_json}</td></tr>
          ))}</tbody>
        </table>
      </details>
    </>
  )
}

function Evidence({ document: d, token }) {
  const [url, setUrl] = useState('')
  const [error, setError] = useState('')

  useEffect(() => {
    let current = ''
    let cancelled = false
    api(`/reviewer/documents/${d.id}/image`, { token })
      .then((blob) => { if (!cancelled) { current = URL.createObjectURL(blob); setUrl(current) } })
      .catch((e) => setError(e.message))
    return () => { cancelled = true; if (current) URL.revokeObjectURL(current) }
  }, [d.id, token])

  const fields = Object.entries(d.fields || {}).filter(([k, v]) => FIELD[k] && v && v.length !== 0)
  return (
    <div className="evidence">
      <div>{error ? <p className="muted">{error}</p> : url && <img src={url} alt={`Uploaded ${DOC[d.doc_type]}`} />}</div>
      <div>
        <h3>Read from the document <span className="muted small">by the model, may be wrong</span></h3>
        {d.fields ? (
          <table className="fields"><tbody>
            {fields.map(([k, v]) => <tr key={k}><th>{FIELD[k]}</th><td>{Array.isArray(v) ? v.join(', ') : v}</td></tr>)}
          </tbody></table>
        ) : <p className="muted">{d.error || 'Nothing was read.'}</p>}
        <h3>Checks <span className="muted small">by code</span></h3>
        {d.findings.length === 0 && <div className="alert success">All automatic checks passed.</div>}
        {d.findings.map((f, i) => <div key={i} className={`alert ${tone(f.text)}`}>{f.text}</div>)}
        <p className="muted small">Model {d.model} · {d.latency_ms} ms · route {d.route}</p>
      </div>
    </div>
  )
}

function Decision({ caseId, status, token, name, done, onDecided }) {
  const [reason, setReason] = useState('')
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  async function decide(action) {
    setError('')
    setBusy(true)
    try {
      const result = await api(`/reviewer/cases/${caseId}/decision`, {
        method: 'POST', token,
        json: { reviewer: name, action, internal_reason: reason, merchant_message: message },
      })
      setReason('')
      setMessage('')
      await onDecided(result.status)
    } catch (e) {
      setError(e.message)
    }
    setBusy(false)
  }

  return (
    <section className="card">
      <h2>Decision</h2>
      {done && <div className="alert success" role="status">{done}</div>}
      {status !== 'IN_REVIEW' ? <p className="muted">This case is not waiting for a decision.</p> : (
        <>
          <p className="muted small">A decision only records your judgement. No money moves.</p>
          <label>Internal reason <span className="muted">(required, never shown to the merchant)</span>
            <textarea value={reason} onChange={(e) => setReason(e.target.value)} rows={2} />
          </label>
          <label>Message to the merchant <span className="muted">(required for Ask for more, shown exactly as typed; do not mention checks or suspicions)</span>
            <textarea value={message} onChange={(e) => setMessage(e.target.value)} rows={2} />
          </label>
          {error && <div className="alert danger" role="alert">{error}</div>}
          <div className="row wrap">
            <button className="approve" disabled={busy} onClick={() => decide('approve')}>Approve</button>
            <button className="reject" disabled={busy} onClick={() => decide('reject')}>Reject</button>
            <button className="secondary" disabled={busy} onClick={() => decide('ask_more')}>Ask for more</button>
          </div>
        </>
      )}
    </section>
  )
}
