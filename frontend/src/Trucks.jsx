import { useEffect, useState } from 'react'
import { ArrowRight, Crosshair, Plus } from 'lucide-react'
import { AnimatePresence, motion } from 'motion/react'
import { TRUCKS, call, title, useLive } from './api'
import { useCompany } from './Company'
import Map from './Map'

const ago = (s) => s < 90 ? 'now' : s < 5400 ? `${Math.round(s / 60)} min ago` : `${Math.round(s / 3600)} h ago`
const where = () => new Promise((ok, no) => navigator.geolocation
  ? navigator.geolocation.getCurrentPosition((p) => ok([p.coords.latitude, p.coords.longitude]), () => no(new Error('This device did not give its position. Tap the map instead.')), { enableHighAccuracy: true, timeout: 15000 })
  : no(new Error('This device has no GPS. Tap the map instead.')))

export function doing(t, report, lostMinutes) {
  const place = report ? title(report) : `Report ${t.report_id}`
  return {
    free: 'Free, waiting for the next report',
    driving: `Driving to ${place}`,
    arrived: t.report_id ? `At ${place}, waiting for the cleanup photo` : 'At the depot',
    depot: 'Driving to the depot to empty',
    lost: `No position for ${lostMinutes} minutes, so it is not sent`,
  }[t.state]
}

