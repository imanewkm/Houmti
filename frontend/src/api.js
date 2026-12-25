import { useCallback, useEffect, useState } from 'react'

// The wallet is a random secret kept on this phone. It owns the points, not the nickname.
function wallet() {
  let w = localStorage.getItem('wallet')
  if (!w) {
    w = Array.from(crypto.getRandomValues(new Uint8Array(24)), (b) => b.toString(16).padStart(2, '0')).join('')
    localStorage.setItem('wallet', w)
  }
  return w
}

export const qr = (path) => `/api/qr.svg?path=${encodeURIComponent(path)}`

export async function call(path, body) {
  const headers = { 'X-Wallet': wallet() }
  const opts = !body ? { headers } : body instanceof FormData
    ? { method: 'POST', body, headers }
    : { method: 'POST', body: JSON.stringify(body), headers: { ...headers, 'Content-Type': 'application/json' } }
  let res
  try { res = await fetch('/api' + path, opts) } catch { throw new Error('Cannot reach the server. Check that it is running.') }
  const data = await res.json().catch(() => ({}))
  if (res.status === 401 || res.status === 403) dispatchEvent(new Event('me')) // the session ended, or the spaces were closed
  if (!res.ok) throw new Error(typeof data.detail === 'string' ? data.detail : data.detail?.[0]?.msg?.replace('Value error, ', '') || 'The server refused this request.')
  return data
}

export const photoForm = (file) => { const f = new FormData(); f.append('photo', file); return f }

// Refreshes every few seconds so the city map stays live. Without a path, nothing is asked.
export function useLive(path, every = 4000) {
  const [state, setState] = useState({ data: null, error: null })
  const load = useCallback(
    () => path && call(path).then((data) => setState({ data, error: null }), (e) => setState((s) => ({ ...s, error: e.message }))),
    [path],
  )
  useEffect(() => { load(); const t = setInterval(load, every); return () => clearInterval(t) }, [load, every])
  return { ...state, reload: load }
}

export const level = (r) => r.status === 'cleaned' ? 'done' : r.status === 'review' ? 'review' : r.score >= 60 ? 'high' : r.score >= 40 ? 'mid' : 'low'
export const COLORS = { high: '#c8321f', mid: '#b56a00', low: '#4b7f9e', review: '#7a5aa6', done: '#057a45' }
export const title = (r) => r.place_name ? `${r.place_name}, report ${r.id}` : `Report ${r.id}`
export const CAMERA = {
  clean: { text: 'Place is clean', sign: '✓', color: COLORS.done },
  waste_seen: { text: 'Waste seen, making sure it stays', sign: '…', color: COLORS.mid },
  reported: { text: 'Waste reported', sign: '!', color: COLORS.high },
  clearing: { text: 'Waste no longer seen, making sure', sign: '…', color: COLORS.low },
  offline: { text: 'No signal', sign: '×', color: '#6b756f' },
}
export const TRUCKS = ['#193329', '#b0417a', '#2b5fb3', '#8a5a00']
export const NAMES = { garbage: 'Loose waste', overflow: 'Overflowing bin', garbage_bin: 'Normal bin', amount: 'Amount', type: 'Waste type', nature: 'Near nature', waiting: 'Waiting time' }
