import { AnimatePresence, motion } from 'motion/react'

const SKIN = ['#c99f7f', '#b98d6e', '#d8b296', '#a87d60']

// A camera at a stop. at: 0 a person walks by, 1 the bag stays, 2 it is reported. The person is drawn as the AI sends people: blurred.
export default function Watch({ at }) {
  return (
    <svg viewBox="0 0 700 440" role="img" aria-label="A camera at a tram stop notices a forgotten bag">
      <path d="M0 396H700" stroke="#193329" strokeWidth="8" strokeLinecap="round" />
      <motion.path d="M214 92L700 250V396H120Z" fill="#fff" initial={false} animate={{ opacity: at ? [0.5, 0.75, 0.5] : 0.4 }} transition={{ duration: 1.6, repeat: at ? Infinity : 0 }} />
      <path d="M60 396V70H330" fill="none" stroke="#193329" strokeWidth="12" strokeLinecap="round" strokeLinejoin="round" />
      <path d="M40 62H350" stroke="#057a45" strokeWidth="22" strokeLinecap="round" />
      <path d="M84 330H196M100 330V396M180 330V396" stroke="#193329" strokeWidth="10" strokeLinecap="round" />
      <motion.g style={{ originX: '20%', originY: '20%' }} animate={{ rotate: [0, 7, 0, -5, 0] }} transition={{ duration: 7, repeat: Infinity, ease: 'easeInOut' }}>
        <rect x="170" y="84" width="76" height="36" rx="9" fill="#193329" /><circle cx="236" cy="102" r="11" fill="#fff" />
        <motion.circle cx="186" cy="102" r="5" fill="#e0482f" animate={{ opacity: [1, 0.2, 1] }} transition={{ duration: 1.2, repeat: Infinity }} />
      </motion.g>
      <motion.g key={at ? 'gone' : 'walk'} initial={{ x: at ? 560 : 300 }} animate={{ x: at ? 900 : 560 }} transition={{ duration: at ? 1.4 : 3.4, ease: 'linear' }}>
        <motion.g animate={{ y: [0, -5, 0] }} transition={{ duration: 0.5, repeat: Infinity }}>
          <motion.path d="M0 320L-18 394" stroke="#193329" strokeWidth="18" strokeLinecap="round" style={{ originX: '100%', originY: '0%' }} animate={{ rotate: [-18, 22, -18] }} transition={{ duration: 1, repeat: Infinity }} />
          <motion.path d="M4 320L22 394" stroke="#193329" strokeWidth="18" strokeLinecap="round" style={{ originX: '0%', originY: '0%' }} animate={{ rotate: [22, -18, 22] }} transition={{ duration: 1, repeat: Infinity }} />
          <rect x="-26" y="226" width="56" height="104" rx="20" fill="#257de0" />
          {Array.from({ length: 16 }, (_, k) => <rect key={k} x={-24 + (k % 4) * 13} y={168 + Math.floor(k / 4) * 13} width="13.5" height="13.5" fill={SKIN[(k * 7 + Math.floor(k / 4)) % 4]} />)}
        </motion.g>
      </motion.g>
      <motion.g initial={false} animate={at ? { scale: 1, opacity: 1 } : { scale: 0.9, opacity: 1 }} style={{ originX: '50%', originY: '100%' }}>
        <path d="M424 392C410 352 434 328 452 322L446 302H478L472 322C492 328 514 352 500 392Z" fill="#3a4a43" />
      </motion.g>
      <AnimatePresence>
        {at === 1 && <motion.circle key="wait" cx="462" cy="346" r="72" fill="none" stroke="#193329" strokeWidth="9" strokeLinecap="round" style={{ rotate: -90 }} initial={{ pathLength: 0 }} animate={{ pathLength: 1 }} exit={{ opacity: 0 }} transition={{ duration: 3.1, ease: 'linear' }} />}
        {at === 2 && <motion.g key="told" initial={{ opacity: 0, scale: 0.6 }} animate={{ opacity: 1, scale: 1 }} exit={{ opacity: 0 }} transition={{ type: 'spring', stiffness: 220, damping: 15 }}>
          <rect x="402" y="286" width="120" height="114" rx="4" fill="none" stroke="#e0482f" strokeWidth="7" /><rect x="399" y="240" width="178" height="48" rx="4" fill="#c8321f" /><text x="416" y="272" fill="#fff" fontSize="24" fontWeight="700">Waste, sent</text>
        </motion.g>}
      </AnimatePresence>
    </svg>
  )
}
