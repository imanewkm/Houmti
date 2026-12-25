import { useEffect, useMemo, useRef, useState } from 'react'
import L from 'leaflet'
import 'leaflet/dist/leaflet.css'
import { COLORS, TRUCKS, call } from './api'
import { closeMap } from './Map'

const SECONDS = 40 // how long the whole simulated day takes on screen
const color = (score, urgent) => (score >= urgent ? COLORS.high : score >= 40 ? COLORS.mid : COLORS.low)
const clock = (h) => `${Math.floor(h)} h ${String(Math.floor((h % 1) * 60)).padStart(2, '0')}`

// Adds start and end points to every leg, so any moment of the day can be drawn.
function prepare(sim, run) {
  const jobs = Object.fromEntries(sim.jobs.map((j) => [j.id, j]))
  const at = Array(sim.trucks).fill([sim.depot.lat, sim.depot.lon])
  const legs = run.trace.map((l) => {
    const to = l.action === -1 ? sim.depot : jobs[l.action]
    const from = at[l.truck]
    at[l.truck] = [to.lat, to.lon]
    return { ...l, from, to: at[l.truck] }
  })
  const km = legs.map((l) => Math.hypot((l.to[1] - l.from[1]) * Math.cos((l.from[0] * Math.PI) / 180), l.to[0] - l.from[0]))
  const scale = run.km / km.reduce((a, b) => a + b, 0)
  legs.forEach((l, i) => { l.km = km[i] * scale })
  const collected = Object.fromEntries(legs.filter((l) => l.action !== -1).map((l) => [l.action, l.arrival]))
  return { legs, collected }
}

const part = (l, t) => Math.min(1, Math.max(0, (t - l.depart) / Math.max(1e-9, l.arrival - l.depart)))
const point = (l, f) => [l.from[0] + (l.to[0] - l.from[0]) * f, l.from[1] + (l.to[1] - l.from[1]) * f]

function Side({ sim, run, t, best }) {
  const el = useRef(), map = useRef(), marks = useRef()
  const { legs, collected } = useMemo(() => prepare(sim, run), [sim, run])

  useEffect(() => {
    const m = L.map(el.current, { zoomSnap: 0.25, scrollWheelZoom: false })
    map.current = m
    L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', { maxZoom: 19, attribution: '&copy; OpenStreetMap contributors' }).addTo(m)
    m.fitBounds([[sim.depot.lat, sim.depot.lon], ...sim.jobs.map((j) => [j.lat, j.lon])], { padding: [18, 18] })
    L.marker([sim.depot.lat, sim.depot.lon], { title: 'Truck depot', icon: L.divIcon({ className: 'depot', html: 'D', iconSize: [26, 26] }) }).addTo(m)
    const jobs = sim.jobs.map((j) => ({ j, m: L.marker([j.lat, j.lon], { title: `Risk ${j.score}`, icon: L.divIcon({ className: 'dot', html: '<i></i>', iconSize: [32, 32] }) }) }))
    const trucks = Array.from({ length: sim.trucks }, (_, i) => ({
      path: L.polyline([], { color: TRUCKS[i], weight: 4, opacity: 0.7, dashArray: i % 2 ? '8 7' : null }).addTo(m),
      m: L.marker([sim.depot.lat, sim.depot.lon], { title: `Truck ${i + 1}`, zIndexOffset: 1000, icon: L.divIcon({ className: 'truck', html: `<i style="background:${TRUCKS[i]}">${i + 1}</i>`, iconSize: [30, 30] }) }).addTo(m),
    }))
    marks.current = { jobs, trucks }
    return () => closeMap(m)
  }, [sim, run])

  useEffect(() => {
    const { jobs, trucks } = marks.current
    jobs.forEach(({ j, m }) => {
      const state = t < j.release ? 'hidden' : t >= collected[j.id] ? 'done' : 'open'
      if (m.state === state) return
      m.state = state
      if (state === 'hidden') return m.remove()
      m.addTo(map.current)
      const i = m.getElement().firstChild
      i.style.background = state === 'done' ? COLORS.done : color(j.score, sim.urgent_score)
      i.textContent = state === 'done' ? '✓' : j.score
      m.getElement().classList.toggle('faded', state === 'done')
    })
    trucks.forEach((truck, i) => {
      const mine = legs.filter((l) => l.truck === i && l.depart <= t)
      const pts = [[sim.depot.lat, sim.depot.lon], ...mine.map((l) => point(l, part(l, t)))]
      truck.m.setLatLng(pts[pts.length - 1])
      truck.path.setLatLngs(pts)
    })
  }, [t, legs, collected, sim])

  const km = legs.reduce((s, l) => s + l.km * part(l, t), 0)
  const seen = sim.jobs.filter((j) => j.score >= sim.urgent_score && j.release <= t)
  const wait = seen.length ? seen.reduce((s, j) => s + Math.min(t, collected[j.id]) - j.release, 0) / seen.length * 60 : 0
  const left = sim.jobs.filter((j) => j.release <= t && t < collected[j.id]).length
  return (
    <section className={`side ${best ? 'best' : ''}`}>
      <h2>{run.name}</h2>
      <dl className="numbers">
        <div><dt>Urgent waste waits</dt><dd>{wait.toFixed(0)} min</dd></div>
        <div><dt>Driven</dt><dd>{km.toFixed(1)} km</dd></div>
        <div><dt>Still waiting</dt><dd>{left}</dd></div>
      </dl>
      <div className="map" ref={el} />
    </section>
  )
}

