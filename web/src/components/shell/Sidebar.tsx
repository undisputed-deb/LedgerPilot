import { useEffect, useState, type ReactNode } from 'react'
import { getStatus, type Session, type SysStatus } from '../../api'

export type View = 'chat' | 'txns' | 'approvals' | 'audit'

const Ico = ({ d }: { d: string }) => (
  <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={d} /></svg>
)
const NAV: { id: View; label: string; icon: string }[] = [
  { id: 'chat', label: 'Workspace', icon: 'M21 12a8 8 0 0 1-11.6 7.1L4 20l1-4.6A8 8 0 1 1 21 12Z' },
  { id: 'txns', label: 'Transactions', icon: 'M4 6h16M4 12h16M4 18h10' },
  { id: 'approvals', label: 'Approvals', icon: 'M5 12.5l4.5 4.5L19 7.5' },
  { id: 'audit', label: 'Audit Log', icon: 'M12 3l8 3v6c0 4.5-3.2 8.2-8 9-4.8-.8-8-4.5-8-9V6l8-3Z' },
]

function Dot({ state, label, note }: { state: 'up' | 'down' | 'wait'; label: string; note?: string }): ReactNode {
  return (
    <li className="sys-row"><span className="sys-dot" data-s={state} aria-hidden="true" /><span>{label}</span>
      <span className="dim3 sys-note">{note ?? (state === 'up' ? 'Up' : state === 'down' ? 'Down' : '…')}</span></li>
  )
}

export function Sidebar({ view, onView, pending, session, other, onSwitch, onSignOut }: {
  view: View; onView: (v: View) => void; pending: number; session: Session
  other: Session | null; onSwitch: () => void; onSignOut: () => void
}) {
  const [st, setSt] = useState<SysStatus | null>(null)
  const [down, setDown] = useState(false)
  useEffect(() => {
    let live = true
    const poll = () => getStatus(session).then((s) => live && (setSt(s), setDown(false))).catch(() => live && setDown(true))
    poll()
    const t = setInterval(poll, 15000)
    return () => { live = false; clearInterval(t) }
  }, [session])
  const agent = down ? 'down' : st ? 'up' : 'wait'
  const pay = down ? 'wait' : st ? (st.payments === 'up' ? 'up' : 'down') : 'wait'
  return (
    <aside className="side">
      <div className="side-brand">
        <span className="mark" aria-hidden="true" /><b>LedgerPilot</b>
        <span className="env mono">LOCAL · SYNTHETIC</span>
      </div>
      <nav aria-label="Main">
        {NAV.map((n) => (
          <button key={n.id} className="nav-item" aria-current={view === n.id ? 'page' : undefined} onClick={() => onView(n.id)}>
            <Ico d={n.icon} /><span>{n.label}</span>
            {n.id === 'approvals' && pending > 0 && <span className="nav-badge mono">{pending}</span>}
          </button>))}
      </nav>
      <section className="sys" aria-label="System status">
        <h2>System status</h2>
        <ul>
          <Dot state={agent} label="Agent API" />
          <Dot state={pay} label="Payments (Java)" />
          <Dot state={st?.pii_redaction === 'active' ? 'up' : 'wait'} label="PII redaction" note={st?.pii_redaction === 'active' ? 'Active' : '…'} />
        </ul>
      </section>
      <footer className="side-foot">
        <div className="who"><span className="avatar" aria-hidden="true">{session.email[0].toUpperCase()}</span>
          <div><div className="who-mail">{session.email}</div><div className="dim3 who-role">{session.role}</div></div></div>
        {other && <button className="btn ghost small" onClick={onSwitch}>Switch to {other.role === 'approver' ? 'Approver' : 'Analyst'}</button>}
        <button className="link dim3" onClick={onSignOut}>Sign out</button>
      </footer>
    </aside>
  )
}
