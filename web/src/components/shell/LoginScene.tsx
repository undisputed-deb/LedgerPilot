import { useMemo } from 'react'

// Deterministic pseudo-random so the windows never change between renders.
function rng(seed: number) { let s = seed; return () => ((s = (s * 16807) % 2147483647) / 2147483647) }

type B = { x: number; w: number; h: number }
const LEFT: B[] = [{ x: 0, w: 170, h: 640 }, { x: 170, w: 120, h: 560 }, { x: 290, w: 96, h: 480 }, { x: 386, w: 80, h: 410 }, { x: 466, w: 66, h: 350 }, { x: 532, w: 54, h: 300 }]
const RIGHT: B[] = [{ x: 1270, w: 170, h: 660 }, { x: 1150, w: 120, h: 570 }, { x: 1054, w: 96, h: 490 }, { x: 974, w: 80, h: 420 }, { x: 908, w: 66, h: 355 }, { x: 854, w: 54, h: 300 }]
const BASE = 760

function Building({ b, i, side, rand }: { b: B; i: number; side: 'l' | 'r'; rand: () => number }) {
  const h = Math.round(b.h * 0.58)
  const top = BASE - h
  const cols = Math.max(2, Math.floor(b.w / 26)), rows = Math.floor(h / 34)
  const wins = []
  for (let r = 0; r < rows; r++) for (let c = 0; c < cols; c++) {
    const lit = rand() > 0.42
    wins.push(<rect key={`${r}-${c}`} className={lit && rand() > 0.8 ? 'win tw' : 'win'} x={b.x + 10 + c * ((b.w - 20) / cols)} y={top + 16 + r * 34} width={(b.w - 20) / cols - 7} height={20} rx={2}
      fill={lit ? '#ffd28a' : '#2a1850'} opacity={lit ? 0.92 : 0.7} />)
  }
  return (
    <g>
      <rect x={b.x} y={top} width={b.w} height={h} fill={`url(#bld-${side}-${i % 2})`} />
      <rect x={b.x} y={top} width={b.w} height={5} fill="#f7b07a" opacity={0.55} />
      {wins}
    </g>
  )
}

