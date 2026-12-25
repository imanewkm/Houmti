import { motion } from 'motion/react'
import { COLORS, NAMES } from './api'

const BOX = { garbage: COLORS.high, overflow: COLORS.mid, garbage_bin: COLORS.done }

export default function Photo({ name, detections, alt }) {
  return (
    <div className="photo">
      <img src={`/photos/${name}`} alt={alt} />
      {detections?.map((d, i) => (
        <motion.span key={i} className="box" initial={{ opacity: 0, scale: 1.25 }} animate={{ opacity: 1, scale: 1 }} transition={{ type: 'spring', stiffness: 220, damping: 18, delay: 0.15 + i * 0.12 }} style={{ left: `${d.box[0] * 100}%`, top: `${d.box[1] * 100}%`, width: `${d.box[2] * 100}%`, height: `${d.box[3] * 100}%`, borderColor: BOX[d.label] }}>
          <b style={{ background: BOX[d.label] }}>{NAMES[d.label] || d.label} {Math.round(d.conf * 100)}%</b>
        </motion.span>
      ))}
    </div>
  )
}
