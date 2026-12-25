import { useEffect, useState } from 'react'
import { qr, useLive } from './api'
import { useCompany } from './Company'

// Printable signs: one QR code per stop or vehicle, so a report always reaches the right company.
export default function Signs({ config }) {
  const [company] = useCompany()
  const [text, setText] = useState('')
  const [chosen, setChosen] = useState([])
  const { data: places } = useLive(`/places?company=${company}&q=${encodeURIComponent(text)}`, 600000)
  useEffect(() => setChosen([]), [company])
  const toggle = (p) => setChosen((c) => c.some((x) => x.id === p.id) ? c.filter((x) => x.id !== p.id) : [...c, p])
  const local = ['localhost', '127.0.0.1'].includes(location.hostname)

  if (company === 'city') return (
    <main className="narrow"><h1>QR codes to print</h1><p>The city has no stops, so citizens mark the street on the map. Choose {config.companies.filter((c) => c.id !== 'city').map((c) => c.name).join(' or ')} to print signs for their stops.</p></main>
  )

  return (
    <main className="narrow signs">
      <div className="noprint">
        <h1>QR codes to print</h1>
        {local && <p className="notice">You opened the app on this computer (localhost), so a phone cannot open these codes. Open the app with its public address before printing.</p>}
        <label className="field">Find a stop or vehicle<input value={text} maxLength={80} onChange={(e) => setText(e.target.value)} /></label>
        <div className="choices">
          {places?.map((p) => <label key={p.id} className="check"><input type="checkbox" checked={chosen.some((x) => x.id === p.id)} onChange={() => toggle(p)} /> {p.name}</label>)}
          {places && !places.length && <p>No stop with this name.</p>}
        </div>
        <button className="main" disabled={!chosen.length} onClick={() => print()}>{chosen.length ? `Print ${chosen.length} ${chosen.length === 1 ? 'sign' : 'signs'}` : 'Choose at least one stop'}</button>
      </div>
      {chosen.map((p) => (
        <section key={p.id} className="sign">
          <img className="sign-logo" src="/wordmark.svg" alt="Houmti" />
          <p className="big">Waste here?</p>
          <img className="qr" src={qr(`/#/report?place=${p.id}`)} alt={`QR code for ${p.name}`} />
          <p className="big">{p.name}</p>
          <p>Scan and take a photo. When the place is clean, you win points for a free ride.</p>
          <small>Example for {p.company_name}</small>
        </section>
      ))}
    </main>
  )
}