export function LoginScene() {
  const nodes = useMemo(() => {
    const rand = rng(7)
    return {
      left: LEFT.map((b, i) => <Building key={`l${i}`} b={b} i={i} side="l" rand={rand} />),
      right: RIGHT.map((b, i) => <Building key={`r${i}`} b={b} i={i} side="r" rand={rand} />),
    }
  }, [])
  const lamps = [[120, 780], [250, 790], [372, 795], [1318, 780], [1190, 790], [1068, 795]]
  return (
    <svg className="scene" viewBox="0 0 1440 900" preserveAspectRatio="xMidYMid slice" aria-hidden="true">
      <defs>
        <linearGradient id="sky" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#5a3b92" /><stop offset=".42" stopColor="#b673a8" /><stop offset=".72" stopColor="#f2a088" /><stop offset="1" stopColor="#f8c48d" /></linearGradient>
        <radialGradient id="sun" cx=".5" cy=".55" r=".5"><stop offset="0" stopColor="#ffd9a0" stopOpacity=".95" /><stop offset="1" stopColor="#ffd9a0" stopOpacity="0" /></radialGradient>
        <linearGradient id="m1" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#d9b8e8" /><stop offset="1" stopColor="#f0b9c4" /></linearGradient>
        <linearGradient id="m2" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stopColor="#b48ad8" /><stop offset="1" stopColor="#7a56b4" /></linearGradient>
        <linearGradient id="m3" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stopColor="#8f68c6" /><stop offset="1" stopColor="#523a96" /></linearGradient>
        <linearGradient id="bld-l-0" x1="1" y1="0" x2="0" y2="0"><stop offset="0" stopColor="#f09a5e" /><stop offset=".35" stopColor="#a8508a" /><stop offset="1" stopColor="#3b2478" /></linearGradient>
        <linearGradient id="bld-l-1" x1="1" y1="0" x2="0" y2="0"><stop offset="0" stopColor="#e68a68" /><stop offset=".4" stopColor="#7d4690" /><stop offset="1" stopColor="#2f1d68" /></linearGradient>
        <linearGradient id="bld-r-0" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stopColor="#f09a5e" /><stop offset=".35" stopColor="#a8508a" /><stop offset="1" stopColor="#3b2478" /></linearGradient>
        <linearGradient id="bld-r-1" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stopColor="#e68a68" /><stop offset=".4" stopColor="#7d4690" /><stop offset="1" stopColor="#2f1d68" /></linearGradient>
        <linearGradient id="water" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#dfe9ff" /><stop offset=".5" stopColor="#9db6f0" /><stop offset="1" stopColor="#6f7fd0" /></linearGradient>
        <linearGradient id="road" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#5b3c8e" /><stop offset="1" stopColor="#2b1a58" /></linearGradient>
        <linearGradient id="lamp" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#ffe9a8" stopOpacity=".95" /><stop offset="1" stopColor="#ffe9a8" stopOpacity="0" /></linearGradient>
        <filter id="soft"><feGaussianBlur stdDeviation="14" /></filter>
      </defs>
      <rect width="1440" height="900" fill="url(#sky)" />
      <ellipse cx="720" cy="470" rx="520" ry="300" fill="url(#sun)" />
      {/* far mountains */}
      <polygon points="380,560 560,300 700,470 860,250 1060,520 1100,560" fill="url(#m1)" opacity=".85" />
      <polygon points="860,250 1000,430 940,470 880,380" fill="#fff" opacity=".25" />
      <polygon points="1020,560 1210,330 1440,520 1440,600" fill="url(#m1)" opacity=".8" />
      {/* hero peaks */}
      <polygon points="40,640 300,150 520,420 640,640" fill="url(#m2)" />
      <polygon points="300,150 420,330 340,380 260,300" fill="#e7cbf2" opacity=".5" />
      <polygon points="300,150 520,420 430,470 380,330" fill="#5f3f9e" opacity=".5" />
      <polygon points="800,640 1010,330 1190,200 1440,560 1440,660" fill="url(#m2)" />
      <polygon points="1190,200 1300,370 1220,400 1150,300" fill="#e7cbf2" opacity=".5" />
      <polygon points="560,640 720,330 880,640" fill="url(#m3)" />
      <polygon points="720,330 790,470 740,500 690,410" fill="#d6b6ee" opacity=".45" />
      {/* clouds */}
      <g filter="url(#soft)" className="clouds">
        <ellipse cx="260" cy="470" rx="240" ry="38" fill="#fff" opacity=".55" /><ellipse cx="1180" cy="440" rx="260" ry="40" fill="#fff" opacity=".5" />
        <ellipse cx="720" cy="590" rx="360" ry="46" fill="#ffe8dc" opacity=".6" /><ellipse cx="440" cy="640" rx="220" ry="30" fill="#fff" opacity=".4" />
        <ellipse cx="1010" cy="640" rx="230" ry="30" fill="#fff" opacity=".4" />
      </g>
      {/* waterfall + river */}
      <rect x="712" y="560" width="16" height="70" fill="#f4f8ff" opacity=".9" />
      <polygon points="690,610 750,610 980,900 460,900" fill="url(#water)" />
      <g className="flow" stroke="#fff" strokeOpacity=".55" strokeWidth="3" fill="none" strokeLinecap="round">
        <path d="M716 640 L650 900" /><path d="M726 640 L760 900" /><path d="M706 700 Q690 760 640 820" /><path d="M740 700 Q760 770 820 830" />
      </g>
      {/* city */}
      {nodes.left}{nodes.right}
      {/* embankments */}
      <polygon points={`0,${BASE} 586,${BASE} 700,610 470,900 0,900`} fill="url(#road)" />
      <polygon points={`1440,${BASE} 854,${BASE} 740,610 970,900 1440,900`} fill="url(#road)" />
      {lamps.map(([x, y]) => (
        <g key={x}><polygon points={`${x},${y - 90} ${x - 38},${y} ${x + 38},${y}`} fill="url(#lamp)" className="lampglow" />
          <rect x={x - 2} y={y - 96} width="4" height="96" fill="#2b1a58" /><circle cx={x} cy={y - 98} r="5" fill="#ffeab0" /></g>))}
      {/* rocks */}
      <polygon points="250,900 300,820 380,800 450,850 480,900" fill="#8b64c0" /><polygon points="300,820 380,800 340,850" fill="#b48ad8" />
      <polygon points="520,900 560,850 620,845 650,900" fill="#6e4aa6" /><polygon points="1000,900 960,850 880,845 840,900" fill="#6e4aa6" />
      <polygon points="1190,900 1140,820 1060,800 990,850 960,900" fill="#8b64c0" /><polygon points="1140,820 1060,800 1100,850" fill="#b48ad8" />
      <polygon points="0,900 0,840 120,820 220,880 240,900" fill="#9a70cf" /><polygon points="1440,900 1440,840 1320,820 1220,880 1200,900" fill="#9a70cf" />
    </svg>
  )
}
