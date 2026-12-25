import { useState } from 'react'
import { ArrowRight, Check, Copy, Eye, EyeOff } from 'lucide-react'
import { motion } from 'motion/react'
import { call, useLive } from './api'
import { homeOf, useMe } from './Company'
import Scene from './Scene'
import { Logo } from './Shell'

const query = (k) => new URLSearchParams(location.hash.split('?')[1]).get(k)
const FIELDS = {
  name: { label: 'Your name', autoComplete: 'name', maxLength: 40 },
  email: { label: 'Email', type: 'email', autoComplete: 'email', maxLength: 200 },
  password: { label: 'Password', type: 'password', maxLength: 200 },
}

// The form of every account screen. onStep tells how many fields are filled, so the street beside it gets cleaned meanwhile.
export function Form({ fields, button, fresh, send, onStep }) {
  const [v, setV] = useState({})
  const [show, setShow] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const change = (k, text) => {
    const next = { ...v, [k]: text }
    setV(next)
    onStep?.(Math.round((2 * fields.filter((f) => next[f]).length) / fields.length))
  }
  async function submit(e) {
    e.preventDefault()
    setBusy(true); setError('')
    try { await send(v) } catch (err) { setError(err.message); setBusy(false) }
  }
  return (
    <form onSubmit={submit}>
      {fields.map((k) => {
        const { label, type, ...rest } = FIELDS[k], secret = k === 'password'
        return (
          <div key={k} className="field">
            <label htmlFor={`f-${k}`}>{label}</label>
            <div className="line">
              <input id={`f-${k}`} name={k} type={secret && show ? 'text' : type} required minLength={secret && fresh ? 8 : undefined} {...rest}
                autoComplete={secret ? (fresh ? 'new-password' : 'current-password') : rest.autoComplete} value={v[k] || ''} onChange={(e) => change(k, e.target.value)} />
              {secret && <button type="button" className="plain" aria-label={show ? 'Hide the password' : 'Show the password'} onClick={() => setShow(!show)}>{show ? <EyeOff /> : <Eye />}</button>}
            </div>
            {secret && fresh && <small>At least 8 characters.</small>}
          </div>
        )
      })}
      {error && <p className="error" role="alert">{error}</p>}
      <motion.button className="main wide tall" whileTap={{ scale: 0.97 }} disabled={busy}>{button} <ArrowRight size={22} /></motion.button>
    </form>
  )
}