function verdict([a, b]) {
  const wait = a.urgent_wait_min == null ? null : Math.round(a.urgent_wait_min - b.urgent_wait_min)
  const km = a.km - b.km
  const parts = [
    wait != null && (wait === 0 ? 'the same wait for urgent waste' : `urgent waste collected ${Math.abs(wait)} min ${wait > 0 ? 'sooner' : 'later'}`),
    Math.abs(km) < 0.05 ? 'the same distance' : `${Math.abs(km).toFixed(1)} km ${km > 0 ? 'less' : 'more'} driving`,
  ].filter(Boolean)
  return `In this city, ours compared with nearest stop: ${parts.join(' and ')}.`
}

export default function Live() {
  const [seed, setSeed] = useState(500000)
  const [sim, setSim] = useState(null)
  const [error, setError] = useState('')
  const [t, setT] = useState(0)
  const [playing, setPlaying] = useState(false)
  const end = sim ? Math.max(...sim.runs.map((r) => r.hours)) : 1

  useEffect(() => {
    let live = true
    setPlaying(false); setError('')
    call(`/simulation?seed=${seed}`).then((s) => { if (live) { setSim(s); setT(0) } }, (e) => live && setError(e.message))
    return () => { live = false }
  }, [seed])

  useEffect(() => {
    if (!playing) return
    let last = performance.now(), id
    const tick = (now) => {
      const step = ((now - last) / 1000 / SECONDS) * end
      last = now
      setT((v) => Math.min(end, v + step))
      id = requestAnimationFrame(tick)
    }
    id = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(id)
  }, [playing, end])
  const finished = sim && t >= end
  useEffect(() => { if (finished) setPlaying(false) }, [finished])

  return (
    <main className="live">
      <h1>New reports arrive while the trucks drive</h1>
      <p>Same simulated city, same two trucks, two ways to choose the next stop. Neither knows which reports will come next. The number on each place is its risk score; red is urgent.</p>
      {error && <p className="error" role="alert">{error}</p>}
      {sim && <>
        <div className="controls">
          <button className="play" onClick={() => { if (finished) setT(0); setPlaying(!playing) }}>{playing ? 'Pause' : finished ? 'Play again' : 'Play'}</button>
          <input type="range" min="0" max={end} step="any" value={t} aria-label="Time" aria-valuetext={clock(t)} onChange={(e) => { setPlaying(false); setT(+e.target.value) }} />
          <span className="clock">{clock(t)}</span>
          <button onClick={() => setSeed(500000 + Math.floor(Math.random() * 100000))}>Another city</button>
        </div>
        {finished && <p className="result verified" role="status">{verdict(sim.runs)}</p>}
        <div className="sides">{sim.runs.map((r, i) => <Side key={sim.seed + r.name} sim={sim} run={r} t={t} best={i === 1} />)}</div>
        <p className="hint">Simulated city {sim.seed}. Distances are straight lines times 1.3, not real streets.</p>
      </>}
    </main>
  )
}
