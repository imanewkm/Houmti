import { useEffect, useRef } from 'react'
import L from 'leaflet'
import 'leaflet/dist/leaflet.css'
import { CAMERA, COLORS, TRUCKS, level, title } from './api'

// Leaflet ends a zoom a quarter of a second later, also on a map that is already gone.
export function closeMap(m) { m.stop(); m._animatingZoom = false; m.remove() }

const LORRY = '<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="#fff" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M14 18V6H2v12h2M9 18h6M14 9h4l4 5v4h-2"/><circle cx="6.5" cy="18" r="2.2"/><circle cx="17.5" cy="18" r="2.2"/></svg>'

export default function Map({ center, reports = [], cameras = [], fleet, selected, onSelect, pin, onPick, onTruck, fit }) {
  const el = useRef(), map = useRef(), layer = useRef(), lorries = useRef({}), handlers = useRef({}), fitted = useRef()
  handlers.current = { onSelect, onPick, onTruck }

  useEffect(() => {
    map.current = L.map(el.current).setView(center, 13)
    L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', { maxZoom: 19, attribution: '&copy; OpenStreetMap contributors' }).addTo(map.current)
    layer.current = L.layerGroup().addTo(map.current)
    map.current.on('click', (e) => handlers.current.onPick?.(e.latlng))
    const still = () => Object.values(lorries.current).forEach(({ m }) => { m.getElement().style.transition = '' })
    map.current.on('zoomstart', still)
    return () => { lorries.current = {}; closeMap(map.current) }
  }, [])

  useEffect(() => {
    layer.current.clearLayers()
    if (fleet?.trucks.length) L.marker([fleet.depot.lat, fleet.depot.lon], { title: 'Truck depot', icon: L.divIcon({ className: 'depot', html: 'D', iconSize: [26, 26] }) }).addTo(layer.current)
    reports.forEach((r) => {
      const lv = level(r)
      const text = lv === 'done' ? '✓' : lv === 'review' ? '?' : r.score
      L.marker([r.lat, r.lon], {
        title: title(r), zIndexOffset: r.id === selected ? 1000 : r.score,
        icon: L.divIcon({ className: `dot ${r.id === selected ? 'sel' : ''}`, html: `<i style="background:${COLORS[lv]}">${text}</i>`, iconSize: [32, 32] }),
      }).on('click', () => handlers.current.onSelect?.(r.id)).addTo(layer.current)
    })
    cameras.filter((c) => !c.vehicle).forEach((c) => L.circleMarker([c.lat, c.lon], { radius: 21, weight: 4, color: CAMERA[c.state].color, fill: false }).bindTooltip(`Camera: ${c.name}`).addTo(layer.current))
    if (pin) L.circleMarker(pin, { radius: 10, color: '#fff', weight: 3, fillColor: COLORS.high, fillOpacity: 1 }).addTo(layer.current)
  }, [reports, cameras, fleet?.trucks.length, selected, pin])

  // Trucks glide to each new position, so their markers are kept and not drawn again.
  useEffect(() => {
    const have = lorries.current
    const list = fleet?.trucks || []
    for (const id of Object.keys(have)) if (!list.some((t) => t.id === +id)) { have[id].m.remove(); have[id].line.remove(); delete have[id] }
    list.forEach((t, i) => {
      if (!have[t.id]) have[t.id] = {
        line: L.polyline([], { color: TRUCKS[i % 4], weight: 5, opacity: 0.8, dashArray: '2 10' }).addTo(map.current),
        m: L.marker([t.lat, t.lon], { zIndexOffset: 2000, title: t.name, icon: L.divIcon({ className: 'lorry', html: `<i style="background:${TRUCKS[i % 4]}">${LORRY}</i>`, iconSize: [38, 38] }) })
          .on('click', () => handlers.current.onTruck?.(t.id)).addTo(map.current),
      }
      const { line, m } = have[t.id]
      m.getElement().style.transition = matchMedia('(prefers-reduced-motion: reduce)').matches ? '' : 'transform 2s linear'
      m.getElement().classList.toggle('faded', t.state === 'lost')
      m.setLatLng([t.lat, t.lon])
      line.setLatLngs(t.to ? [[t.lat, t.lon], [t.to.lat, t.to.lon]] : [])
    })
    // Once per choice of trucks: show every truck and where it goes.
    if (fit && list.length && fitted.current !== fit) {
      fitted.current = fit
      map.current.fitBounds(list.flatMap((t) => [[t.lat, t.lon], t.to && [t.to.lat, t.to.lon]].filter(Boolean)), { padding: [45, 45], maxZoom: 14, animate: false })
    }
  }, [fleet])

  useEffect(() => { if (pin) map.current.setView(pin, 16) }, [pin])
  useEffect(() => {
    const r = reports.find((x) => x.id === selected)
    if (r) map.current.panTo([r.lat, r.lon])
  }, [selected])

  return <div className="map" ref={el} />
}
