import { CAMERA, useLive } from './api'
import { useCompany } from './Company'

const stateOf = (c) => CAMERA[c.seconds_ago > Math.max(180, 3 * c.check_ms / 1000) ? 'offline' : c.state]
const ago = (s) => s < 60 ? 'now' : s < 3600 ? `${Math.round(s / 60)} min ago` : s < 172800 ? `${Math.round(s / 3600)} h ago` : `${Math.round(s / 86400)} days ago`

export function CameraList({ cameras, company }) {
  return (
    <ul className="list cameras">
      {cameras.map((c) => {
        const s = stateOf(c)
        return <li key={c.place}><b style={{ background: s.color }}>{s.sign}</b><span>{c.name}<small>{s.text}. Last seen {ago(c.seconds_ago)}{company && `. ${c.company_name}`}</small></span></li>
      })}
    </ul>
  )
}

export default function Cameras({ admin }) {
  const [own] = useCompany()
  const { data, error } = useLive(admin ? '/cameras' : `/cameras?company=${own}`, 2000)
  return (
    <main className="page">
      <h1>Cameras</h1>
      <p>A camera reports waste by itself, and confirms when it is gone. The people it finds are blurred before a photo is sent.</p>
      {error && <p className="error" role="alert">{error}</p>}
      {data?.length > 0 && <section className="panel"><CameraList cameras={data} company={admin} /></section>}
      {data && !data.length && <section className="panel">
        <h2>No camera yet</h2>
        {own === 'city' && !admin ? <p>Cameras watch tram and bus stops and vehicles for now, not the streets.</p> : <>
          <p>On the computer next to the camera, start this from the project folder. The camera then appears here by itself.</p>
          <pre>python edge/camera.py --place {own === 'bus' ? 'bus-vehicle-7' : 'tram-la-resistance'} --demo --show</pre>
        </>}
      </section>}
    </main>
  )
}
