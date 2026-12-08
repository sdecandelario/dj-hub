import { useState } from 'react'
import type { SessionTrack } from '../../api'

type Key = 'artist' | 'title' | 'genre' | 'duration_seconds'

const COLUMNS: [Key, string][] = [['artist', 'Artist'], ['title', 'Title'], ['genre', 'Genre'], ['duration_seconds', 'Length']]

function compare(a: SessionTrack, b: SessionTrack, key: Key) {
  if (key === 'duration_seconds') return (a.duration_seconds ?? 0) - (b.duration_seconds ?? 0)
  if (key === 'title') return (a.title || a.name).localeCompare(b.title || b.name)
  return a[key].localeCompare(b[key])
}

/** The song columns of a session table: clickable headers, and the rows in the chosen order. */
export function useSort() {
  const [sort, setSort] = useState<{ key: Key; dir: 1 | -1 }>({ key: 'artist', dir: 1 })
  const headers = COLUMNS.map(([key, label]) => (
    <th key={key} className={`sortable${key === 'duration_seconds' ? ' num' : ''}`}
      aria-sort={sort.key !== key ? undefined : sort.dir === 1 ? 'ascending' : 'descending'}
      onClick={() => setSort({ key, dir: sort.key === key && sort.dir === 1 ? -1 : 1 })}>
      {label}{sort.key === key ? (sort.dir === 1 ? ' ↑' : ' ↓') : ''}
    </th>
  ))
  // Songs that tie (same genre, same artist) stay in artist and title order.
  const sorted = <T extends SessionTrack>(rows: T[]) => [...rows].sort((a, b) =>
    compare(a, b, sort.key) * sort.dir || compare(a, b, 'artist') || compare(a, b, 'title'))
  return { headers, sorted }
}
