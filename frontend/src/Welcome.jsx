import { useEffect, useRef, useState } from 'react'
import NumberFlow from '@number-flow/react'
import { ArrowRight, Bus, Camera, Plus, TramFront, Truck } from 'lucide-react'
import { AnimatePresence, animate, motion, useInView, useReducedMotion, useScroll, useTransform } from 'motion/react'
import Scene from './Scene'
import { useMe } from './Company'
import Footer from './Footer'
import { Logo, MeButton } from './Shell'
import Watch from './Watch'

const STEPS = [
  ['Waste', 'A bag, a bottle, a full bin.'],
  ['Photo', 'One photo. The AI finds the waste.'],
  ['Team', 'The right company comes to collect it.'],
  ['Clean', 'A second photo proves it, and you win points.'],
]
const SECONDS = [2.6, 3.6, 3.8, 4]

const Rise = ({ children, delay = 0, ...rest }) => (
  <motion.div initial={{ opacity: 0, y: 36 }} whileInView={{ opacity: 1, y: 0 }} viewport={{ once: true, amount: 0.4 }} transition={{ type: 'spring', stiffness: 90, damping: 18, delay }} {...rest}>{children}</motion.div>
)

function Story() {
  const still = useReducedMotion()
  const [stage, setStage] = useState(0)
  const [hold, setHold] = useState(false) // after a tap, the visitor decides
  useEffect(() => {
    if (still || hold) return
    const t = setTimeout(() => setStage((s) => (s + 1) % 4), SECONDS[stage] * 1000)
    return () => clearTimeout(t)
  }, [stage, still, hold])
  return (
    <div className="story">
      <Scene stage={stage} />
      <div className="steps" role="group" aria-label="How it works">
        {STEPS.map(([name], k) => (
          <button key={name} aria-pressed={k === stage} onClick={() => { setStage(k); setHold(true) }}>
            <span className="track"><motion.i key={stage + String(hold)} initial={{ scaleX: k < stage || (k === stage && (hold || still)) ? 1 : 0 }} animate={{ scaleX: k <= stage ? 1 : 0 }} transition={{ duration: k === stage && !hold && !still ? SECONDS[k] : 0, ease: 'linear' }} /></span>
            {name}
          </button>
        ))}
      </div>
      <motion.p key={stage} className="caption" initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }}>{STEPS[stage][1]}</motion.p>
    </div>
  )
}

const OWNERS = [['In the street', 'city', Truck], ['At a tram stop', 'tram', TramFront], ['On a bus', 'bus', Bus]]

// Counts through n steps while it is on the screen, until the visitor taps one.
function useSteps(n, seconds) {
  const ref = useRef(), still = useReducedMotion()
  const seen = useInView(ref, { amount: 0.5 })
  const [at, setAt] = useState(0)
  const [hold, setHold] = useState(false)
  useEffect(() => {
    if (!seen || still || hold) return
    const t = setTimeout(() => setAt((k) => (k + 1) % n), seconds * 1000)
    return () => clearTimeout(t)
  }, [at, seen, still, hold, n, seconds])
  return [ref, at, (k) => { setAt(k); setHold(true) }]
}

// One place, one responsible company. The vehicle drives to its name.
function Owners({ companies }) {
  const [ref, at, choose] = useSteps(3, 2.6)
  return (
    <section className="owners" ref={ref}>
      <div className="wrap"><Rise><h2>It goes to whoever must clean it</h2><p className="lead">You do not need to know whose job it is. The place decides.</p></Rise></div>
      <ul>
        {OWNERS.map(([where, id, Icon], k) => (
          <li key={id}>
            <button aria-pressed={k === at} onClick={() => choose(k)}>
              {k === at && <motion.i layoutId="owner" className="sweep" transition={{ type: 'spring', stiffness: 210, damping: 27 }} />}
              <span className="wrap">
                <strong>{where}</strong>
                <span className="lane"><motion.span initial={false} animate={{ left: k === at ? '100%' : '0%', opacity: k === at ? 1 : 0 }} transition={{ duration: k === at ? 1.1 : 0, ease: [0.3, 0, 0.2, 1], delay: k === at ? 0.15 : 0 }}><Icon size={34} /></motion.span></span>
                <em>{companies.find((c) => c.id === id)?.name}</em>
              </span>
            </button>
          </li>
        ))}
      </ul>
    </section>
  )
}

// The same street twice, with a line to drag.
function Proof() {
  const ref = useRef(), still = useReducedMotion()
  const seen = useInView(ref, { once: true, amount: 0.6 })
  const [at, setAt] = useState(88)
  useEffect(() => {
    if (!seen) return
    if (still) return setAt(50)
    const a = animate(88, 46, { duration: 1.5, delay: 0.3, ease: [0.4, 0, 0.2, 1], onUpdate: setAt })
    return () => a.stop()
  }, [seen, still])
  return (
    <section className="proof" ref={ref}>
      <div className="wrap"><Rise><h2>Clean means checked</h2><p className="lead">The team sends a second photo. The AI compares both: the same place, and no waste left. When it is not sure, a person decides.</p></Rise></div>
      <div className="compare" style={{ '--at': `${at}%` }}>
        <Scene stage={4} calm />
        <div className="over"><Scene stage={0} calm /></div>
        <i /><b>Before</b><b>After</b>
        <input type="range" min="0" max="100" value={at} aria-label="Compare before and after" onChange={(e) => setAt(+e.target.value)} />
      </div>
    </section>
  )
}

