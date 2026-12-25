import { createContext, useContext, useEffect, useState } from 'react'

// Who uses the app now: { account, locked, reload }. Spaces are locked as soon as an admin account exists.
export const Me = createContext()
export const useMe = () => useContext(Me)

export const mayOpen = ({ account, locked }, space) => !locked || [space, 'admin'].includes(account?.role)
export const homeOf = (account) => account.role === 'citizen' ? '#/mine' : account.role === 'admin' ? '#/admin' : '#/city'

const stored = () => localStorage.getItem('company') || 'city'

// Which company's space is shown, the same on every screen. An employee sees only their own.
export function useCompany() {
  const { account } = useMe()
  const [, change] = useState(0)
  useEffect(() => { const f = () => change((n) => n + 1); addEventListener('space', f); return () => removeEventListener('space', f) }, [])
  const own = ['city', 'tram', 'bus'].includes(account?.role) ? account.role : null
  return [own || stored(), (id) => { localStorage.setItem('company', id); dispatchEvent(new Event('space')) }, !!own]
}
