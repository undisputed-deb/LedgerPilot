import { useCallback, useEffect, useMemo, useState } from 'react'
import { Drawer, PageHead } from './components/ui/Bits'
import CountUp from './components/ui/CountUp'
import { getAudit, getReplay, verifyAudit, type AuditRow, type Session, type Verify } from './api'
import { when } from './lib'

function EventsChart({ rows }: { rows: AuditRow[] }) {
  const days = useMemo(() => {
    const m = new Map<string, number>()
    for (const r of rows) { const d = r.createdAt.slice(0, 10); m.set(d, (m.get(d) ?? 0) + 1) }
    return [...m.entries()].sort().slice(-14)
  }, [rows])
  const max = Math.max(1, ...days.map((d) => d[1]))
  return (
    <section className="card pad-card chart" aria-label="Events per day">
      <header className="card-h"><h2>Events per day</h2><span className="dim3 mono">last {days.length} days with activity</span></header>
      <div className="bars">
        {days.map(([d, n]) => (
          <div key={d} className="bar-col" title={`${d}: ${n} events`}>
            <span className="mono dim">{n}</span><i style={{ height: `${(n / max) * 100}%` }} />
            <span className="mono dim3">{d.slice(5)}</span></div>))}
      </div>
    </section>
  )
}

export function Audit({ session }: { session: Session }) {
  const [rows, setRows] = useState<AuditRow[] | null>(null)
  const [ver, setVer] = useState<Verify | null>(null)
  const [vErr, setVErr] = useState('')
  const [running, setRunning] = useState(false)
  const [row, setRow] = useState<AuditRow | null>(null)
  const [replay, setReplay] = useState<Record<string, unknown> | { error: string } | null>(null)
  const isApprover = session.role === 'approver'

  const verify = useCallback(async () => {
    if (!isApprover) return
    setRunning(true); setVErr('')
    try { setVer(await verifyAudit(session)) } catch { setVErr('Verification unavailable.') }
    setRunning(false)
  }, [session, isApprover])
  useEffect(() => { void getAudit(session).then(setRows).catch(() => setRows([])); void verify() }, [session, verify])

  async function open(r: AuditRow) {
    setRow(r); setReplay(null)
    const id = (r.detail as { id?: string }).id
    if (isApprover && id && r.event.startsWith('proposal')) {
      try { setReplay(await getReplay(session, id)) } catch { setReplay({ error: 'No decision record for this entry.' }) }
    }
  }
  const state = ver ? (ver.valid ? 'ok' : 'bad') : 'idle'
  return (
    <div className="page">
      <PageHead title="Audit log" sub="Each entry carries the hash of the one before it. Change a row and the chain breaks at that row."
        right={isApprover ? <button className="btn ghost small" onClick={() => void verify()} disabled={running}>{running ? 'Verifying…' : 'Verify chain'}</button> : undefined} />
      <div className="grid2">
        {rows && rows.length > 0 ? <EventsChart rows={rows} /> : <section className="card pad-card dim">{rows ? 'No entries yet.' : 'Loading…'}</section>}
        <section className="card pad-card integrity" data-state={state} aria-live="polite">
          <header className="card-h"><h2>Hash-chain integrity</h2></header>
          {!isApprover ? <p className="dim">Chain verification is for approvers. Switch role to run it.</p>
            : vErr ? <p className="dim">{vErr}</p>
            : !ver ? <p className="dim">Verifying the chain…</p>
            : ver.valid ? (<><span className="pill" data-tone="ok">Chain valid</span>
                <p className="big"><CountUp to={ver.checked_entries} duration={1} /></p><p className="dim">entries verified end to end</p></>)
              : (<><span className="pill" data-tone="danger">Chain broken</span>
                <p className="big">#{ver.first_invalid_id}</p><p className="dim">first entry that fails its hash check</p></>)}
        </section>
      </div>
      <div className="card tablewrap">
        <table className="tbl">
          <thead><tr><th>#</th><th>Time</th><th>Actor</th><th>Event</th><th>Hash</th><th /></tr></thead>
          <tbody>
            {(rows ?? []).map((r) => {
              const broken = !!ver && !ver.valid && ver.first_invalid_id === r.id
              return (
                <tr key={r.id} className="click" data-broken={broken} tabIndex={0} onClick={() => void open(r)}
                  onKeyDown={(e) => e.key === 'Enter' && void open(r)}>
                  <td className="mono dim">{r.id}</td><td className="mono dim">{when(r.createdAt)}</td>
                  <td>{r.actor}</td><td>{r.event}{broken && <span className="pill" data-tone="danger" style={{ marginLeft: 8 }}>broken here</span>}</td>
                  <td className="mono dim3">{(r.entryHash ?? 'none').slice(0, 12)}</td><td className="num dim3">Open →</td></tr>)
            })}
          </tbody>
        </table>
      </div>
      <Drawer open={!!row} title={row ? `Entry #${row.id} · ${row.event}` : ''} onClose={() => setRow(null)}>
        {row && (<>
          <dl className="kv wide"><dt>Actor</dt><dd>{row.actor}</dd><dt>Time</dt><dd className="mono">{when(row.createdAt)}</dd>
            <dt>Hash</dt><dd className="mono wrap">{row.entryHash ?? 'none'}</dd></dl>
          <h3>Detail</h3><pre className="json">{JSON.stringify(row.detail, null, 2)}</pre>
          <h3>Decision replay</h3>
          {!isApprover ? <p className="dim">Replay is for approvers.</p>
            : replay === null ? <p className="dim">{(row.detail as { id?: string }).id && row.event.startsWith('proposal') ? 'Loading…' : 'This entry has no decision snapshot.'}</p>
            : <pre className="json">{JSON.stringify(replay, null, 2)}</pre>}
        </>)}
      </Drawer>
    </div>
  )
}
