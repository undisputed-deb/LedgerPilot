import { useEffect, useRef, type ReactNode } from 'react'
import { riskTone, statusTone } from '../../lib'

export const Pill = ({ status }: { status: string }) => <span className="pill" data-tone={statusTone(status)}>{status}</span>

export const Risk = ({ score }: { score: number }) => (
  <span className="risk" data-tone={riskTone(score)} title={`Risk score ${score} of 100`}>
    <i><b style={{ width: `${Math.min(100, score)}%` }} /></i><span className="mono">{score}</span>
  </span>
)

export function Drawer({ open, title, onClose, children }: { open: boolean; title: string; onClose: () => void; children: ReactNode }) {
  const closeRef = useRef<HTMLButtonElement>(null)
  useEffect(() => {
    if (!open) return
    closeRef.current?.focus()
    const k = (e: KeyboardEvent) => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', k)
    return () => window.removeEventListener('keydown', k)
  }, [open, onClose])
  if (!open) return null
  return (
    <div className="drawer-wrap" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <aside className="drawer" role="dialog" aria-modal="true" aria-label={title}>
        <header><h2>{title}</h2><button ref={closeRef} className="btn ghost small" onClick={onClose}>Close</button></header>
        <div className="drawer-body">{children}</div>
      </aside>
    </div>
  )
}

export const Tabs = <T extends string>({ value, onChange, items }: { value: T; onChange: (v: T) => void; items: { id: T; label: string; n?: number }[] }) => (
  <div className="tabs" role="tablist">
    {items.map((i) => (
      <button key={i.id} role="tab" aria-selected={value === i.id} className="tab" onClick={() => onChange(i.id)}>
        {i.label}{i.n !== undefined && <span className="mono dim3"> {i.n}</span>}
      </button>))}
  </div>
)

export const PageHead = ({ title, sub, right }: { title: string; sub?: string; right?: ReactNode }) => (
  <header className="phead"><div><h1>{title}</h1>{sub && <p className="dim">{sub}</p>}</div>{right}</header>
)