// A street on one side and the form on the other. Logging in finishes the cleaning, then the space opens.
function Entry({ title, lead, children, ...form }) {
  const { reload } = useMe()
  const [stage, setStage] = useState(0)
  async function send(v) {
    const account = await form.send(v)
    setStage(3)
    await new Promise((r) => setTimeout(r, 1300))
    await reload()
    if (/^#\/(login|register|invite)/.test(location.hash)) location.hash = homeOf(account)
  }
  return (
    <div className="entry">
      <div className="entry-art"><Logo /><Scene stage={stage} /></div>
      <motion.main initial={{ opacity: 0, y: 24 }} animate={{ opacity: 1, y: 0 }} transition={{ type: 'spring', stiffness: 110, damping: 18 }}>
        <h1>{title}</h1>
        {lead && <p className="lead">{lead}</p>}
        <Form {...form} send={send} onStep={setStage} />
        {children}
      </motion.main>
    </div>
  )
}

const Already = ({ account }) => (
  <main className="narrow"><Logo /><h1 className="gap">You are logged in as {account.name}</h1><a className="button main" href={homeOf(account)}>Continue</a><a className="button" href="#/account">Your account</a></main>
)

// Also shown in place of a closed space: after the login, that space opens by itself.
export function Login({ space }) {
  return (
    <Entry title={space ? `${space}: log in` : 'Welcome back'} fields={['email', 'password']} button="Log in" send={(v) => call('/login', v)}>
      {space ? <p>No account yet? Employees get a personal invitation link from the admin.</p> : <p>New here? <a href="#/register">Create an account</a></p>}
      <p className="hint">Password forgotten? We cannot send emails yet. Employees can ask the admin for a new invitation.</p>
    </Entry>
  )
}

export function LoginPage() {
  const { account } = useMe()
  const [before] = useState(account) // not the account that this very form opens
  return before ? <Already account={before} /> : <Login />
}

export function Register() {
  const { account, locked } = useMe()
  const [before] = useState(account)
  const [closed] = useState(locked)
  const admin = query('admin') !== null
  if (before) return <Already account={before} />
  if (admin && closed) return <Login space="Admin" />
  return (
    <Entry title={admin ? 'Create the admin account' : 'Create your account'} fields={['name', 'email', 'password']} fresh button={admin ? 'Create and close every space' : 'Create account'}
      lead={admin ? 'From then on, every space needs a login. You invite the employees.' : 'Your points stay yours, even on a new phone. The points already on this phone come with you.'}
      send={(v) => call('/register', { ...v, admin })}>
      {!admin && <><p>Already have one? <a href="#/login">Log in</a></p>
        <p className="hint">We keep your name, email, reports and points. You can delete your account at any time.</p></>}
    </Entry>
  )
}

export function Invite() {
  return (
    <Entry title="Choose your password" lead="You were invited to a Houmti space. After this, it opens." fields={['password']} fresh button="Open my space" send={(v) => call('/invite', { ...v, code: query('code') || '' })} />
  )
}

export function Account({ config }) {
  const { account, reload } = useMe()
  const [sure, setSure] = useState(false)
  if (!account) return <main className="narrow"><h1>You are not logged in</h1><a className="button main" href="#/login">Log in</a></main>
  const leave = async () => { location.hash = '#/'; await reload() }
  const space = { citizen: 'Citizen', admin: 'Admin of Houmti' }[account.role] || config.companies.find((c) => c.id === account.role)?.name
  return (
    <main className="narrow">
      <h1>{account.name}</h1>
      <dl className="rules">
        <div><dt>Email</dt><dd>{account.email}</dd></div>
        <div><dt>Space</dt><dd>{space}</dd></div>
      </dl>
      <button className="main wide gap" onClick={() => call('/logout', {}).then(leave)}>Log out</button>
      <section className="panel">
        <h2>Delete my account</h2>
        <p>Your name, email, points and tickets are deleted for good. The places you reported stay on the map, without any link to you.</p>
        {sure ? <Form fields={['email', 'password']} button="Delete for good" send={(v) => call('/me/delete', v).then(leave)} /> : <button onClick={() => setSure(true)}>Delete my account</button>}
      </section>
    </main>
  )
}

export function Team({ config }) {
  const { account, locked } = useMe()
  const { data, error, reload } = useLive('/team')
  const [v, setV] = useState({ name: '', email: '', role: 'city' })
  const [link, setLink] = useState(null)
  const [copied, setCopied] = useState(false)
  const [problem, setProblem] = useState('')
  if (!locked) return (
    <main className="page slim">
      <h1>Team</h1>
      <p className="lead">There are no accounts yet, so anybody with the address can open every space. That is fine for a demo on your own computer, not on the internet.</p>
      <a className="button main fit" href="#/register?admin">Create the admin account</a>
      <p className="hint">It can be created once, only on the computer that runs the server.</p>
    </main>
  )
  async function invite(e) {
    e.preventDefault()
    setProblem(''); setCopied(false)
    try { const r = await call('/team', v); setLink({ name: v.name, days: r.days, url: location.origin + r.path }); setV({ ...v, name: '', email: '' }); reload() } catch (err) { setProblem(err.message) }
  }
  const remove = (p) => confirm(`Remove ${p.name}? This person can no longer log in.`) && call(`/team/${p.id}/remove`, {}).then(reload, (e) => setProblem(e.message))
  const field = (k) => ({ value: v[k], onChange: (e) => setV({ ...v, [k]: e.target.value }) })
  return (
    <main className="page slim">
      <h1>Team</h1>
      {(error || problem) && <p className="error" role="alert">{problem || error}</p>}
      {data && <ul className="list people">{data.people.map((p) => (
        <li key={p.id}><span>{p.name}<small>{p.space}, {p.email}{p.waiting && '. Invited, not opened yet'}</small></span>{p.id === account?.id ? <em className="tag">you</em> : <button onClick={() => remove(p)}>Remove</button>}</li>
      ))}</ul>}
      {data && <p className="hint">{data.citizens} {data.citizens === 1 ? 'citizen has' : 'citizens have'} an account too. They register themselves.</p>}
      <section className="panel">
        <h2>Invite somebody</h2>
        <form onSubmit={invite}>
          <label className="field">Name<input required maxLength={40} autoComplete="off" {...field('name')} /></label>
          <label className="field">Email<input required type="email" maxLength={200} autoComplete="off" {...field('email')} /></label>
          <label className="field">Space<select {...field('role')}>{config.companies.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}<option value="admin">Admin: everything</option></select></label>
          <button className="main">Create the invitation link</button>
        </form>
        {link && (
          <motion.div className="invited" initial={{ opacity: 0, y: 16 }} animate={{ opacity: 1, y: 0 }} role="status">
            <p><strong>Send this link to {link.name}.</strong> It works once, for {link.days} days. We do not send it for you.</p>
            <code>{link.url}</code>
            <button onClick={() => navigator.clipboard.writeText(link.url).then(() => setCopied(true), () => setProblem('Copy the link by hand.'))}>{copied ? <Check size={20} /> : <Copy size={20} />} {copied ? 'Copied' : 'Copy'}</button>
          </motion.div>
        )}
      </section>
    </main>
  )
}
