import { useState } from 'react'
import NumberFlow from '@number-flow/react'
import { useLive } from './api'
import { useCompany } from './Company'

const SERIES = [['reported', 'Reported'], ['cleaned', 'Cleaned']]
const time = (h) => h == null ? 'No cleanup yet' : h < 1 ? `${Math.max(1, Math.round(h * 60))} min` : h < 48 ? `${h} h` : `${(h / 24).toFixed(1)} days`
const monthName = (y, m) => new Date(y, m - 1, 1).toLocaleDateString('en-GB', { month: 'long', year: 'numeric' })

function Days({ days, name }) {
  const [over, setOver] = useState(null)
  const most = Math.max(...days.flatMap((d) => [d.reported, d.cleaned]))
  const step = [1, 2, 5, 10, 20, 50, 100, 200, 500].find((s) => most / s <= 4) || 1000
  const top = Math.max(step, Math.ceil(most / step) * step)
  const ticks = Array.from({ length: top / step + 1 }, (_, k) => k * step)
  const d = over != null && days[over]
  return (
    <section className="panel">
      <h2>Reported and cleaned places per day</h2>
      <div className="legend">{SERIES.map(([k, label]) => <span key={k}><i style={{ background: `var(--${k})` }} />{label}</span>)}</div>
      <div className="plot" onMouseLeave={() => setOver(null)}>
        {ticks.map((t) => <div key={t} className="grid" style={{ bottom: `${(t / top) * 100}%` }}><span>{t}</span></div>)}
        <div className="columns">
          {days.map((x, k) => (
            <button key={x.day} type="button" className="day" aria-label={`${x.day} ${name}: ${x.reported} reported, ${x.cleaned} cleaned`}
              onMouseEnter={() => setOver(k)} onFocus={() => setOver(k)} onBlur={() => setOver(null)}>
              {SERIES.map(([s]) => <i key={s} style={{ height: `${(x[s] / top) * 100}%`, background: `var(--${s})` }} />)}
              {(x.day === 1 || x.day % 5 === 0) && <span>{x.day}</span>}
            </button>
          ))}
        </div>
        {d && <div className="tip" style={{ left: `${Math.min(88, Math.max(12, ((over + 0.5) / days.length) * 100))}%` }}>{d.day} {name}<br />{d.reported} reported, {d.cleaned} cleaned</div>}
      </div>
      <details className="noprint">
        <summary>Show as a table</summary>
        <table className="table">
          <thead><tr><th>Day</th><th>Reported</th><th>Cleaned</th></tr></thead>
          <tbody>{days.filter((x) => x.reported || x.cleaned).map((x) => <tr key={x.day}><td>{x.day} {name}</td><td>{x.reported}</td><td>{x.cleaned}</td></tr>)}</tbody>
        </table>
      </details>
    </section>
  )
}

export default function Stats({ config }) {
  const [company] = useCompany()
  const today = new Date()
  const [back, setBack] = useState(0)
  const shown = new Date(today.getFullYear(), today.getMonth() - back, 1)
  const [year, month] = [shown.getFullYear(), shown.getMonth() + 1]
  const { data: s, error } = useLive(`/summary?company=${company}&year=${year}&month=${month}`, 10000)
  const name = monthName(year, month)
  const ready = s && s.year === year && s.month === month
  const tiles = ready && [
    ['Reported', s.reported, s.by_camera ? `${s.by_camera} found by cameras, ${s.reported - s.by_camera} by citizens` : 'All by citizens'],
    ['Cleaned', s.cleaned, `About ${s.removed_kg} kg removed (estimate)`],
    ['Usual time to clean', time(s.median_hours), 'Half of the places were faster'],
    [s.current ? 'Still waiting' : 'Waiting at month end', s.left, s.late == null ? '' : s.late ? `${s.late} urgent for more than ${s.late_hours} h` : 'No urgent place is late'],
  ]
  return (
    <main className="page stats">
      <img className="onlyprint letterhead" src="/wordmark.svg" alt="Houmti" />
      <h1>{config.companies.find((c) => c.id === company).name}: results</h1>
      <p className="onlyprint">Monthly report, {name}. Printed {today.toLocaleDateString('en-GB')} from Houmti.</p>
      <div className="month noprint">
        <button onClick={() => setBack(back + 1)} aria-label="Month before">←</button>
        <strong aria-live="polite">{name}</strong>
        <button onClick={() => setBack(back - 1)} disabled={!back} aria-label="Month after">→</button>
        <button className="print" disabled={!ready} onClick={() => print()}>Print or save as PDF</button>
      </div>
      {error && <p className="error" role="alert">{error}</p>}
      {ready && !s.total && <p>Nothing was reported in {name}.</p>}
      {ready && s.total > 0 && <>
        {s.simulated > 0 && <p className="place">{s.simulated === s.total ? 'All' : s.simulated} of these {s.total} reports are simulated for the demo. They are not real waste.</p>}
        <dl className="tiles">{tiles.map(([label, value, note]) => <div key={label}><dt>{label}</dt><dd><b>{typeof value === 'number' ? <NumberFlow value={value} /> : value}</b><small>{note}</small></dd></div>)}</dl>
        <Days days={s.days} name={shown.toLocaleDateString('en-GB', { month: 'long' })} />
        {s.worst.length > 0 && <section className="panel">
          <h2>Places reported most often</h2>
          <table className="table">
            <thead><tr><th>Place</th><th>Reports</th><th>Not clean yet</th></tr></thead>
            <tbody>{s.worst.map((w) => <tr key={w.name}><td>{w.name}</td><td>{w.reports}</td><td>{w.open}</td></tr>)}</tbody>
          </table>
        </section>}
        {s.cleaned > 0 && <section className="panel">
          <h2>Who confirmed the cleanups</h2>
          <table className="table"><tbody>
            <tr><td>AI, from photos before and after</td><td>{s.proof.ai}</td></tr>
            <tr><td>A person, when the AI was not sure</td><td>{s.proof.person}</td></tr>
            {s.proof.simulated > 0 && <tr><td>Nobody, simulated for the demo</td><td>{s.proof.simulated}</td></tr>}
          </tbody></table>
        </section>}
      </>}
    </main>
  )
}
