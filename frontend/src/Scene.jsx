import { AnimatePresence, motion } from 'motion/react'

// A street in Casablanca, drawn in the logo's colours. stage: 0 waste, 1 photo, 2 the team, 3 clean, 4 clean without the sign.
// The action stays in the middle 540 units, because phones see only the middle of the drawing.
const C = { ink: '#193329', green: '#057a45', lime: '#93ca32', wall: '#ffffff', shade: '#d7e6cf', far: '#c5dcb9', road: '#24463a', walk: '#e6eedd', bag: '#3a4a43', red: '#e0482f' }

const WASTE = [ // where each piece lies, and its shape
  { x: 628, y: 412, d: 'M-30 18C-36-8-18-24-6-26L-10-36 8-36 6-26C22-22 36-6 30 18Z', f: C.bag },
  { x: 684, y: 418, d: 'M-22 14C-28-6-14-18-4-20L-7-28 7-28 4-20C16-17 26-4 22 14Z', f: '#55675e' },
  { x: 560, y: 426, d: 'M-5 8V-12L-3-17V-22H3V-17L5-12V8Z', f: '#4fb3c9', r: 78 },
  { x: 722, y: 432, d: 'M-8 6V-9H8V6Z', f: C.red, r: -18 },
  { x: 592, y: 436, d: 'M-13 5L-8-8 6-10 13 2 4 8Z', f: '#f2c230' },
  { x: 656, y: 440, d: 'M-10 4L-4-7 9-5 11 5Z', f: '#ffffff' },
]

export function House({ x, w, h, door }) {
  const cols = Math.floor(w / 34)
  return (
    <g transform={`translate(${x} ${372 - h})`}>
      <rect width={w} height={h} fill={C.wall} />
      <rect width={w} height="10" fill={C.shade} />
      {Array.from({ length: cols * Math.floor((h - 60) / 44) }, (_, k) => (
        <path key={k} d="M0 24V8a8 8 0 0 1 16 0V24Z" fill={C.far} transform={`translate(${(w - cols * 34) / 2 + 9 + (k % cols) * 34} ${24 + Math.floor(k / cols) * 44})`} />
      ))}
      {door && <path d="M0 46V16a15 15 0 0 1 30 0V46Z" fill={C.green} transform={`translate(${w / 2 - 15} ${h - 46})`} />}
    </g>
  )
}

export const Palm = ({ x, s = 1, delay = 0 }) => (
  <g transform={`translate(${x} 374) scale(${s})`}>
    <path d="M-5 0C-2-50-6-90 2-132L8-132C4-90 8-50 7 0Z" fill="#8a6b4a" />
    <motion.g style={{ originX: '50%', originY: '50%' }} animate={{ rotate: [-3, 3, -3] }} transition={{ duration: 5, repeat: Infinity, ease: 'easeInOut', delay }}>
      {[-64, -26, 12, 52, 96, 150, 200].map((a) => <path key={a} d="M0 0C18-16 42-16 60 4 40-4 20-2 0 0Z" fill={a % 4 ? C.green : '#0a8f53'} transform={`translate(5 -132) rotate(${a})`} />)}
    </motion.g>
  </g>
)

export const Tram = () => (
  <motion.g initial={{ x: -460 }} animate={{ x: 1300 }} transition={{ duration: 13, repeat: Infinity, ease: 'linear', repeatDelay: 2 }}>
    <path d="M14 306Q14 286 40 286H380Q412 286 424 320L430 356Q430 364 420 364H22Q14 364 14 356Z" fill={C.lime} />
    <path d="M14 338H427L430 356Q430 364 420 364H22Q14 364 14 356Z" fill={C.green} />
    {[34, 86, 138, 190, 242, 294].map((x) => <rect key={x} x={x} y="298" width="42" height="28" rx="5" fill={C.ink} opacity=".85" />)}
    <path d="M348 298H384Q398 300 406 326H348Z" fill={C.ink} opacity=".85" />
    <path d="M180 286L200 268 222 286" fill="none" stroke={C.ink} strokeWidth="4" />
  </motion.g>
)

