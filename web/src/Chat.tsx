import { Fragment, useCallback, useEffect, useRef, useState } from 'react'
import { ApiError, chat, getTransactions, getUsage, money, type Citation, type Session, type Txn, type Usage } from './api'
import { investigatePrompt } from './lib'
import { Pill, Risk } from './components/ui/Bits'

type Proposal = { id: string; action: string; txnId: string; reason: string }
type Msg = { id: number; role: 'user' | 'assistant'; text: string; cites: Record<string, Citation>; proposal?: Proposal; note?: string; error?: string }
type Step = { label: string; ms: number }

const PRIMARY = 'gpt-oss-120b'
const STARTERS = ['Why is TXN-1004 on hold?', 'List declined transactions', 'What is the policy for releasing a hold?', 'Which held transactions are riskiest?']
const CITE = /\[([A-Za-z]+-[\w-]+)\]/g

function toolLabel(name: string, a: Record<string, unknown>): string {
  if (name === 'search_docs') return 'Searched policy documents'
  if (name === 'get_transaction') return `Fetched ${String(a.id ?? 'transaction')}`
  if (name === 'list_transactions') return a.status ? `Listed ${String(a.status)} transactions` : 'Listed transactions'
  if (name === 'propose_action') return 'Drafted a proposal for approval'
  return name
}

function Answer({ m, onCite }: { m: Msg; onCite: (c: Citation) => void }) {
  const parts = m.text.replace(/[\u202f\u2009\u00a0]/g, ' ').split(CITE)
  return (
    <p className="answer">
      {parts.map((p, i) => i % 2 === 0 ? <Fragment key={i}>{p}</Fragment>
        : m.cites[p] ? <button key={i} className="cite" onClick={() => onCite(m.cites[p])}>{p}</button>
        : <Fragment key={i}>[{p}]</Fragment>)}
    </p>
  )
}

