import { Building2, Camera, ChartColumn, House, ListChecks, Map, QrCode, ShieldCheck, Sparkles, Ticket, Truck, UserRound, Users, Video } from 'lucide-react'
import { motion } from 'motion/react'
import { useCompany, useMe } from './Company'

const CITIZEN = [['report', 'Report', Camera], ['mine', 'My reports', ListChecks], ['rides', 'Free rides', Ticket]]
const COMPANY = [['city', 'Map', Map], ['trucks', 'Trucks', Truck], ['route', 'Cleaning', Sparkles], ['cameras', 'Cameras', Video], ['stats', 'Results', ChartColumn], ['signs', 'QR signs', QrCode]]
const ADMIN = [['admin', 'Overview', House], ['admin-reports', 'Reports', ListChecks], ['admin-cameras', 'Cameras', Video], ['admin-rewards', 'Rewards', Ticket], ['admin-team', 'Team', Users]]

export const Logo = ({ light }) => <a href="#/" className="logo" aria-label="Houmti, start page"><img src={light ? '/mark-light.svg' : '/mark.svg'} alt="" /><img src={light ? '/wordmark-light.svg' : '/wordmark.svg'} alt="" /></a>

// The first letter of the name once logged in, else a way to log in.
export function MeButton() {
  const { account } = useMe()
  return account
    ? <a className="me" href="#/account" aria-label={`Your account, ${account.name}`}><b>{account.name[0].toUpperCase()}</b></a>
    : <a className="me" href="#/login"><UserRound size={20} /> Log in</a>
}

// One menu: a floating bar near the thumb on phones, a list on computers. The lime shape slides to the open page.
function Tabs({ items, page }) {
  return (
    <nav className="tabs" aria-label="Main">
      {items.map(([k, label, Icon]) => (
        <a key={k} href={`#/${k}`} aria-current={k === page ? 'page' : undefined}>
          {k === page && <motion.i layoutId="tab" className="here" transition={{ type: 'spring', stiffness: 420, damping: 34 }} />}
          <Icon size={22} /><span>{label}</span>
        </a>
      ))}
    </nav>
  )
}

const Enter = ({ id, children }) => <motion.div key={id} className="enter" initial={{ opacity: 0, y: 14 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.28, ease: [0.2, 0.8, 0.2, 1] }}>{children}</motion.div>

export function CitizenShell({ page, children }) {
  return (
    <div className="citizen">
      <header className="top noprint"><Logo /><Tabs items={CITIZEN} page={page} /><MeButton /></header>
      <Enter id={page}>{children}</Enter>
    </div>
  )
}

export function StaffShell({ config, page, admin, children }) {
  const { account } = useMe()
  const [company, setCompany, fixed] = useCompany()
  const name = config.companies.find((c) => c.id === company).name
  return (
    <div className="staff">
      <header className="side-nav noprint">
        <Logo light />
        {admin ? <p className="who"><ShieldCheck size={20} /> Admin</p> : fixed ? <p className="who"><Building2 size={20} /> {name}</p> : (
          <label className="who"><span className="sr">Company</span><Building2 size={20} />
            <select value={company} onChange={(e) => setCompany(e.target.value)}>
              {config.companies.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
            </select>
          </label>
        )}
        <Tabs items={admin ? ADMIN : COMPANY} page={page} />
        <div className="foot">
          {!admin && <p>Example, not a partner.</p>}
          {!admin && account?.role === 'admin' && <a className="toadmin" href="#/admin"><ShieldCheck size={20} /><span>Back to admin</span></a>}
          {account && <a href="#/account" className="me"><b>{account.name[0].toUpperCase()}</b><span>{account.name}</span></a>}
        </div>
      </header>
      <div className="work"><Enter id={page + (admin ? 'admin' : company)}>{children}</Enter></div>
    </div>
  )
}