const Truck = ({ stage }) => (
  <motion.g initial={false} animate={{ x: stage === 2 ? 0 : stage === 3 ? 900 : -960 }} transition={stage === 2 ? { type: 'spring', stiffness: 46, damping: 13 } : stage === 3 ? { duration: 1.5, ease: [0.6, 0, 0.9, 0.5] } : { duration: 0 }}>
    <motion.g animate={{ y: [0, -2, 0] }} transition={{ duration: 0.35, repeat: Infinity }}>
      <path d="M352 360Q352 350 362 350H496V462H352Z" fill={C.green} />
      <path d="M372 372H476M372 392H476M372 412H476" stroke="#0a8f53" strokeWidth="7" strokeLinecap="round" />
      <path d="M496 378H538Q548 378 553 388L568 420V462H496Z" fill={C.lime} />
      <path d="M508 390H534Q540 390 543 396L552 418H508Z" fill={C.ink} />
      <rect x="560" y="440" width="12" height="9" rx="3" fill="#fff6c9" />
    </motion.g>
    {[394, 532].map((x) => (
      <motion.g key={x} style={{ originX: '50%', originY: '50%' }} animate={{ rotate: stage > 1 ? 360 : 0 }} transition={{ duration: 0.7, repeat: Infinity, ease: 'linear' }}>
        <circle cx={x} cy="466" r="20" fill={C.ink} /><circle cx={x} cy="466" r="8" fill="#fff" /><path d={`M${x - 15} 466H${x + 15}`} stroke="#fff" strokeWidth="3" />
      </motion.g>
    ))}
  </motion.g>
)

const Finder = () => (
  <motion.g initial={{ opacity: 0, scale: 1.25 }} animate={{ opacity: 1, scale: 1 }} exit={{ opacity: 0, scale: 0.95 }} transition={{ type: 'spring', stiffness: 160, damping: 18 }} style={{ originX: '50%', originY: '50%' }}>
    <path d="M520 372V342H550M736 342H766V372M766 432V462H736M550 462H520V432" fill="none" stroke={C.ink} strokeWidth="8" strokeLinecap="round" strokeLinejoin="round" />
    <motion.rect x="528" width="230" height="5" rx="2" fill={C.lime} initial={{ y: 352 }} animate={{ y: [352, 448, 352] }} transition={{ duration: 1.5, repeat: Infinity, ease: 'easeInOut' }} />
    <motion.g initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.8 }}>
      <rect x="536" y="364" width="214" height="88" rx="4" fill="none" stroke={C.red} strokeWidth="5" />
      <rect x="534" y="334" width="128" height="32" rx="4" fill={C.red} />
      <text x="548" y="356" fill="#fff" fontSize="18" fontWeight="600">Loose waste</text>
    </motion.g>
  </motion.g>
)

const Done = () => (
  <motion.g initial={{ scale: 0, opacity: 0 }} animate={{ scale: 1, opacity: 1 }} exit={{ scale: 0, opacity: 0 }} transition={{ type: 'spring', stiffness: 200, damping: 13, delay: 0.7 }} style={{ originX: '50%', originY: '50%' }}>
    <circle cx="640" cy="392" r="58" fill={C.green} />
    <motion.path d="M612 394L633 414 670 372" fill="none" stroke="#fff" strokeWidth="13" strokeLinecap="round" strokeLinejoin="round" initial={{ pathLength: 0 }} animate={{ pathLength: 1 }} transition={{ delay: 1, duration: 0.45 }} />
    {[0, 45, 90, 135, 180, 225, 270, 315].map((a) => (
      <motion.path key={a} d="M0-74V-92" stroke={C.lime} strokeWidth="8" strokeLinecap="round" transform={`translate(640 392) rotate(${a})`} initial={{ pathLength: 0, opacity: 0 }} animate={{ pathLength: [0, 1, 1], opacity: [0, 1, 0] }} transition={{ delay: 1.1, duration: 0.9 }} />
    ))}
  </motion.g>
)

