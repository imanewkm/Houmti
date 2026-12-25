import { useState } from 'react'
import NumberFlow from '@number-flow/react'
import { COLORS, call, level, title, useLive } from './api'
import { Detail } from './City'

const hours = (h) => h == null ? '–' : h < 48 ? `${h} h` : `${(h / 24).toFixed(1)} days`
const sum = (rows, k) => rows.reduce((a, r) => a + (r[k] || 0), 0)
const openSpace = (id) => { localStorage.setItem('company', id); dispatchEvent(new Event('space')); location.hash = '#/city' }

const Tiles = ({ tiles }) => <dl className="tiles">{tiles.map(([label, value, note]) => <div key={label}><dt>{label}</dt><dd><b>{typeof value === 'number' ? <NumberFlow value={value} /> : value}</b><small>{note}</small></dd></div>)}</dl>

export function Admin() {
  const { data, error } = useLive('/admin')
  if (!data) return <main className="page"><p>{error || 'Loading…'}</p></main>
  const c = data.companies, s = data.system
  const checks = [
    ['Waste model', s.trained, s.trained ? s.model : 'Not installed, a general model is used'],
    ['Cameras', s.cameras > 0 && s.cameras === s.cameras_on, s.cameras ? `${s.cameras_on} of ${s.cameras} connected` : 'None yet'],
    ['Accounts', s.accounts, s.accounts ? 'On: every space needs a login' : <>Off: anyone with the address can open every space. <a href="#/admin-team">Turn on</a></>],
    ['Camera key', s.camera_key, s.camera_key ? 'On' : 'Off: only a camera on this computer is accepted'],
    ['Public address', !!s.public_url, s.public_url || 'Not set: phones may not be able to open the QR codes'],
  ]
  return (
    <main className="page">
      <h1>All companies</h1>
      {data.simulated > 0 && <p className="place">{data.simulated} of {data.total} reports are simulated for the demo. They are not real waste.</p>}
      <Tiles tiles={[
        ['Waiting for cleaning', sum(c, 'waiting'), 'All companies together'],
        ['Urgent and late', sum(c, 'late'), `Waiting more than ${data.late_hours} h`],
        ['Need a decision', sum(c, 'review'), 'The AI was not sure'],
        ['Cleaned this month', sum(c, 'cleaned'), `${sum(c, 'reported')} reported this month`],
      ]} />
      {sum(c, 'review') > 0 && <p><a className="button main fit" href="#/admin-reports?status=review">Decide now</a></p>}
      <section className="panel">
        <h2>This month by company</h2>
        <div className="scroll"><table className="table">
          <thead><tr><th>Company</th><th>Reported</th><th>Cleaned</th><th>Waiting now</th><th>Late now</th><th>Usual time</th></tr></thead>
          <tbody>{c.map((r) => <tr key={r.id}><td><button className="link" onClick={() => openSpace(r.id)}>{r.name}</button></td><td>{r.reported}</td><td>{r.cleaned}</td><td>{r.waiting}</td><td>{r.late}</td><td>{hours(r.median_hours)}</td></tr>)}</tbody>
        </table></div>
      </section>
      <section className="panel">
        <h2>Is the system ready?</h2>
        <ul className="list cameras">{checks.map(([name, ok, text]) => <li key={name}><b style={{ background: ok ? COLORS.done : COLORS.mid }}>{ok ? '✓' : '!'}</b><span>{name}<small>{text}</small></span></li>)}</ul>
      </section>
    </main>
  )
}

const STATUS = { open: 'Waiting', review: 'Needs a decision', cleaned: 'Clean' }

