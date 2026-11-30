import { useQuery } from '@tanstack/react-query'
import { useMemo, useState } from 'react'
import { api } from '../api'
import { Empty, ErrorNote } from '../components/ui'
import { plural } from '../components/format'

type SongRow = { artist: string; title: string; genres: string[]; sessions: string[] }
type Key = 'artist' | 'title' | 'genres' | 'sessions'
type Filter = 'all' | 'in-session' | 'no-session' | 'many-genres'

const text = (r: SongRow, key: Key) => (Array.isArray(r[key]) ? r[key].join(', ') : r[key]).toLowerCase()

/** Every song of Genres and Sessions in one table: which genre folders and which sessions hold it. */
export default function Songs() {
  const { data, error } = useQuery({ queryKey: ['songs'], queryFn: () => api.get<SongRow[]>('/library/songs') })
  const [search, setSearch] = useState('')
  const [filter, setFilter] = useState<Filter>('all')
  const [sort, setSort] = useState<{ key: Key; dir: 1 | -1 }>({ key: 'artist', dir: 1 })

  const shown = useMemo(() => {
    const words = search.toLowerCase().split(/\s+/).filter(Boolean)
    return (data ?? [])
      .filter(r => filter === 'all' || (filter === 'in-session' ? r.sessions.length > 0
        : filter === 'no-session' ? r.sessions.length === 0 : r.genres.length > 1))
      .filter(r => words.every(w => `${text(r, 'artist')} ${text(r, 'title')} ${text(r, 'genres')} ${text(r, 'sessions')}`.includes(w)))
      .sort((a, b) => text(a, sort.key).localeCompare(text(b, sort.key)) * sort.dir)
  }, [data, search, filter, sort])

  const header = (key: Key, label: string) => (
    <th className="sortable" onClick={() => setSort({ key, dir: sort.key === key ? (-sort.dir as 1 | -1) : 1 })}>
      {label}{sort.key === key ? (sort.dir === 1 ? ' ↑' : ' ↓') : ''}
    </th>
  )
  return (
    <>
      <div className="page-head">
        <div>
          <h1>Songs</h1>
          <p className="muted">Every song in Genres and Sessions, one row each, with the genre folder and the sessions that hold it.</p>
        </div>
      </div>
      <ErrorNote error={error} />
      <div className="row" style={{ marginBottom: 10 }}>
        <input className="search" placeholder="Search artist, song, genre or session" value={search} onChange={e => setSearch(e.target.value)} />
        <select value={filter} onChange={e => setFilter(e.target.value as Filter)}>
          <option value="all">All songs</option>
          <option value="in-session">In a session</option>
          <option value="no-session">In no session</option>
          <option value="many-genres">In more than one genre</option>
        </select>
        <span className="muted">{plural(shown.length, 'song')}</span>
      </div>
      {data && !shown.length && <Empty>No songs match.</Empty>}
      {shown.length > 0 && (
        <div className="panel flush table-wrap" style={{ maxHeight: 'calc(100vh - 220px)' }}>
          <table>
            <thead><tr>{header('artist', 'Artist')}{header('title', 'Song')}{header('genres', 'Genre folder')}{header('sessions', 'Session folder')}</tr></thead>
            <tbody>
              {shown.map(r => (
                <tr key={`${r.artist}|${r.title}|${r.genres.join()}|${r.sessions.join()}`}>
                  <td>{r.artist || <span className="muted">—</span>}</td>
                  <td>{r.title}</td>
                  <td>{r.genres.join(', ') || <span className="muted">—</span>}</td>
                  <td>{r.sessions.join(', ') || <span className="muted">—</span>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  )
}
