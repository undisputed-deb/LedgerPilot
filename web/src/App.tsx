import { useCallback, useEffect, useState } from 'react'
import { Approvals } from './Approvals'
import { Audit } from './Audit'
import { Chat } from './Chat'
import { Login } from './Login'
import { Transactions } from './Transactions'
import { Sidebar, type View } from './components/shell/Sidebar'
import { ApiError, getProposals, type Proposal, type Session } from './api'
import './styles/workbench.css'

const KEY = 'ledgerpilot.sessions'
type Pair = { main: Session; other: Session | null }

export default function App() {
  const [pair, setPair] = useState<Pair | null>(() => {
    try { return JSON.parse(sessionStorage.getItem(KEY) ?? 'null') } catch { return null }
  })
  const [view, setView] = useState<View>('chat')
  const [pending, setPending] = useState(0)
  const [bump, setBump] = useState(0)
  const [ask, setAsk] = useState<{ text: string; n: number } | null>(null)
  const session = pair?.main ?? null
  const onList = useCallback((l: Proposal[]) => setPending(l.filter((p) => p.status === 'pending').length), [])

  useEffect(() => { if (pair) sessionStorage.setItem(KEY, JSON.stringify(pair)); else sessionStorage.removeItem(KEY) }, [pair])
  useEffect(() => {
    if (session) void getProposals(session).then(onList).catch((e) => e instanceof ApiError && e.status === 401 && setPair(null))
  }, [session, onList, bump])

  if (!pair || !session) return <Login onSession={(main, other) => setPair({ main, other })} />
  const investigate = (text: string) => { setAsk({ text, n: (ask?.n ?? 0) + 1 }); setView('chat') }
  return (
    <div className="shell">
      <Sidebar view={view} onView={setView} pending={pending} session={session} other={pair.other}
        onSwitch={() => pair.other && setPair({ main: pair.other, other: pair.main })}
        onSignOut={() => { setPair(null); setView('chat') }} />
      <main className="main">
        <div className="pane" hidden={view !== 'chat'}><Chat key={session.email} session={session} ask={ask} onProposal={() => setBump((b) => b + 1)} goApprovals={() => setView('approvals')} /></div>
        {view === 'txns' && <Transactions session={session} onInvestigate={investigate} />}
        {view === 'approvals' && <Approvals session={session} refreshKey={bump} onChange={onList} canSwitch={!!pair.other} />}
        {view === 'audit' && <Audit session={session} />}
      </main>
    </div>
  )
}