export function Chat({ session, ask, onProposal, goApprovals }: {
  session: Session; ask: { text: string; n: number } | null; onProposal: () => void; goApprovals: () => void
}) {
  const [msgs, setMsgs] = useState<Msg[]>([])
  const [input, setInput] = useState('')
  const [busy, setBusy] = useState(false)
  const [steps, setSteps] = useState<Step[]>([])
  const [total, setTotal] = useState<number | null>(null)
  const [hits, setHits] = useState(0)
  const [model, setModel] = useState(PRIMARY)
  const [txns, setTxns] = useState<Txn[]>([])
  const [usage, setUsage] = useState<Usage | null>(null)
  const [source, setSource] = useState<Citation | null>(null)
  const [banner, setBanner] = useState('')
  const seq = useRef(0)
  const abort = useRef<AbortController | null>(null)
  const endRef = useRef<HTMLDivElement>(null)
  const lastAsk = useRef(0)

  const refresh = useCallback(() => {
    void getUsage(session).then(setUsage).catch(() => undefined)
    void getTransactions(session).then(setTxns).catch(() => undefined)
  }, [session])
  useEffect(refresh, [refresh])
  useEffect(() => { endRef.current?.scrollIntoView({ block: 'end' }) }, [msgs])
  useEffect(() => () => abort.current?.abort(), [])

  const patch = (id: number, f: (m: Msg) => Msg) => setMsgs((l) => l.map((m) => (m.id === id ? f(m) : m)))

  const send = useCallback(async (text: string) => {
    const q = text.trim()
    if (!q || busy) return
    const aid = ++seq.current + 1
    seq.current = aid
    setMsgs((l) => [...l, { id: aid - 1, role: 'user', text: q, cites: {} }, { id: aid, role: 'assistant', text: '', cites: {} }])
    setInput(''); setBusy(true); setBanner(''); setSteps([]); setTotal(null); setHits(0); setSource(null)
    const t0 = performance.now()
    const ac = new AbortController(); abort.current = ac
    try {
      for await (const ev of chat(session, q, ac.signal)) {
        const ms = Math.round(performance.now() - t0)
        if (ev.event === 'token') patch(aid, (m) => ({ ...m, text: m.text + ev.data.text }))
        else if (ev.event === 'tool') setSteps((s) => [...s, { label: toolLabel(ev.data.name, ev.data.args), ms }])
        else if (ev.event === 'citation') { setHits((h) => h + 1); patch(aid, (m) => ({ ...m, cites: { ...m.cites, [ev.data.id]: ev.data } })) }
        else if (ev.event === 'proposal') { patch(aid, (m) => ({ ...m, proposal: ev.data })); onProposal() }
        else if (ev.event === 'failover') {
          setModel(ev.data.to)
          setBanner(`Primary model unavailable. Switched to ${ev.data.to}.`)
          if (ev.data.reset) patch(aid, (m) => ({ ...m, text: '' }))
        } else if (ev.event === 'error') patch(aid, (m) => ({ ...m, error: ev.data.message }))
        else if (ev.event === 'done') setTotal(ms)
      }
    } catch (e) {
      if (!ac.signal.aborted) {
        if (e instanceof ApiError && e.status === 429) {
          const h = Math.ceil(Number(e.retryAfter ?? 0) / 3600)
          setBanner(`Daily token budget reached. Resets in about ${h || 1}h.`)
          patch(aid, (m) => ({ ...m, error: 'Not sent: the daily token budget is used up.' }))
        } else patch(aid, (m) => ({ ...m, error: 'Could not reach the agent. Check that the services are running.' }))
      }
    } finally { setBusy(false); refresh() }
  }, [busy, session, onProposal, refresh])

  useEffect(() => {
    if (ask && ask.n !== lastAsk.current) { lastAsk.current = ask.n; void send(ask.text) }
  }, [ask, send])

  const flagged = txns.filter((t) => t.status === 'held' || t.status === 'declined').slice(0, 8)
  const pct = usage ? Math.min(100, (usage.used / usage.budget) * 100) : 0

  return (
    <div className="wb">
      <section className="wb-main" aria-label="Agent conversation">
        <header className="wb-head">
          <div><h1>Workspace</h1><p className="dim">Ask about a payment. Answers cite their sources; actions wait for an approver.</p></div>
          <span className="pill" data-tone="cite">{model}</span>
        </header>
        <div className="stream" aria-live="polite">
          {banner && <div className="banner" data-tone="warn" role="status">{banner}</div>}
          {msgs.length === 0 && (
            <div className="stream-empty"><b>No questions yet.</b><span className="dim"> Pick a starter below or click a flagged transaction on the right.</span></div>)}
          {msgs.map((m) => m.role === 'user' ? (
            <div key={m.id} className="msg-user">{m.text}</div>
          ) : (
            <article key={m.id} className="msg-ai">
              {m.text ? <Answer m={m} onCite={setSource} /> : !m.error && <p className="dim">Working…</p>}
              {m.error && <p className="err">{m.error}</p>}
              {m.proposal && (
                <div className="proposal">
                  <div><span className="pill" data-tone="warn">Waiting for approver</span>
                    <p className="proposal-t"><b>{m.proposal.action.replace('_', ' ')}</b> on <span className="mono">{m.proposal.txnId}</span></p>
                    <p className="dim">{m.proposal.reason}</p></div>
                  <button className="btn small" onClick={goApprovals}>Open approvals</button>
                </div>)}
            </article>))}
          <div ref={endRef} />
        </div>
        <div className="composer-wrap">
          {msgs.length === 0 && <div className="chips">{STARTERS.map((s) => <button key={s} className="chip" onClick={() => void send(s)}>{s}</button>)}</div>}
          <form className="composer" onSubmit={(e) => { e.preventDefault(); void send(input) }}>
            <textarea rows={1} value={input} placeholder="Ask about a transaction or policy" aria-label="Message" maxLength={2000}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); void send(input) } }} />
            <button className="btn" type="submit" disabled={busy || !input.trim()}>{busy ? 'Working…' : 'Send'}</button>
          </form>
        </div>
      </section>

      <aside className="ctx" aria-label="Context and telemetry">
        {source && (
          <section className="card ctx-sec source">
            <header><h2>Source <span className="mono">{source.id}</span></h2><button className="link dim3" onClick={() => setSource(null)}>Close</button></header>
            <p className="source-t">{source.title}</p><p className="dim source-b">{source.snippet}</p>
          </section>)}
        <section className="card ctx-sec">
          <header><h2>Flagged transactions</h2><span className="dim3 mono">{flagged.length}</span></header>
          <ul className="flag-list">
            {flagged.map((t) => (
              <li key={t.id}><button onClick={() => void send(investigatePrompt(t))} disabled={busy}>
                <span className="mono">{t.id}</span><Pill status={t.status} /><Risk score={t.riskScore} />
                <span className="dim3 flag-m">{t.merchant} · {money(t.amountCents, t.currency)}</span></button></li>))}
            {flagged.length === 0 && <li className="dim3 pad">Nothing flagged.</li>}
          </ul>
        </section>
        <section className="card ctx-sec">
          <header><h2>Agent trace</h2><span className="dim3 mono">{total !== null ? `${total} ms` : busy ? 'running' : 'idle'}</span></header>
          <ol className="trace">
            {steps.map((s, i) => <li key={i}><span>{s.label}</span><span className="mono dim3">{s.ms} ms</span></li>)}
            {steps.length === 0 && <li className="dim3"><span>{busy ? 'Thinking…' : 'No run yet.'}</span></li>}
          </ol>
          <dl className="kv"><dt>Model</dt><dd className="mono">{model}</dd><dt>Retrieval hits</dt><dd className="mono">{hits}</dd></dl>
        </section>
        <section className="card ctx-sec">
          <header><h2>Guardrails</h2></header>
          <ul className="guards"><li><span className="sys-dot" data-s="up" />PII masked before the model</li>
            <li><span className="sys-dot" data-s="up" />Citations checked against retrieval</li>
            <li><span className="sys-dot" data-s="up" />No tool moves money; approver required</li></ul>
          <div className="budget">
            <div className="budget-h"><span>Daily token budget</span><span className="mono dim">{usage ? `${usage.used.toLocaleString()} / ${usage.budget.toLocaleString()}` : '…'}</span></div>
            <div className="bar" role="progressbar" aria-valuenow={Math.round(pct)} aria-valuemin={0} aria-valuemax={100} aria-label="Daily token budget used">
              <b data-tone={pct > 85 ? 'danger' : pct > 60 ? 'warn' : 'ok'} style={{ width: `${pct}%` }} /></div>
          </div>
        </section>
      </aside>
    </div>
  )
}