function Add({ company, center, done }) {
  const [name, setName] = useState('')
  const [pin, setPin] = useState(null)
  const [made, setMade] = useState(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  async function save(e) {
    e.preventDefault()
    if (!pin) return setError('Tap the map where the truck is now.')
    setBusy(true); setError('')
    try { setMade(await call('/trucks', { company, name, lat: pin[0], lon: pin[1] })) } catch (err) { setError(err.message) }
    setBusy(false)
  }
  if (made) return (
    <section className="panel">
      <h2>{name} is added</h2>
      <p><strong>Phone:</strong> open Cleaning on the driver's phone, choose {name}, and share its GPS.</p>
      <p><strong>GPS box in the truck:</strong> it sends its position to this address. The key is shown only now, so keep it safe.</p>
      <pre className="wrapped">{`POST ${location.origin}/api/trucks/${made.id}/gps\nX-Truck-Key: ${made.key}\nContent-Type: application/json\n\n{"lat": ${pin[0].toFixed(5)}, "lon": ${pin[1].toFixed(5)}}`}</pre>
      <button className="main wide" onClick={done}>Done</button>
    </section>
  )
  return (
    <form className="panel" onSubmit={save}>
      <h2>Add a truck</h2>
      <label className="field">Name or plate number<input value={name} onChange={(e) => setName(e.target.value)} maxLength={30} required autoFocus /></label>
      <p className="spread"><strong>Where is it now?</strong><button type="button" className="link" onClick={() => where().then((p) => { setPin(p); setError('') }, (e) => setError(e.message))}><Crosshair size={18} /> I am in the truck</button></p>
      <div className="pick"><Map center={center} pin={pin} onPick={(p) => { setPin([p.lat, p.lng]); setError('') }} /></div>
      {error && <p className="error" role="alert">{error}</p>}
      <div className="row"><button type="button" onClick={done}>Cancel</button><button className="main" disabled={busy || !name.trim()}>Add the truck</button></div>
    </form>
  )
}

export default function Trucks({ config }) {
  const [company] = useCompany()
  const { data: fleet, error: loadError, reload } = useLive(`/trucks?company=${company}`, 2000)
  const { data: reports } = useLive(`/reports?company=${company}`, 4000)
  const [adding, setAdding] = useState(false)
  const [sure, setSure] = useState(null)
  const [error, setError] = useState('')
  const [open, setOpen] = useState(null)
  useEffect(() => { setAdding(false); setSure(null); setOpen(null); setError('') }, [company])

  const byId = Object.fromEntries((reports || []).map((r) => [r.id, r]))
  const trucks = fleet?.trucks || []
  const taken = new Set(trucks.map((t) => t.report_id))
  const waiting = (reports || []).filter((r) => r.status === 'open' && !r.simulated)
  const queue = waiting.filter((r) => !taken.has(r.id))
  const mock = trucks.some((t) => t.mock)
  const act = (path, body) => call(path, body).then(() => { setError(''); setSure(null); reload() }, (e) => setError(e.message))
  const mockButton = <button className="wide" onClick={() => act('/trucks/mock', { company })}>Add two mock trucks</button>

  if (adding) return <main className="page slim"><Add company={company} center={[config.lat, config.lon]} done={() => { setAdding(false); reload() }} /></main>
  return (
    <main className="page">
      <div className="spread"><h1>Trucks</h1><button className="fit main" onClick={() => setAdding(true)}><Plus size={20} /> Add a truck</button></div>
      <p className="lead">The closest free truck is sent to each new report by itself.</p>
      {(error || loadError) && <p className="error" role="alert">{error || loadError}</p>}
      {fleet && !trucks.length && <section className="panel">
        <h2>No truck yet</h2>
        <p>Add your trucks with their GPS. To try it first, add two mock trucks: their GPS is invented, and they drive to your real reports.</p>
        {mockButton}
      </section>}
      {trucks.length > 0 && <>
        {mock && <p className="place">Mock trucks have an invented GPS. They drive in straight lines, {fleet.mock_speed} times faster than a real truck.</p>}
        <div className="fleet">
          <div className="pick big-map"><Map center={[config.lat, config.lon]} fleet={fleet} fit={company + trucks.length} reports={waiting} onSelect={setOpen} selected={open} /></div>
          <ul className="list lorries">
            {trucks.map((t, i) => (
              <li key={t.id}>
                <p className="spread"><strong><i style={{ background: TRUCKS[i % 4] }} />{t.name}{t.mock && <em className="tag">mock GPS</em>}</strong>
                  {sure === t.id ? <span className="sure"><button className="link" onClick={() => setSure(null)}>Keep</button><button className="link danger" onClick={() => act(`/trucks/${t.id}/remove`, {})}>Remove</button></span> : <button className="link quiet" aria-label={`Remove ${t.name}`} onClick={() => setSure(t.id)}>Remove</button>}</p>
                <AnimatePresence mode="wait" initial={false}>
                  <motion.div key={t.state + t.report_id} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }} transition={{ duration: 0.2 }}>
                    <p className="doing">{doing(t, byId[t.report_id], fleet.lost_minutes)}</p>
                    {(t.state === 'driving' || t.state === 'depot') && <p className="eta"><b>{t.km}</b> km left, {t.eta_min < 1 ? 'less than 1' : t.eta_min} min at normal speed</p>}
                    {t.why && <small>{t.why}</small>}
                    {t.state === 'arrived' && t.report_id && <a className="go" href={`#/route?truck=${t.id}`}>Take the cleanup photo <ArrowRight /></a>}
                  </motion.div>
                </AnimatePresence>
                <small>Load: about {t.load_kg} of {fleet.capacity_kg} kg.{!t.mock && ` Position: ${ago(t.seconds_ago)}.`}</small>
              </li>
            ))}
          </ul>
        </div>
        <section className="panel">
          <h2>{queue.length ? `${queue.length} ${queue.length === 1 ? 'place waits' : 'places wait'} for a truck` : 'No place is waiting for a truck'}</h2>
          <p>{queue.length ? 'When a truck is free again, the AI chooses its next stop from these places.' : waiting.length ? 'Every open report has a truck.' : 'A new report appears here by itself.'}</p>
          <ol className="list">{queue.map((r) => <li key={r.id}><button onClick={() => setOpen(r.id)}><b style={{ background: r.score >= 60 ? '#c8321f' : r.score >= 40 ? '#b56a00' : '#4b7f9e' }}>{r.score}</b><span>{title(r)}<small>About {r.load_kg} kg</small></span></button></li>)}</ol>
        </section>
        {!mock && mockButton}
      </>}
      <a className="go gap" href="#/live">See the AI against always driving to the nearest stop <ArrowRight /></a>
    </main>
  )
}
