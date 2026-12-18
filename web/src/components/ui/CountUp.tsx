import { useEffect, useState } from 'react'

const calm = typeof window !== 'undefined' && window.matchMedia('(prefers-reduced-motion: reduce)').matches

/** Counts from 0 to `to` once; jumps straight there when the user prefers reduced motion. */
export default function CountUp({ to, duration = 0.8 }: { to: number; duration?: number }) {
  const [n, setN] = useState(calm ? to : 0)
  useEffect(() => {
    if (calm) { setN(to); return }
    const t0 = performance.now()
    let raf = 0
    const tick = (t: number) => {
      const p = Math.min(1, (t - t0) / (duration * 1000))
      setN(Math.round(to * (1 - (1 - p) ** 3)))
      if (p < 1) raf = requestAnimationFrame(tick)
    }
    raf = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(raf)
  }, [to, duration])
  return <span>{n}</span>
}
