import { useState } from 'react'
import { COLORS, NAMES, call, level, title, useLive } from './api'
import { CameraList } from './Cameras'
import { useCompany } from './Company'
import Map from './Map'
import Photo from './Photo'
import Sheet from './Sheet'

export function Breakdown({ report }) {
  return (
    <dl className="parts">
      {report.breakdown.map((p) => (
        <div key={p.name}>
          <dt>{NAMES[p.name]}<small>{p.why}</small></dt>
          <dd><span className="bar"><i style={{ width: `${(p.points / p.max) * 100}%` }} /></span>{Math.round(p.points)}/{p.max}</dd>
        </div>
      ))}
    </dl>
  )
}

export function Detail({ report: r, onClose, reload }) {
  const [error, setError] = useState('')
  const decide = (decision) => call(`/reports/${r.id}/review`, { decision }).then(() => { setError(''); reload() }, (e) => setError(e.message))
  return (
    <section>
      <button onClick={onClose}>Back to the list</button>
      <h2>{title(r)} {r.simulated && <em className="tag">simulated</em>}</h2>
      <p className="score" style={{ color: COLORS[level(r)] }}>{r.status === 'cleaned' ? 'Cleaned' : <>{r.score}<small> / 100 risk</small></>}</p>
      <Breakdown report={r} />
      <p>About {r.load_kg} kg (estimate). {r.source === 'camera' ? `Found by a camera${r.merged > 1 ? `, confirmed by ${r.merged - 1} ${r.merged === 2 ? 'person' : 'people'}` : ''}.` : `Reported ${r.merged === 1 ? 'once' : `${r.merged} times`}.`}{r.hazard && ' Marked as dangerous waste.'}</p>
      {r.photo && <><h3>Before</h3><Photo name={r.photo} detections={r.detections} alt="Before cleanup" /></>}
      {r.after_photo && <><h3>After</h3><Photo name={r.after_photo} detections={r.after_detections} alt="After cleanup" /></>}
      {r.verification && <p><strong>{r.verification.message}</strong>{r.verification.matching_details != null && ` (${r.verification.matching_details} matching details)`}</p>}
      {r.status === 'review' && <div className="row">
        <button className="main" onClick={() => decide(r.after_photo ? 'cleaned' : 'open')}>{r.after_photo ? 'Confirm it is clean' : 'Accept report'}</button>
        <button onClick={() => decide(r.after_photo ? 'open' : 'rejected')}>{r.after_photo ? 'Not clean yet' : 'Reject report'}</button>
      </div>}
      {error && <p className="error" role="alert">{error}</p>}
    </section>
  )
}

const Rows = ({ list, onSelect }) => (
  <ol className="list">
    {list.map((r) => (
      <li key={r.id}><button onClick={() => onSelect(r.id)}>
        <b style={{ background: COLORS[level(r)] }}>{r.status === 'review' ? '?' : r.score}</b>
        <span>{title(r)}{r.source === 'camera' && <em className="tag">camera</em>}{r.source === 'whatsapp' && <em className="tag">WhatsApp</em>}{r.simulated && <em className="tag">simulated</em>}<small>{r.status === 'review' ? (r.after_photo ? 'Is this place clean now?' : 'Is this really waste?') : `${r.breakdown[2].why}, ${r.breakdown[1].why}`}</small></span>
      </button></li>
    ))}
  </ol>
)

export default function City({ config }) {
  const [company] = useCompany()
  const { data: reports, error, reload } = useLive(`/reports?company=${company}`, 2000)
  const { data: fleet } = useLive(`/trucks?company=${company}`, 2000)
  const { data: stats } = useLive(`/stats?company=${company}`)
  const { data: cameras } = useLive(`/cameras?company=${company}`, 2000)
  const [selected, setSelected] = useState(null)
  const current = reports?.find((r) => r.id === selected)
  const list = reports?.filter((r) => r.status === 'open') || []
  const decide = reports?.filter((r) => r.status === 'review') || []
  const driving = fleet?.trucks.filter((t) => t.report_id).length || 0

  return (
    <div className="city">
      <Map center={[config.lat, config.lon]} reports={reports || []} cameras={cameras || []} fleet={fleet} selected={selected} onSelect={setSelected} />
      <Sheet openWhen={selected}>
        {error && <p className="error" role="alert">{error}</p>}
        {current ? <Detail key={current.id} report={current} onClose={() => setSelected(null)} reload={reload} /> : <>
          <h1>{company === 'city' ? config.city : config.companies.find((c) => c.id === company).name} today</h1>
          {stats && <p className="lead"><strong>{stats.urgent} urgent</strong> of {stats.open} open places. {stats.cleaned} cleaned, about {stats.removed_kg} kg removed.</p>}
          {fleet?.trucks.length > 0 && <p><a href="#/trucks">{driving ? `${driving} of ${fleet.trucks.length} trucks ${driving === 1 ? 'is' : 'are'} on the way or at a place` : `${fleet.trucks.length} trucks are free`}</a></p>}
          {cameras?.length > 0 && <><h2>Cameras</h2><CameraList cameras={cameras} /></>}
          {decide.length > 0 && <><h2>Your decision is needed</h2><Rows list={decide} onSelect={setSelected} /></>}
          <h2>Most urgent first</h2>
          {reports && !list.length && <p>No open reports. New ones appear here automatically.</p>}
          <Rows list={list} onSelect={setSelected} />
          {company === 'city' && stats?.leaders.length > 0 && <><h2>Top citizens</h2><ol>{stats.leaders.map((l) => <li key={l.reporter}>{l.reporter}: {l.points} points</li>)}</ol></>}
        </>}
      </Sheet>
    </div>
  )
}
