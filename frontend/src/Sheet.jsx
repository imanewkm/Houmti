import { useEffect, useRef, useState } from 'react'
import { animate, motion, useDragControls, useMotionValue } from 'motion/react'

// On phones: a panel over the map that follows the finger and stops at three heights. On computers: a normal column.
export default function Sheet({ openWhen, children }) {
  const box = useRef(), y = useMotionValue(0), drag = useDragControls()
  const [phone, setPhone] = useState(() => matchMedia('(max-width: 800px)').matches)
  const [stops, setStops] = useState([0, 0, 0])
  const [at, setAt] = useState(1)

  useEffect(() => {
    const m = matchMedia('(max-width: 800px)')
    const f = () => setPhone(m.matches)
    m.addEventListener('change', f)
    return () => m.removeEventListener('change', f)
  }, [])
  useEffect(() => {
    if (!phone) return
    const measure = () => { const h = box.current.offsetHeight; setStops([0, h * 0.5, h - 190]) }
    measure()
    addEventListener('resize', measure)
    return () => removeEventListener('resize', measure)
  }, [phone])
  useEffect(() => {
    if (!phone) return
    const a = animate(y, stops[at], { type: 'spring', stiffness: 320, damping: 34 })
    return () => a.stop()
  }, [at, stops, phone])
  useEffect(() => { if (openWhen) setAt((v) => Math.min(v, 1)) }, [openWhen])

  if (!phone) return <aside>{children}</aside>
  const drop = (_, info) => {
    const end = y.get() + info.velocity.y * 0.2
    const next = stops.reduce((best, s, k) => (Math.abs(s - end) < Math.abs(stops[best] - end) ? k : best), 0)
    setAt(next)
    animate(y, stops[next], { type: 'spring', stiffness: 320, damping: 34 })
  }
  return (
    <motion.aside ref={box} className="sheet" style={{ y }} drag="y" dragListener={false} dragControls={drag} dragConstraints={{ top: 0, bottom: stops[2] }} dragElastic={0.06} onDragEnd={drop}>
      <button className="grab" aria-label={at ? 'Open the list more' : 'Show the map'} aria-expanded={at === 0} onPointerDown={(e) => drag.start(e)} onClick={() => setAt(at ? at - 1 : 2)}><i /></button>
      <div className="sheet-body" style={{ paddingBottom: stops[at] + 110 }}>{children}</div>
    </motion.aside>
  )
}
