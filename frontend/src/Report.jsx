import { useEffect, useState } from 'react'
import { AnimatePresence, motion } from 'motion/react'
import { MapPin, RotateCcw, Send } from 'lucide-react'
import { NAMES, call, photoForm } from './api'
import { useMe } from './Company'
import Map from './Map'
import Photo from './Photo'

const Corners = () => <svg className="corners" viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">{['M2 16V2H16', 'M84 2H98V16', 'M98 84V98H84', 'M16 98H2V84'].map((d) => <path key={d} d={d} vectorEffect="non-scaling-stroke" />)}</svg>

// A check mark, drawn when a report has arrived.
const Arrived = () => (
  <svg className="arrived" viewBox="0 0 120 120" aria-hidden="true">
    <motion.circle cx="60" cy="60" r="52" fill="none" stroke="#93ca32" strokeWidth="9" strokeLinecap="round" initial={{ pathLength: 0, rotate: -90 }} animate={{ pathLength: 1, rotate: -90 }} transition={{ duration: 0.7, ease: 'easeOut' }} />
    <motion.path d="M36 62L53 79 85 43" fill="none" stroke="#057a45" strokeWidth="12" strokeLinecap="round" strokeLinejoin="round" initial={{ pathLength: 0 }} animate={{ pathLength: 1 }} transition={{ delay: 0.5, duration: 0.4 }} />
  </svg>
)

