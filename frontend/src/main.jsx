import { StrictMode, useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import '@fontsource-variable/rubik'
import { MotionConfig } from 'motion/react'
import { Account, Invite, Login, LoginPage, Register, Team } from './Account'
import { Admin, AdminReports, AdminRewards } from './Admin'
import { useLive } from './api'
import Cameras from './Cameras'
import Check from './Check'
import City from './City'
import { Me, homeOf, mayOpen, useCompany, useMe } from './Company'
import Live from './Live'
import Mine from './Mine'
import Report from './Report'
import Rides from './Rides'
import Route from './Route'
import { CitizenShell, Logo, MeButton, StaffShell } from './Shell'
import Signs from './Signs'
import Stats from './Stats'
import Trucks from './Trucks'
import Welcome from './Welcome'
import './style.css'

const CITIZEN = { report: Report, mine: Mine, rides: Rides, check: Check }
const COMPANY = { city: City, trucks: Trucks, route: Route, cameras: Cameras, stats: Stats, signs: Signs }
const ADMIN = { admin: Admin, 'admin-reports': AdminReports, 'admin-cameras': Cameras, 'admin-rewards': AdminRewards, 'admin-team': Team }
const ENTRY = { login: LoginPage, register: Register, invite: Invite }
const read = () => location.hash.slice(2).split('?')[0]

// The screens of a company or of the admin, closed for everybody else.
function Space({ config, page, admin, Page, notice }) {
  const me = useMe()
  const [company] = useCompany()
  const name = admin ? 'Admin' : config.companies.find((c) => c.id === company).name
  if (!mayOpen(me, admin ? 'admin' : company)) return me.account ? (
    <main className="narrow"><Logo /><h1 className="gap">This space is not yours</h1><p>You are logged in as {me.account.name}. Only people invited by the admin can open it.</p><a className="button main" href={homeOf(me.account)}>Go to your space</a></main>
  ) : <Login space={name} />
  return <StaffShell config={config} page={page} admin={admin}>{notice}<Page key={page} config={config} admin={admin} /></StaffShell>
}

function App() {
  const [page, setPage] = useState(read)
  const { data: config, error } = useLive('/config', 60000)
  const { data: who, reload } = useLive('/me', 60000)
  useEffect(() => {
    const f = () => { setPage(read()); scrollTo(0, 0) }
    addEventListener('hashchange', f)
    addEventListener('me', reload)
    return () => { removeEventListener('hashchange', f); removeEventListener('me', reload) }
  }, [reload])
  if (!config || !who) return <main className="narrow"><p>{error || 'Loading…'}</p></main>

  const me = { ...who, reload }
  const notice = !config.trained && <p className="notice">Our waste model is not installed yet. A general stand-in model is used for now, so results are limited.</p>
  const screen = () => {
    if (ENTRY[page]) { const Page = ENTRY[page]; return <Page key={page} /> }
    if (CITIZEN[page]) { const Page = CITIZEN[page]; return <CitizenShell page={page}>{notice}<Page config={config} /></CitizenShell> }
    if (page === 'account') return who.account && who.account.role !== 'citizen'
      ? <StaffShell config={config} page={page} admin={who.account.role === 'admin'}><Account config={config} /></StaffShell>
      : <CitizenShell page={page}><Account config={config} /></CitizenShell>
    // Everybody may watch the comparison: the home page links to it.
    if (page === 'live') return who.account && who.account.role !== 'citizen' ? <StaffShell config={config} page="trucks"><Live /></StaffShell> : <><header className="top"><Logo /><MeButton /></header><Live /></>
    const Page = COMPANY[page] || ADMIN[page]
    return Page ? <Space config={config} page={page} admin={!!ADMIN[page]} Page={Page} notice={notice} /> : <Welcome config={config} />
  }
  return <Me.Provider value={me}>{screen()}</Me.Provider>
}

createRoot(document.getElementById('root')).render(<StrictMode><MotionConfig reducedMotion="user"><App /></MotionConfig></StrictMode>)
