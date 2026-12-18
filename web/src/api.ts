const API = import.meta.env.VITE_API_URL as string
const SB = import.meta.env.VITE_SUPABASE_URL as string
const SB_KEY = import.meta.env.VITE_SUPABASE_PUBLISHABLE_KEY as string

export type Role = 'analyst' | 'approver'
export type Session = { token: string; email: string; role: Role }
export type Proposal = {
  id: string; action: string; txnId: string; reason: string; status: string
  requestedBy: string; decidedBy: string | null; result: string | null
  createdAt: string; expectedTxnVersion: number | null
}
export type AuditRow = { id: number; actor: string; event: string; detail: Record<string, unknown>; createdAt: string; entryHash: string | null }
export type Verify = { valid: boolean; checked_entries: number; first_invalid_id?: number }
export type Citation = { id: string; title: string; snippet: string }
export type ChatEvent =
  | { event: 'token'; data: { text: string } }
  | { event: 'tool'; data: { name: string; args: Record<string, unknown> } }
  | { event: 'citation'; data: Citation }
  | { event: 'proposal'; data: { id: string; action: string; txnId: string; reason: string } }
  | { event: 'failover'; data: { from: string; to: string; reason: string; reset?: boolean } }
  | { event: 'error'; data: { message: string } }
  | { event: 'done'; data: Record<string, never> }

export class ApiError extends Error {
  status: number
  body: unknown
  retryAfter?: string | null
  constructor(status: number, body: unknown, retryAfter?: string | null) {
    super(`HTTP ${status}`)
    this.status = status
    this.body = body
    this.retryAfter = retryAfter
  }
}

export async function login(email: string, password: string): Promise<Session> {
  const r = await fetch(`${SB}/auth/v1/token?grant_type=password`, {
    method: 'POST',
    headers: { apikey: SB_KEY, 'Content-Type': 'application/json' },
    body: JSON.stringify({ email, password }),
  })
  if (!r.ok) throw new ApiError(r.status, await r.json().catch(() => null))
  const j = await r.json()
  const role = j.user?.app_metadata?.role as Role | undefined
  if (role !== 'analyst' && role !== 'approver') throw new ApiError(403, { message: 'This account has no role.' })
  return { token: j.access_token, email: j.user.email, role }
}

async function call<T>(s: Session, path: string, init: RequestInit = {}): Promise<T> {
  const r = await fetch(`${API}${path}`, { ...init, headers: { ...init.headers, Authorization: `Bearer ${s.token}` } })
  const body = await r.json().catch(() => null)
  if (!r.ok) throw new ApiError(r.status, body, r.headers.get('Retry-After'))
  return body as T
}

export const getProposals = (s: Session) => call<Proposal[]>(s, '/api/proposals')
export const decide = (s: Session, id: string, verb: 'approve' | 'reject') =>
  call<Proposal>(s, `/api/proposals/${id}/${verb}`, { method: 'POST' })
export const getAudit = (s: Session) => call<AuditRow[]>(s, '/api/audit')
export const verifyAudit = (s: Session) => call<Verify>(s, '/api/audit/verify')
export const getReplay = (s: Session, id: string) => call<Record<string, any>>(s, `/decisions/${id}/replay`)

/** POST /api/chat and yield server-sent events as they arrive. */
export async function* chat(s: Session, message: string, signal: AbortSignal): AsyncGenerator<ChatEvent> {
  const r = await fetch(`${API}/api/chat`, {
    method: 'POST',
    signal,
    headers: { Authorization: `Bearer ${s.token}`, 'Content-Type': 'application/json' },
    body: JSON.stringify({ message }),
  })
  if (!r.ok || !r.body) throw new ApiError(r.status, await r.json().catch(() => null), r.headers.get('Retry-After'))
  const reader = r.body.getReader()
  const dec = new TextDecoder()
  let buf = ''
  for (;;) {
    const { done, value } = await reader.read()
    if (done) return
    buf += dec.decode(value, { stream: true })
    let i: number
    while ((i = buf.indexOf('\n\n')) >= 0) {
      const block = buf.slice(0, i)
      buf = buf.slice(i + 2)
      const ev = /^event: (.*)$/m.exec(block)?.[1]
      const data = /^data: (.*)$/m.exec(block)?.[1]
      if (ev && data) yield { event: ev, data: JSON.parse(data) } as ChatEvent
    }
  }
}

export type Txn = {
  id: string; customerId: string; amountCents: number; currency: string; merchant: string
  status: string; declineReason: string | null; riskScore: number; createdAt: string; version: number
}
export type SysStatus = { agent: string; payments: string; pii_redaction: string }
export type Usage = { used: number; budget: number }
export const getTransactions = (s: Session) => call<Txn[]>(s, '/api/transactions')
export const getUsage = (s: Session) => call<Usage>(s, '/api/usage')
export const getStatus = (s: Session) => call<SysStatus>(s, '/api/status')
export const errText = (e: unknown, fallback = 'Something went wrong.'): string => {
  if (e instanceof ApiError) {
    const b = e.body as { detail?: unknown; message?: string } | null
    if (typeof b?.detail === 'string') return b.detail
    if (b?.message) return b.message
    return `${fallback} (HTTP ${e.status})`
  }
  return fallback
}
export const money = (cents: number, cur: string) =>
  new Intl.NumberFormat('en-US', { style: 'currency', currency: cur }).format(cents / 100)