// calm: without the tram, for two drawings on top of each other.
export default function Scene({ stage, calm }) {
  return (
    <svg className="scene" viewBox="0 0 1200 520" preserveAspectRatio="xMidYMax slice" role="img" aria-label="Waste in a street is photographed, collected by a truck, and the place is clean again">
      <motion.circle cx="800" cy="112" r="50" fill="#f9d65c" animate={{ scale: [1, 1.06, 1] }} transition={{ duration: 6, repeat: Infinity }} />
      {[[690, 74, 34], [980, 128, 46]].map(([x, y, d]) => (
        <motion.path key={x} d="M0 22a17 17 0 0 1 14-29 25 25 0 0 1 47-2 19 19 0 0 1 12 31Z" fill="#fff" initial={{ x, y }} animate={calm ? { x } : { x: [x - 60, x + 90, x - 60] }} transition={{ duration: d, repeat: Infinity, ease: 'easeInOut' }} />
      ))}
      <g fill={C.far}>
        <path d="M398 374V196H458V374ZM410 196V168H446V196ZM420 168L428 144 436 168Z" />
        <rect x="406" y="212" width="44" height="7" fill="#b0cda2" /><rect x="406" y="230" width="44" height="7" fill="#b0cda2" />
        <path d="M60 374V240H190V374ZM640 374V214H720V374ZM1010 374V230H1130V374Z" opacity=".75" />
      </g>
      <House x={0} w={130} h={170} door /><House x={140} w={110} h={120} /><House x={262} w={126} h={156} door />
      <House x={476} w={150} h={128} door /><House x={730} w={120} h={172} door /><House x={862} w={140} h={130} /><House x={1014} w={186} h={160} door />
      <Palm x={690} s={1.05} /><Palm x={250} s={0.9} delay={1} /><Palm x={1005} s={1} delay={0.5} />
      <rect y="364" width="1200" height="12" fill={C.road} opacity=".35" />
      {!calm && <Tram />}
      <rect y="374" width="1200" height="90" fill={C.walk} /><rect y="462" width="1200" height="58" fill={C.road} />
      <path d="M0 492H1200" stroke="#fff" strokeWidth="5" strokeDasharray="44 34" opacity=".5" />
      <g>
        <path d="M806 436V250" stroke={C.ink} strokeWidth="8" strokeLinecap="round" /><rect x="780" y="232" width="52" height="52" rx="12" fill={C.green} />
        <path d="M792 264V250Q792 244 798 244H814Q820 244 820 250V264ZM798 270V266M814 270V266M792 256H820" fill="none" stroke="#fff" strokeWidth="4" strokeLinecap="round" />
      </g>
      <g>
        <path d="M744 352H794L788 436H750Z" fill="#0a8f53" /><rect x="738" y="342" width="62" height="13" rx="5" fill={C.ink} />
        <motion.path d="M746 344Q752 316 768 324 778 308 792 344Z" fill={C.bag} initial={false} animate={{ scale: stage >= 3 ? 0 : 1 }} style={{ originX: '50%', originY: '100%' }} transition={{ delay: stage >= 3 ? 0 : 0.1 }} />
      </g>
      {WASTE.map((w, k) => (
        <motion.g key={k} initial={false} animate={stage >= 3 ? { x: 440, y: 356, scale: 0, rotate: -200 } : stage === 2 ? { x: [w.x, (w.x + 440) / 2, 440], y: [w.y, 270, 352], scale: [1, 1, 0.2], rotate: -200 } : { x: w.x, y: w.y, scale: 1, rotate: w.r || 0 }}
          transition={stage === 2 ? { duration: 0.75, delay: 1.1 + k * 0.16 } : stage === 0 ? { type: 'spring', stiffness: 180, damping: 12, delay: k * 0.07 } : { duration: 0 }}>
          <path d={w.d} fill={w.f} />
        </motion.g>
      ))}
      <Truck stage={stage} />
      <AnimatePresence>{stage === 1 && <Finder key="finder" />}{stage === 3 && <Done key="done" />}</AnimatePresence>
    </svg>
  )
}
