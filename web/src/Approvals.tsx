import { useCallback, useEffect, useMemo, useState } from 'react'
import { PageHead, Pill, Tabs } from './components/ui/Bits'
import CountUp from './components/ui/CountUp'
import { decide, errText, getProposals, type Proposal, type Session } from './api'
import { statusTone, when } from './lib'

type T = 'pending' | 'executed' | 'rejected' | 'all'
const verbs = (a: string) => a.replace('_', ' ')

export function Approvals({ session, refreshKey, onChange, canSwitch }: {
  session: Session; refreshKey: number; onChange: (l: Proposal[]) => void; canSwitch: boolean
}) {
  const [rows, setRows] = useState<Proposal[] | null>(null)
  const [tab, setTab] = useState<T>('pending')
  const [sel, setSel] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState<{ tone: 'ok' | 'danger'; text: string } | null>(null)
  const isApprover = session.role === 'approver'

  const load = useCallback(async () => {
    try { const l = await getProposals(session); setRows(l); onChange(l) } catch (e) { setMsg({ tone: 'danger', text: errText(e, 'Could not load proposals.') }); setRows([]) }
  }, [session, onChange])
  useEffect(() => { void load() }, [load, refreshKey])

  const n = (s: string) => (rows ?? []).filter((p) => p.status === s).length
  const shown = useMemo(() => (rows ?? []).filter((p) => tab === 'all' || p.status === tab), [rows, tab])
  const cur = shown.find((p) => p.id === sel) ?? shown[0] ?? null
  const total = rows?.length ?? 0

  async function act(verb: 'approve' | 'reject') {
    if (!cur) return
    setBusy(true); setMsg(null)
    try {
      await decide(session, cur.id, verb)
      setMsg({ tone: 'ok', text: verb === 'approve' ? `Approved. ${cur.txnId} was updated by the payments service.` : `Rejected. ${cur.txnId} is unchanged.` })
    } catch (e) { setMsg({ tone: 'danger', text: errText(e, 'Could not record the decision.') }) }
    finally { setBusy(false); await load() }
  }

  const kpis = [
    { label: 'Waiting', v: n('pending'), tone: 'warn' }, { label: 'Executed', v: n('executed'), tone: 'ok' },
    { label: 'Rejected', v: n('rejected'), tone: 'danger' }, { label: 'All proposals', v: total, tone: 'idle' },
  ]
  return (
    <div className="page page-fill">
      <PageHead title="Approvals" sub="A human decides. The payments service re-checks the transaction version before it changes anything." />
      {!isApprover && (
        <div className="banner" data-tone="warn" role="note"><b>Analyst view.</b>
          <span>You can read proposals. Only approvers can approve or reject{canSwitch ? '. Use “Switch to Approver” in the sidebar to demo it.' : '.'}</span></div>)}
      <div className="kpis">
        {kpis.map((k) => (
          <div className="card kpi" key={k.label} data-tone={k.tone}>
            <span className="dim">{k.label}</span><b><CountUp to={k.v} duration={0.8} /></b></div>))}
      </div>
      <div className="seg" aria-label="Proposal status split">
        {total === 0 ? <i data-tone="idle" style={{ width: '100%' }} /> : (['pending', 'executed', 'rejected'] as const).map((s) =>
          n(s) > 0 && <i key={s} data-tone={statusTone(s)} style={{ width: `${(n(s) / total) * 100}%` }} title={`${s}: ${n(s)}`} />)}
      </div>
      <Tabs value={tab} onChange={setTab} items={[
        { id: 'pending', label: 'Waiting', n: n('pending') }, { id: 'executed', label: 'Executed', n: n('executed') },
        { id: 'rejected', label: 'Rejected', n: n('rejected') }, { id: 'all', label: 'All', n: total }]} />
      {msg && <div className="banner" data-tone={msg.tone} role="status">{msg.text}</div>}
      <div className="split">
        <div className="card tablewrap fill">
          <table className="tbl">
            <thead><tr><th>Action</th><th>Transaction</th><th>Status</th><th>Requested by</th><th>Created</th></tr></thead>
            <tbody>
              {shown.map((p) => (
                <tr key={p.id} className="click" aria-selected={cur?.id === p.id} onClick={() => setSel(p.id)}>
                  <td>{verbs(p.action)}</td><td className="mono">{p.txnId}</td><td><Pill status={p.status} /></td>
                  <td className="dim">{p.requestedBy}</td><td className="mono dim">{when(p.createdAt)}</td></tr>))}
              {rows && shown.length === 0 && <tr><td colSpan={5} className="empty">Nothing here.</td></tr>}
            </tbody>
          </table>
        </div>
        <aside className="card detail">
          {cur ? (<>
            <header><h2>{verbs(cur.action)} <span className="mono">{cur.txnId}</span></h2><Pill status={cur.status} /></header>
            <dl className="kv wide">
              <dt>Reason</dt><dd>{cur.reason}</dd>
              <dt>Requested by</dt><dd>{cur.requestedBy}</dd>
              <dt>Created</dt><dd className="mono">{when(cur.createdAt)}</dd>
              <dt>Expects version</dt><dd className="mono">{cur.expectedTxnVersion !== null ? `v${cur.expectedTxnVersion}` : 'none'}</dd>
              {cur.decidedBy && <><dt>Decided by</dt><dd>{cur.decidedBy}</dd></>}
              {cur.result && <><dt>Result</dt><dd>{cur.result}</dd></>}
              <dt>Proposal id</dt><dd className="mono dim3">{cur.id}</dd>
            </dl>
            {cur.status === 'pending' && (
              <div className="actions">
                <button className="btn" disabled={!isApprover || busy} onClick={() => void act('approve')}>Approve</button>
                <button className="btn danger" disabled={!isApprover || busy} onClick={() => void act('reject')}>Reject</button>
                {!isApprover && <span className="dim3">Approver only</span>}
              </div>)}
          </>) : <p className="dim pad">Select a proposal to see its decision details.</p>}
        </aside>
      </div>
    </div>
  )
}
