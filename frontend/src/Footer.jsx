import { motion } from 'motion/react'
import { useMe } from './Company'
import { Tram } from './Scene'

const LINKS = [
  ['Citizens', [['#/report', 'Report waste'], ['#/mine', 'My reports'], ['#/rides', 'Free rides']]],
  ['Teams', [['#/city', 'Company space'], ['#/admin', 'Admin'], ['#/live', 'Truck AI demo']]],
]

// The city at night: its outline grows out of the dark ground, and the last tram passes in front.
const Skyline = () => (
  <svg className="skyline" viewBox="0 150 1200 218" preserveAspectRatio="xMidYMax slice" aria-hidden="true">
    <g fill="#0f2a20">
      <path d="M0 370V262H74V236H150V282H226V250H300V290H372V226H388V196H396L403 170 410 196H418V226H436V290H520V244H600V272H660V230H742V286H820V256H904V232H978V280H1050V246H1130V268H1200V370Z" />
      {[[262, 0.75], [690, 0.75], [1016, 0.8]].map(([x, s]) => <g key={x} transform={`translate(${x} 300) scale(${s})`}><path d="M-4 0C-2-40-4-70 2-104H7C4-70 8-40 6 0Z" />{[-64, -26, 12, 52, 96, 150, 200].map((a) => <path key={a} d="M0 0C18-16 42-16 60 4 40-4 20-2 0 0Z" transform={`translate(5 -104) rotate(${a})`} />)}</g>)}
    </g>
    {[[28, 280], [98, 256], [176, 300], [330, 308], [548, 264], [572, 288], [684, 252], [708, 276], [852, 276], [930, 254], [1078, 268], [1154, 290]].map(([x, y], k) => (
      <motion.rect key={x} x={x} y={y} width="12" height="16" rx="6" fill="#f9d65c" initial={{ opacity: 0.15 }} whileInView={{ opacity: [0.15, 1, 1, 0.15] }} transition={{ duration: 7, repeat: Infinity, delay: (k * 1.7) % 6, times: [0, 0.06, 0.8, 1] }} />
    ))}
    <Tram />
    <path d="M0 366H1200" stroke="#93ca32" strokeWidth="4" />
  </svg>
)

export default function Footer() {
  const { account } = useMe()
  return (
    <footer className="end">
      <Skyline />
      <div className="dark">
        <div className="wrap">
          <p className="bye">See you on<br />a clean street.</p>
          <nav aria-label="Footer">
            {LINKS.map(([name, links]) => <div key={name}><h2>{name}</h2>{links.map(([to, text]) => <a key={to} href={to}>{text}</a>)}</div>)}
            <div><h2>Account</h2>{account ? <a href="#/account">{account.name}</a> : <><a href="#/login">Log in</a><a href="#/register">Create an account</a></>}</div>
          </nav>
          <p className="giant" aria-hidden="true">{[...'Houmti'].map((c, k) => <motion.span key={k} className={k > 3 ? 'back' : ''} initial={{ y: '70%', opacity: 0 }} whileInView={{ y: 0, opacity: 1 }} viewport={{ once: true }} transition={{ type: 'spring', stiffness: 140, damping: 14, delay: k * 0.05 }}>{c}</motion.span>)}</p>
          <div className="small">
            <p>The City of Casablanca, Casatramway and Alsa are examples, not partners.</p>
            <p>Stops and maps: <a href="https://www.openstreetmap.org/copyright">OpenStreetMap contributors</a>. Training photos: <a href="https://zenodo.org/records/14711706">GBS by Liwen Yang, CC BY 4.0</a>.</p>
          </div>
        </div>
      </div>
    </footer>
  )
}
