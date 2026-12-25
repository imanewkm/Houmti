import { useEffect, useState } from 'react'
import { Form } from './Account'
import { call } from './api'
import { mayOpen, useMe } from './Company'

// Opened by the inspector, who scans the citizen's ticket.
export default function Check() {
  const me = useMe()
  const [code] = useState(() => new URLSearchParams(location.hash.split('?')[1]).get('code') || '')
  const [ticket, setTicket] = useState(null)
  const [error, setError] = useState('')
  const [accepted, setAccepted] = useState(false)
  useEffect(() => { call('/tickets/look', { code }).then(setTicket, (e) => setError(e.message)) }, [code])
  const use = () => call('/tickets/use', { code }).then((t) => { setTicket(t); setAccepted(true) }, (e) => setError(e.message))

  return (
    <main className="narrow">
      <h1>Ticket check</h1>
      {error && <p className="error" role="alert">{error}</p>}
      {accepted && <p className="result verified" role="status">Valid. One ride with {ticket.company_name}.</p>}
      {ticket && !accepted && !error && (ticket.used
        ? <p className="result" role="status">Already used on {new Date(ticket.used * 1000).toLocaleString()}.</p>
        : <><p className="lead">One ride with <strong>{ticket.company_name}</strong>, not used yet.</p>
          {mayOpen(me, ticket.company) ? <button className="main wide" onClick={use}>Accept this ticket</button>
            : me.account ? <p>Only an inspector of {ticket.company_name} can accept it.</p>
              : <><h2>Inspector of {ticket.company_name}: log in</h2><Form fields={['email', 'password']} button="Log in" send={(v) => call('/login', v).then(me.reload)} /></>}
          <p className="hint">A ticket can be accepted only once.</p></>)}
    </main>
  )
}