const WATCH = [['Somebody walks away', 'People are blurred before a photo is sent.'], ['The bag stays', 'The camera waits, to be sure it was forgotten.'], ['It reports by itself', 'And it confirms when the place is clean again.']]

function Cameras() {
  const [ref, at, choose] = useSteps(3, 3.4)
  return (
    <section className="cams" ref={ref}>
      <div className="wrap split">
        <Watch at={at} />
        <div>
          <Rise><h2>Nobody took a photo? The camera did.</h2></Rise>
          <ol>{WATCH.map(([name, text], k) => <li key={name}><button aria-pressed={k === at} onClick={() => choose(k)}><strong>{name}</strong><small>{text}</small></button></li>)}</ol>
        </div>
      </div>
    </section>
  )
}

const QUESTIONS = [
  ['Do I need an account?', 'No. You can report without one. With an account, you keep your points when you change or lose your phone.'],
  ['Who sees the people in camera pictures?', 'The pictures are checked on a small computer next to the camera. A photo leaves it only when waste stays or is gone, and the people it finds are blurred first.'],
  ['Are the free rides real?', 'Not yet. Casatramway and Alsa are examples, not partners, so the tickets are not valid on their vehicles. The points, the codes and the one-time check already work.'],
  ['What if the AI is wrong?', 'When the AI is not sure, a person looks at the photo and decides. That is true for new reports and for cleanups.'],
  ['Why no points when a camera was first?', 'Points are for waste that nobody knew about. If a camera already reported the place, your photo still confirms it, without points.'],
]

function Questions() {
  const [open, setOpen] = useState(0)
  return (
    <section className="wrap questions">
      <Rise><h2>Good questions</h2></Rise>
      {QUESTIONS.map(([q, a], k) => (
        <div key={q}>
          <h3><button aria-expanded={open === k} aria-controls={`q${k}`} onClick={() => setOpen(open === k ? null : k)}>{q}<motion.span animate={{ rotate: open === k ? 135 : 0 }} transition={{ type: 'spring', stiffness: 260, damping: 18 }}><Plus size={30} /></motion.span></button></h3>
          <AnimatePresence initial={false}>{open === k && <motion.div id={`q${k}`} initial={{ height: 0, opacity: 0 }} animate={{ height: 'auto', opacity: 1 }} exit={{ height: 0, opacity: 0 }} transition={{ duration: 0.28, ease: [0.2, 0.8, 0.2, 1] }}><p>{a}</p></motion.div>}</AnimatePresence>
        </div>
      ))}
    </section>
  )
}

function Ticket() {
  const ref = useRef()
  const seen = useInView(ref, { once: true, amount: 0.6 })
  const [points, setPoints] = useState(0)
  useEffect(() => {
    if (!seen) return
    const timers = [30, 60, 90].map((p, k) => setTimeout(() => setPoints(p), 400 + k * 900))
    return () => timers.forEach(clearTimeout)
  }, [seen])
  return (
    <section className="rewards" ref={ref}>
      <div className="wrap split">
        <Rise>
          <h2>Three clean places, one free ride</h2>
          <p className="lead">You get 30 points when a place you reported is really clean. 90 points are a tram or bus ticket.</p>
          <a className="go" href="#/rides">See your points <ArrowRight /></a>
          <p className="hint">An example reward. Casatramway and Alsa are not partners yet.</p>
        </Rise>
        <div className="prize">
          <p className="count"><NumberFlow value={points} /><span>points</span></p>
          <motion.svg viewBox="0 0 360 170" initial={false} animate={points >= 90 ? { rotate: -7, y: 0, opacity: 1, scale: 1 } : { rotate: 10, y: 90, opacity: 0, scale: 0.8 }} transition={{ type: 'spring', stiffness: 130, damping: 12 }} aria-hidden="true">
            <path d="M16 8H232A14 14 0 0 0 260 8H344A8 8 0 0 1 352 16V154A8 8 0 0 1 344 162H260A14 14 0 0 0 232 162H16A8 8 0 0 1 8 154V16A8 8 0 0 1 16 8Z" fill="#193329" />
            <path d="M246 30V142" stroke="#93ca32" strokeWidth="4" strokeDasharray="2 12" strokeLinecap="round" />
            <text x="32" y="62" fill="#93ca32" fontSize="20" fontWeight="500">Houmti</text>
            <text x="32" y="108" fill="#fff" fontSize="42" fontWeight="800">Free ride</text>
            <text x="32" y="138" fill="#fff" fontSize="18">Tram or bus, one trip</text>
            <path d="M280 88L298 106 328 68" fill="none" stroke="#93ca32" strokeWidth="13" strokeLinecap="round" strokeLinejoin="round" />
          </motion.svg>
        </div>
      </div>
    </section>
  )
}

