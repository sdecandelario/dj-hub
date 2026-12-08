import { useState } from 'react'
import type { SessionTrack } from '../../api'

/** Changes marked on a session and not applied yet: songs to copy in, and paths of copies to take out. */
export type Pending = { add: SessionTrack[]; remove: string[] }

const KEY = 'djhub.sessions-pending'
const NONE: Pending = { add: [], remove: [] }

function read(): Record<string, Pending> {
  try { return JSON.parse(localStorage.getItem(KEY) ?? '{}') } catch { return {} }
}

/** Pending changes of every session, kept in the browser so leaving the page loses nothing. */
export function usePending() {
  const [all, setAll] = useState(read)
  const set = (name: string, next: Pending) => setAll(prev => {
    const rest = { ...prev }
    if (next.add.length || next.remove.length) rest[name] = next
    else delete rest[name]
    localStorage.setItem(KEY, JSON.stringify(rest))
    return rest
  })
  return { names: Object.keys(all), of: (name: string) => all[name] ?? NONE, set }
}
