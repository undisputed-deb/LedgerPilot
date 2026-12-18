import { useEffect, useMemo, useState } from 'react'
import { PageHead, Pill, Risk, Tabs } from './components/ui/Bits'
import { errText, getTransactions, money, type Session, type Txn } from './api'
import { investigatePrompt, when } from './lib'

type F = 'all' | 'held' | 'declined' | 'released'

export function Transactions({ session, onInvestigate }: { session: Session; onInvestigate: (prompt: string) => void }) {
  const [rows, setRows] = useState<Txn[] | null>(null)
  const [err, setErr] = useState('')
  const [f, setF] = useState<F>('all')
  const [q, setQ] = useState('')
  useEffect(() => { getTransactions(session).then(setRows).catch((e) => setErr(errText(e, 'Could not load transactions.'))) }, [session])

  const count = (s: F) => (rows ?? []).filter((r) => s === 'all' || r.status === s).length
  const shown = useMemo(() => (rows ?? []).filter((r) =>
    (f === 'all' || r.status === f) &&
    (!q || `${r.id} ${r.merchant} ${r.customerId}`.toLowerCase().includes(q.toLowerCase()))), [rows, f, q])

  return (
    <div className="page">
      <PageHead title="Transactions" sub="Live ledger, read-only. Only the payments service can change a transaction."
        right={<input className="search" type="search" placeholder="Search id, merchant, customer" aria-label="Search transactions" value={q} onChange={(e) => setQ(e.target.value)} />} />
      <Tabs value={f} onChange={setF} items={[
        { id: 'all', label: 'All', n: count('all') }, { id: 'held', label: 'Held', n: count('held') },
        { id: 'declined', label: 'Declined', n: count('declined') }, { id: 'released', label: 'Released', n: count('released') }]} />
      {err && <p className="err">{err}</p>}
      <div className="card tablewrap">
        <table className="tbl">
          <thead><tr><th>Transaction</th><th>Merchant</th><th>Status</th><th className="num">Amount</th><th>Risk score</th><th>Version</th><th>Created</th><th /></tr></thead>
          <tbody>
            {shown.map((t) => (
              <tr key={t.id}>
                <td className="mono">{t.id}</td>
                <td>{t.merchant}<div className="dim3 mono">{t.customerId}</div></td>
                <td><Pill status={t.status} /></td>
                <td className="num mono">{money(t.amountCents, t.currency)}</td>
                <td><Risk score={t.riskScore} /></td>
                <td className="mono dim">v{t.version}</td>
                <td className="dim mono">{when(t.createdAt)}</td>
                <td className="num"><button className="btn ghost small" onClick={() => onInvestigate(investigatePrompt(t))}>Investigate →</button></td>
              </tr>))}
            {rows && shown.length === 0 && <tr><td colSpan={8} className="empty">No transactions match.</td></tr>}
            {!rows && !err && <tr><td colSpan={8} className="empty">Loading…</td></tr>}
          </tbody>
        </table>
      </div>
    </div>
  )
}