const STOPS = [[70, 250], [150, 120], [300, 70], [420, 180], [560, 90], [690, 210], [540, 300], [330, 290], [200, 330]]
const line = (p) => `M${p.map((q) => q.join(' ')).join('L')}`
const ROUTE = line([[380, 200], ...STOPS.slice(0, 3).reverse(), STOPS[8], [380, 200], ...STOPS.slice(3, 7), STOPS[7], [380, 200]])

function Trucks() {
  const ref = useRef()
  const seen = useInView(ref, { once: true, amount: 0.5 })
  const { scrollYProgress } = useScroll({ target: ref, offset: ['start 0.8', 'end 0.6'] })
  const drawn = useTransform(scrollYProgress, [0, 1], [0.02, 1])
  const [minutes, setMinutes] = useState(36)
  useEffect(() => {
    if (!seen) return
    const a = animate(36, 21, { duration: 1.6, delay: 0.4, onUpdate: (v) => setMinutes(Math.round(v)) })
    return () => a.stop()
  }, [seen])
  return (
    <section className="trucks" ref={ref}>
      <div className="wrap split">
        <Rise>
          <h2>Urgent waste waits <em>{minutes} min</em>, not 36</h2>
          <p className="lead">Companies connect the GPS of their trucks. The closest free truck is sent by itself, and our AI chooses each next stop. It was compared with always driving to the nearest stop, over 300 simulated days in Casablanca.</p>
          <a className="go" href="#/live">Watch both drive <ArrowRight /></a>
        </Rise>
        <svg viewBox="0 0 760 400" aria-hidden="true">
          <path d={ROUTE} fill="none" stroke="#2b5745" strokeWidth="5" strokeDasharray="3 13" strokeLinecap="round" />
          <motion.path d={ROUTE} fill="none" stroke="#93ca32" strokeWidth="8" strokeLinecap="round" strokeLinejoin="round" style={{ pathLength: drawn }} />
          {STOPS.map(([x, y], k) => (
            <motion.g key={k} initial={{ scale: 0 }} animate={seen ? { scale: 1 } : {}} transition={{ type: 'spring', stiffness: 260, damping: 14, delay: k * 0.07 }} style={{ originX: '50%', originY: '50%' }}>
              <circle cx={x} cy={y} r="22" fill={k % 3 ? '#fff' : '#e0482f'} /><circle cx={x} cy={y} r="8" fill={k % 3 ? '#057a45' : '#fff'} />
            </motion.g>
          ))}
          <rect x="352" y="172" width="56" height="56" rx="12" fill="#93ca32" /><path d="M366 208V194L380 183 394 194V208Z" fill="#193329" />
        </svg>
      </div>
    </section>
  )
}

const Door = ({ to, name, children, k }) => (
  <motion.a href={to} initial={{ opacity: 0, x: -30 }} whileInView={{ opacity: 1, x: 0 }} viewport={{ once: true }} transition={{ delay: k * 0.08 }} whileTap={{ scale: 0.98 }}>
    <span><strong>{name}</strong><small>{children}</small></span><ArrowRight size={32} />
  </motion.a>
)

export default function Welcome({ config }) {
  const { account } = useMe()
  const cta = useRef()
  const atTop = useInView(cta, { initial: true })
  return (
    <div className="home">
      <section className="hero">
        <header className="wrap"><Logo /><a className="wideonly" href="#/city">For companies</a><MeButton /></header>
        <div className="wrap pitch">
          <motion.h1 initial={{ opacity: 0, y: 30 }} animate={{ opacity: 1, y: 0 }} transition={{ type: 'spring', stiffness: 90, damping: 15 }}>See waste?<br />Get it cleaned.</motion.h1>
          <motion.a ref={cta} className="button main cta" href="#/report" initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.15 }} whileTap={{ scale: 0.95 }}><Camera /> Take a photo</motion.a>
        </div>
        <Story />
      </section>
      <Owners companies={config.companies} />
      <Proof />
      <Trucks />
      <Ticket />
      <Cameras />
      <Questions />
      <nav className="wrap ways" aria-label="For teams">
        <Door k={0} to="#/city" name="Company space">{config.companies.map((c) => c.name).join(', ')}</Door>
        <Door k={1} to="#/admin" name="Admin">Every company, decisions and rewards</Door>
        {!account && <Door k={2} to="#/register" name="Create an account">Keep your points, on every phone</Door>}
      </nav>
      <Footer />
      <AnimatePresence>{!atTop && <motion.a className="button main cta last" href="#/report" initial={{ y: 110 }} animate={{ y: 0 }} exit={{ y: 110 }} transition={{ type: 'spring', stiffness: 300, damping: 30 }}><Camera /> Report waste</motion.a>}</AnimatePresence>
    </div>
  )
}
