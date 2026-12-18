import type { Txn } from './api'

export const statusTone = (s: string): 'ok' | 'warn' | 'danger' | 'cite' | 'idle' =>
  s === 'declined' || s === 'rejected' ? 'danger'
  : s === 'held' || s === 'pending' ? 'warn'
  : s === 'released' || s === 'approved' || s === 'executed' ? 'ok'
  : s === 'refunded' ? 'cite' : 'idle'

export const riskTone = (n: number): 'ok' | 'warn' | 'danger' => (n >= 86 ? 'danger' : n >= 60 ? 'warn' : 'ok')

export const when = (iso: string) =>
  new Date(iso).toLocaleString([], { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' })

export const investigatePrompt = (t: Pick<Txn, 'id' | 'status'>) =>
  `Investigate ${t.id}: why is it ${t.status}, and what should we do next?`