export default function Report({ config }) {
  const { account } = useMe()
  const [found, setFound] = useState(null)
  const [preview, setPreview] = useState(null)
  const [pos, setPos] = useState(null)
  const [geoMsg, setGeoMsg] = useState('')
  const [hazard, setHazard] = useState(false)
  const [name, setName] = useState(localStorage.getItem('name') || account?.name || '')
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')
  const [sent, setSent] = useState(null)
  const [place, setPlace] = useState(null) // the stop or vehicle whose QR code was scanned

  useEffect(() => {
    const scan = () => {
      const id = new URLSearchParams(location.hash.split('?')[1]).get('place')
      if (!id) return setPlace(null)
      call(`/places/${encodeURIComponent(id)}`).then(setPlace, (e) => { setPlace(null); setError(`${e.message} Mark the place on the map instead.`) })
    }
    scan()
    addEventListener('hashchange', scan)
    return () => removeEventListener('hashchange', scan)
  }, [])
  useEffect(() => () => { if (preview) URL.revokeObjectURL(preview) }, [preview])

  function locate() {
    const manual = 'Tap the map to mark the place.'
    if (!navigator.geolocation || !window.isSecureContext) return setGeoMsg(manual)
    setGeoMsg('Finding your position…')
    navigator.geolocation.getCurrentPosition(
      (p) => { setPos([p.coords.latitude, p.coords.longitude]); setGeoMsg('Position found. Tap the map to correct it.') },
      () => setGeoMsg('Position not available. ' + manual), { enableHighAccuracy: true, timeout: 8000 },
    )
  }
  async function pick(e) {
    const file = e.target.files[0]
    e.target.value = ''
    if (!file) return
    setError(''); setFound(null); setPreview(URL.createObjectURL(file)); setBusy('look')
    try { setFound(await call('/analyze', photoForm(file))); if (!pos && !place) locate() } catch (err) { setError(err.message); setPreview(null) }
    setBusy('')
  }
  async function send() {
    setError(''); setBusy('send')
    localStorage.setItem('name', name)
    try { setSent(await call('/reports', { photo: found.photo, ...(place ? { place: place.id } : { lat: pos[0], lon: pos[1] }), hazard, reporter: name })); scrollTo(0, 0) } catch (err) { setError(err.message) }
    setBusy('')
  }
  const reset = () => { setFound(null); setPreview(null); setSent(null); setHazard(false); setPos(null); setGeoMsg('') }
  const input = <input type="file" accept="image/*" capture="environment" onChange={pick} disabled={!!busy} />

  if (sent) return (
    <main className="narrow sent">
      <Arrived />
      <h1>{sent.was_merged ? 'This place was already reported' : sent.status === 'review' ? 'Sent for a human check' : 'Report sent'}</h1>
      <p className="lead">{sent.was_merged ? `Your photo confirms it. ${sent.merged} people have now reported it.`
        : sent.status === 'review' ? 'The AI found no waste in your photo, so a person will look at it.'
        : `${sent.company_name} received it. Risk score: ${sent.score} out of 100.`}</p>
      {sent.promised > 0 && <p className="promise"><b>+{sent.promised}</b> points when the place is clean</p>}
      {!sent.promised && sent.was_merged && sent.source === 'camera' && <p>A camera had already found it, so there are no points this time. Thank you!</p>}
      <a className="button main" href="#/mine">Follow this place</a>
      <button className="wide" onClick={reset}>Report another place</button>
      {!account && <p className="hint"><a href="#/register">Create an account</a> to keep your points if you lose this phone.</p>}
    </main>
  )

  // Like a camera app: one dark screen, one big button.
  if (!found) return (
    <main className="finder">
      <div className="view">
        {preview ? <img src={preview} alt="Your photo" /> : <p>{place ? <><strong>{place.name}</strong>{place.company_name} will receive it. <a href="#/report">Another place</a></> : <><strong>Point at the waste</strong>Keep some of the surroundings in the picture, so the cleanup can be checked later.</>}</p>}
        <Corners />
        <AnimatePresence>{busy === 'look' && <motion.i className="beam" initial={{ top: '4%' }} animate={{ top: ['4%', '94%', '4%'] }} exit={{ opacity: 0 }} transition={{ duration: 1.8, repeat: Infinity, ease: 'easeInOut' }} />}</AnimatePresence>
      </div>
      {error && <p className="error" role="alert">{error}</p>}
      <p className="state-line" role="status">{busy === 'look' ? 'Looking for waste…' : 'Take a photo'}</p>
      <label className={`shutter ${busy ? 'busy' : ''}`}><span className="sr">Take a photo</span>{input}<i /></label>
    </main>
  )

  const groups = Object.entries(Object.groupBy(found.detections, (d) => d.label))
  return (
    <main className="found">
      <Photo name={found.photo} detections={found.detections} alt="Your photo with the waste found by the AI" />
      <div className="narrow">
        <div className="found-head">
          <h1>{groups.length ? groups.map(([k, v]) => `${NAMES[k] || k}${v.length > 1 ? ` (${v.length})` : ''}`).join(', ') : 'The AI found no waste'}</h1>
          <label className="again"><RotateCcw size={20} /> Again{input}</label>
        </div>
        {!groups.length && <p>You can still send it. A person will look at it.</p>}
        {place ? <p className="where"><MapPin /><span><strong>{place.name}</strong>{place.company_name} will receive your report.</span></p> : <>
          <p className="where"><MapPin /><span><strong>Where is it?</strong>{geoMsg}</span></p>
          <div className="pick"><Map center={[config.lat, config.lon]} pin={pos} onPick={(p) => setPos([p.lat, p.lng])} /></div>
        </>}
        <label className="check"><input type="checkbox" checked={hazard} onChange={(e) => setHazard(e.target.checked)} /> Dangerous waste (batteries, chemicals, medical)</label>
        <label className="field">Nickname for the ranking (optional)<input value={name} maxLength={40} onChange={(e) => setName(e.target.value)} /></label>
        {error && <p className="error" role="alert">{error}</p>}
      </div>
      <div className="action"><motion.button className="main" whileTap={{ scale: 0.97 }} disabled={(!pos && !place) || !!busy} onClick={send}><Send size={20} /> {busy ? 'Sending…' : pos || place ? 'Send report' : 'Mark the place first'}</motion.button></div>
    </main>
  )
}
