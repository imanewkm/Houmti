import { useState } from 'react'
import NumberFlow from '@number-flow/react'
import confetti from 'canvas-confetti'
import { AnimatePresence, motion } from 'motion/react'
import { call, qr, useLive } from './api'
import { useMe } from './Company'

// A ring that fills up to the price of one ride.
const Ring = ({ part, children }) => (
  <div className="ring">
    <svg viewBox="0 0 220 220" aria-hidden="true">
      <circle cx="110" cy="110" r="96" fill="none" stroke="#e3eedb" strokeWidth="20" />
      <motion.circle cx="110" cy="110" r="96" fill="none" stroke="#93ca32" strokeWidth="20" strokeLinecap="round" style={{ rotate: -90 }} initial={{ pathLength: 0 }} animate={{ pathLength: part, opacity: part ? 1 : 0 }} transition={{ duration: 1.1, ease: 'easeOut' }} />
    </svg>
    <p>{children}</p>
  </div>
)

export default function Rides() {
  const { account } = useMe()
  const { data, error: loadError, reload } = useLive('/wallet')
  const [open, setOpen] = useState(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  if (!data) return <main className="narrow"><p>{loadError || 'Loading…'}</p></main>
  const missing = Math.max(0, data.price - data.points)

  async function buy(company) {
    setBusy(true); setError('')
    try {
      const b = await call('/tickets', { company })
      setOpen(b.tickets[0].code); reload()
      confetti({ particleCount: 140, spread: 90, origin: { y: 0.5 }, colors: ['#057a45', '#93ca32', '#193329'], disableForReducedMotion: true })
    } catch (e) { setError(e.message) }
    setBusy(false)
  }

  return (
    <main className="narrow rides">
      <h1>Your free rides</h1>
      <Ring part={Math.min(1, data.points / data.price)}><NumberFlow value={data.points} /><span>{missing ? `of ${data.price} points` : 'points'}</span></Ring>
      <p className="lead">{missing ? `${missing} more points for a free ride.` : 'You can take a free ride now.'}{data.waiting > 0 && ` ${data.waiting} points are waiting until the places you reported are clean.`}</p>
      {data.rides.map((r) => <motion.button key={r.id} className="main wide" whileTap={{ scale: 0.97 }} disabled={busy || missing > 0} onClick={() => buy(r.id)}>Free ride with {r.name}</motion.button>)}
      {error && <p className="error" role="alert">{error}</p>}
      <p className="hint">Example of a reward. {data.rides.map((r) => r.name).join(' and ')} are not partners, so these tickets are not valid on real vehicles.</p>
      {data.tickets.length > 0 && <><h2>Your tickets</h2><ol className="tickets">
        {data.tickets.map((t) => (
          <li key={t.code} className={t.used ? 'used' : ''}>
            <button aria-expanded={open === t.code} disabled={!!t.used} onClick={() => setOpen(open === t.code ? null : t.code)}>
              <span>{t.company_name}<small>{t.used ? `Used on ${new Date(t.used * 1000).toLocaleString()}` : open === t.code ? 'Show this code to the inspector' : 'One ride. Tap to show the code'}</small></span>
            </button>
            <AnimatePresence>{open === t.code && !t.used && <motion.img className="qr" src={qr(`/#/check?code=${t.code}`)} alt="Ticket code for the inspector" initial={{ opacity: 0, scale: 0.8 }} animate={{ opacity: 1, scale: 1 }} exit={{ opacity: 0, scale: 0.8 }} />}</AnimatePresence>
          </li>
        ))}
      </ol></>}
      <h2>How to win points</h2>
      <dl className="rules">
        <div><dt>Your report gets cleaned</dt><dd>+30</dd></div>
        <div><dt>You confirm somebody else's report</dt><dd>+2</dd></div>
        <div><dt>A camera found it first</dt><dd>0</dd></div>
      </dl>
      <p className="hint">{account ? 'Your points are kept in your account.' : <>Your points are on this phone only. <a href="#/register">Create an account</a> to keep them if you lose it.</>} Up to 5 rewarded reports per day.</p>
    </main>
  )
}