export function AdminReports({ config }) {
  const { data, error, reload } = useLive('/reports')
  const [status, setStatus] = useState(new URLSearchParams(location.hash.split('?')[1]).get('status') || '')
  const [company, setCompany] = useState('')
  const [text, setText] = useState('')
  const [open, setOpen] = useState(null)
  const [problem, setProblem] = useState('')
  const current = data?.find((r) => r.id === open)
  const rows = (data || []).filter((r) => (!status || r.status === status) && (!company || r.company === company)
    && `${title(r)} ${r.reporter}`.toLowerCase().includes(text.trim().toLowerCase()))
  const move = (to) => call(`/reports/${current.id}/move`, { company: to }).then(() => { setProblem(''); reload() }, (e) => setProblem(e.message))

  if (current) return (
    <main className="page slim">
      <Detail key={current.id} report={current} onClose={() => setOpen(null)} reload={reload} />
      {current.status !== 'cleaned' && <label className="field">Responsible company
        <select value={current.company} onChange={(e) => move(e.target.value)}>{config.companies.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select>
        <small>Change it when the automatic choice was wrong.</small></label>}
      {problem && <p className="error" role="alert">{problem}</p>}
    </main>
  )
  return (
    <main className="page">
      <h1>Reports</h1>
      <div className="filters">
        <select aria-label="Status" value={status} onChange={(e) => setStatus(e.target.value)}><option value="">Every status</option>{Object.entries(STATUS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select>
        <select aria-label="Company" value={company} onChange={(e) => setCompany(e.target.value)}><option value="">Every company</option>{config.companies.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select>
        <input aria-label="Search a place, number or nickname" placeholder="Place, number or nickname" value={text} onChange={(e) => setText(e.target.value)} />
      </div>
      {error && <p className="error" role="alert">{error}</p>}
      {data && !rows.length && <p>No report matches. Change the filters above.</p>}
      {rows.length > 0 && <section className="panel scroll"><table className="table">
        <thead><tr><th>Place</th><th className="left wideonly">Company</th><th className="left">Status</th><th>Risk</th></tr></thead>
        <tbody>{rows.map((r) => (
          <tr key={r.id}>
            <td><button className="link" onClick={() => setOpen(r.id)}>{title(r)}</button>{r.source === 'camera' && <em className="tag">camera</em>}{r.simulated && <em className="tag">simulated</em>}</td>
            <td className="left wideonly">{r.company_name}</td>
            <td className="left nowrap"><i className="state" style={{ background: COLORS[level(r)] }} />{STATUS[r.status]}</td>
            <td>{r.status === 'open' ? r.score : '–'}</td>
          </tr>
        ))}</tbody>
      </table></section>}
    </main>
  )
}

export function AdminRewards() {
  const { data, error } = useLive('/admin')
  if (!data) return <main className="page"><p>{error || 'Loading…'}</p></main>
  const { points, rules } = data
  return (
    <main className="page">
      <h1>Rewards</h1>
      <Tiles tiles={[
        ['People with points', points.wallets, 'One wallet per account, or per phone without an account'],
        ['Points won', points.won, 'The place was really cleaned'],
        ['Points waiting', points.waiting, 'The place is not clean yet'],
      ]} />
      <section className="panel">
        <h2>Free rides in the last 30 days</h2>
        <table className="table">
          <thead><tr><th>Company</th><th>Given</th><th>Used</th><th>Limit</th></tr></thead>
          <tbody>{data.companies.filter((c) => c.tickets).map((c) => <tr key={c.id}><td>{c.name}</td><td>{c.tickets.given}</td><td>{c.tickets.used}</td><td>{c.tickets.limit}</td></tr>)}</tbody>
        </table>
      </section>
      <section className="panel">
        <h2>The rules now</h2>
        <table className="table"><tbody>
          <tr><td>A report, once the place is clean</td><td>{rules.report} points</td></tr>
          <tr><td>Confirming somebody else's report</td><td>{rules.confirm} points</td></tr>
          <tr><td>A camera found it first</td><td>0 points</td></tr>
          <tr><td>Rewarded reports per person and day</td><td>{rules.daily}</td></tr>
          <tr><td>One free ride</td><td>{rules.ticket} points</td></tr>
        </tbody></table>
        <p className="hint">These are our examples, to be agreed with each company.</p>
      </section>
    </main>
  )
}
