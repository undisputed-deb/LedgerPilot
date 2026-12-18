import { useState } from 'react'
import { LoginScene } from './components/shell/LoginScene'
import { ApiError, login, type Session } from './api'
import './styles/login.css'

const DEMO = ['analyst@ledgerpilot.demo', 'approver@ledgerpilot.demo']

export function Login({ onSession }: { onSession: (main: Session, other: Session | null) => void }) {
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  async function submit(e: React.FormEvent) {
    e.preventDefault()
    setBusy(true); setError('')
    try {
      const main = await login(email, password)
      // Demo accounts share a password: sign the other role in too so the sidebar can swap roles.
      // Only tokens are kept; the password is never stored.
      const twin = DEMO.find((d) => d !== email.toLowerCase())
      const other = DEMO.includes(email.toLowerCase()) && twin ? await login(twin, password).catch(() => null) : null
      onSession(main, other)
    } catch (err) {
      setError(err instanceof ApiError && err.status === 400 ? 'Email or password is wrong.'
        : err instanceof ApiError && err.status === 403 ? 'This account has no analyst or approver role.'
        : 'Could not sign in. Check that the services are running.')
    } finally { setBusy(false) }
  }

  return (
    <main className="login">
      <LoginScene />
      <header className="login-top"><span className="login-mark" aria-hidden="true" /><span>LedgerPilot</span><span className="login-env">Local · synthetic data</span></header>
      <div className="login-center">
        <h1 className="login-title">LEDGERPILOT</h1>
        <p className="login-sub">AI PAYMENTS OPERATIONS</p>
        <form onSubmit={submit} className="login-card" aria-label="Sign in">
          <p className="login-lede">Every answer cites its source. Every action waits for a human.</p>
          <label>Email<input type="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} required /></label>
          <label>Password<input type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required /></label>
          {error && <p className="login-err" role="alert">{error}</p>}
          <button className="login-btn" type="submit" disabled={busy}>{busy ? 'Signing in…' : 'Sign in'}</button>
          <p className="login-demo">Demo accounts
            {DEMO.map((d) => <button type="button" key={d} onClick={() => setEmail(d)}>{d.split('@')[0]}</button>)}</p>
        </form>
      </div>
    </main>
  )
}
