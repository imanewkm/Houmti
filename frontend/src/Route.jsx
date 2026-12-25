import { useEffect, useState } from 'react'
import { Navigation, Satellite } from 'lucide-react'
import { COLORS, call, level, photoForm, title, useLive } from './api'
import { useCompany } from './Company'
import Map from './Map'
import Photo from './Photo'
import { doing } from './Trucks'

const asked = () => +new URLSearchParams(location.hash.split('?')[1]).get('truck') || null

// Sends this phone's position for one truck, as long as this screen stays open.
function ShareGps({ truck }) {
  const [on, setOn] = useState(false)
  const [text, setText] = useState('')
  useEffect(() => {
    if (!on) return
    if (!navigator.geolocation) { setText('This device has no GPS.'); return }
    let last = null
    const send = () => last && call(`/trucks/${truck.id}/gps`, last).then(() => setText('Your position is shared. Keep this screen open.'), (e) => setText(e.message))
    const id = navigator.geolocation.watchPosition((p) => { const first = !last; last = { lat: p.coords.latitude, lon: p.coords.longitude }; if (first) send() }, () => setText('This device did not give its position. Allow it in the browser, and try again.'), { enableHighAccuracy: true })
    const timer = setInterval(send, 5000)
    return () => { navigator.geolocation.clearWatch(id); clearInterval(timer) }
  }, [on, truck.id])
  return <>
    <button className="wide" aria-pressed={on} onClick={() => { setOn(!on); setText(on ? '' : 'Looking for the GPS signal…') }}><Satellite size={20} /> {on ? 'Stop sharing this GPS' : "Share this phone's GPS"}</button>
    {text && <p className="hint" role="status">{text}</p>}
  </>
}

export default function Route({ config }) {
  const [company] = useCompany()
  const { data: fleet, reload: reloadFleet } = useLive(`/trucks?company=${company}`, 2000)
  const { data: reports, error: loadError, reload } = useLive(`/reports?company=${company}`)
  const [chosen, setChosen] = useState(asked)
  const [openId, setOpenId] = useState(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [result, setResult] = useState(null)
  const trucks = fleet?.trucks || []
  const mine = trucks.find((t) => t.id === chosen) || trucks[0]
  const all = (reports || []).filter((r) => r.status === 'open')
  const now = mine && all.find((r) => r.id === mine.report_id)
  const others = all.filter((r) => r !== now)
  const shown = openId ?? now?.id

  useEffect(() => { setOpenId(null); setResult(null) }, [company, mine?.id])

  async function after(id, e) {
    const file = e.target.files[0]
    e.target.value = ''
    if (!file) return
    setBusy(true); setError(''); setResult(null)
    try { const r = await call(`/reports/${id}/after`, photoForm(file)); setResult({ id, ...r.verification }); setOpenId(null); reload(); reloadFleet() } catch (err) { setError(err.message) }
    setBusy(false)
  }

  const clean = (r) => (
    <div className="open">
      {r.photo ? <>
        <p>Clean the place, then take a photo from this same angle:</p><Photo name={r.photo} alt="Before cleanup" />
        <label className="button main">{busy ? 'Checking the cleanup…' : 'Take the "after" photo'}<input type="file" accept="image/*" capture="environment" disabled={busy} onChange={(e) => after(r.id, e)} /></label>
      </> : <p>This is a simulated report with no photo, so its cleanup cannot be checked. Use a report you created yourself.</p>}
      <a className="button" target="_blank" rel="noreferrer" href={`https://www.google.com/maps/dir/?api=1&destination=${r.lat},${r.lon}`}><Navigation size={20} /> Open the way in Google Maps</a>
    </div>
  )
  const row = (r) => (
    <li key={r.id}>
      <button aria-expanded={shown === r.id} onClick={() => setOpenId(shown === r.id ? 0 : r.id)}>
        <b style={{ background: COLORS[level(r)] }}>{r.score}</b>
        <span>{title(r)}{r.simulated && <em className="tag">simulated</em>}<small>About {r.load_kg} kg{r.hazard && '. Dangerous waste: use gloves'}</small></span>
      </button>
      {shown === r.id && clean(r)}
    </li>
  )

  return (
    <main className="narrow">
      <h1>{mine ? 'Your next place' : 'Places to clean'}</h1>
      {trucks.length > 1 && <div className="row" role="group" aria-label="Choose your truck">
        {trucks.map((t) => <button key={t.id} aria-pressed={t === mine} onClick={() => setChosen(t.id)}>{t.name}</button>)}
      </div>}
      {(error || loadError) && <p className="error" role="alert">{error || loadError}</p>}
      {result && <p className={`result ${result.result}`} role="status">Report {result.id}: {{ verified: 'Accepted. ', review: 'Not counted yet. ' }[result.result] || 'Refused. '}{result.message}</p>}
      {mine && <p className="lead"><strong>{mine.name}{mine.mock && <em className="tag">mock GPS</em>}</strong><br />{doing(mine, now, fleet.lost_minutes)}{mine.state === 'driving' && `, ${mine.km} km left`}.</p>}
      {mine && !mine.mock && <ShareGps key={mine.id} truck={mine} />}
      <div className="pick"><Map center={[config.lat, config.lon]} fleet={fleet && { ...fleet, trucks: mine ? [mine] : [] }} fit={mine?.id} reports={all} onSelect={setOpenId} selected={shown} /></div>
      {now && <ol className="list">{row(now)}</ol>}
      {others.length > 0 && <><h2>{mine ? 'Other open places' : `${others.length} places, most urgent first`}</h2><ol className="list">{others.map(row)}</ol></>}
      {reports && !all.length && <p>Nothing to clean. New reports appear here automatically.</p>}
    </main>
  )
}
