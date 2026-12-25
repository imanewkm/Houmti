import { useEffect, useRef, useState } from 'react'
import NumberFlow from '@number-flow/react'
import confetti from 'canvas-confetti'
import { motion } from 'motion/react'
import { useLive } from './api'

const day = (t) => new Date(t * 1000).toLocaleDateString('en-GB', { day: 'numeric', month: 'short' })

// Drag the line to compare the place before and after the cleanup.
function Compare({ before, after }) {
  const [at, setAt] = useState(50)
  return (
    <div className="compare" style={{ '--at': `${at}%` }}>
      <img src={`/photos/${after}`} alt="The place after the cleanup" />
      <img className="over" src={`/photos/${before}`} alt="The place when it was reported" />
      <i /><b>Before</b><b>After</b>
      <input type="range" min="0" max="100" value={at} aria-label="Compare before and after" onChange={(e) => setAt(+e.target.value)} />
    </div>
  )
}

function Progress({ r }) {
  const clean = r.status === 'cleaned'
  const steps = [
    ['Sent', day(r.created), 'done'],
    [r.status === 'review' ? 'A person is checking' : `With ${r.company_name}`, '', clean ? 'done' : 'now'],
    ['Clean', clean ? day(r.closed) : '', clean ? 'done' : ''],
  ]
  return (
    <div className="progress">
      <span className="rail"><motion.i initial={{ scaleX: 0 }} whileInView={{ scaleX: clean ? 1 : 0.5 }} viewport={{ once: true }} transition={{ duration: 0.9, ease: 'easeOut' }} /></span>
      <ol>{steps.map(([name, note, state]) => <li key={name} className={state}><span>{name}</span>{note && <small>{note}</small>}</li>)}</ol>
    </div>
  )
}

export default function Mine() {
  const { data, error } = useLive('/mine')
  const clean = data?.filter((r) => r.status === 'cleaned').length || 0
  const party = useRef(false)
  useEffect(() => { // once for every newly cleaned place
    if (!data || party.current || clean <= +(localStorage.getItem('clean') || 0)) return
    party.current = true
    localStorage.setItem('clean', clean)
    confetti({ particleCount: 110, spread: 75, origin: { y: 0.35 }, colors: ['#057a45', '#93ca32', '#193329', '#ffffff'], disableForReducedMotion: true })
  }, [data, clean])
  if (!data) return <main className="narrow"><h1>My reports</h1><p>{error || 'Loading…'}</p></main>
  if (!data.length) return (
    <main className="narrow empty">
      <motion.img src="/mark.svg" alt="" animate={{ y: [0, -10, 0] }} transition={{ duration: 3, repeat: Infinity, ease: 'easeInOut' }} />
      <h1>No reports yet</h1>
      <p>After your first photo, you can follow here what happens to the place.</p>
      <a className="button main" href="#/report">Take a photo</a>
    </main>
  )
  return (
    <main className="narrow">
      <p className="hero-number"><NumberFlow value={clean || data.length} />{clean ? <span>{clean === 1 ? 'place is' : 'places are'} clean<br />thanks to you</span> : <span>{data.length === 1 ? 'place' : 'places'} reported.<br />We tell you when clean.</span>}</p>
      <h1 className="sr">My reports</h1>
      {data.map((r) => (
        <motion.article key={r.id} className="mine" initial={{ opacity: 0, y: 30 }} whileInView={{ opacity: 1, y: 0 }} viewport={{ once: true, amount: 0.15 }}>
          {r.status === 'cleaned' && r.after_photo ? <Compare before={r.photo} after={r.after_photo} /> : r.photo && <img className="shot" src={`/photos/${r.photo}`} alt="The place when it was reported" />}
          <header><h2>{r.place_name || `Report ${r.id}`}</h2>{r.points > 0 && <p className={r.pending ? 'wait' : 'won'}>+{r.points}{r.pending ? ' when clean' : ' points'}</p>}</header>
          {r.status === 'rejected' ? <p>Not accepted. A person checked it and found no waste.</p> : <Progress r={r} />}
        </motion.article>
      ))}
    </main>
  )
}
