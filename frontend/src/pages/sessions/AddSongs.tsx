import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { api, type SessionCandidate, type SessionTrack, type Tree } from '../../api'
import { PlayButton } from '../../components/PlayButton'
import { Badge, Empty, ErrorNote, Spinner } from '../../components/ui'
import { duration, plural } from '../../components/format'
import type { Player } from '../../components/usePlayer'
import { GENRES, SESSIONS } from '../library/paths'
import { useSort } from './useSort'

/** Songs from the genre folders or another session, to mark for this one. */
export function AddSongs({ name, added, player, onToggle }: {
  name: string; added: SessionTrack[]; player: Player; onToggle: (track: SessionTrack) => void
}) {
  const [source, setSource] = useState('')
  const [search, setSearch] = useState('')
  const { headers, sorted } = useSort()
  const tree = useQuery({ queryKey: ['tree'], queryFn: () => api.get<Tree>('/library/tree') })
  const found = useQuery({
    queryKey: ['sessions', name, 'candidates', source, search],
    queryFn: () => api.get<SessionCandidate[]>(
      `/sessions/${encodeURIComponent(name)}/candidates?${new URLSearchParams({ source, q: search })}`),
  })
  const marked = new Set(added.map(t => t.song))
  return (
    <>
      <div className="row" style={{ marginBottom: 10 }}>
        <label className="row">From
          <select value={source} onChange={e => setSource(e.target.value)}>
            <option value="">All genres</option>
            <optgroup label="Genres">{tree.data?.genres.map(g => <option key={g} value={`${GENRES}/${g}`}>{g}</option>)}</optgroup>
            <optgroup label="Sessions">
              {tree.data?.sessions.filter(s => s !== name).map(s => <option key={s} value={`${SESSIONS}/${s}`}>{s}</option>)}
            </optgroup>
          </select>
        </label>
        <input className="search" placeholder="Search artist, title or file" value={search} onChange={e => setSearch(e.target.value)} />
        <span className="muted">{plural(found.data?.length ?? 0, 'song')}</span>
      </div>
      <ErrorNote error={found.error} />
      <div className="panel flush table-wrap" style={{ maxHeight: '60vh' }}>
        <table>
          <thead><tr><th></th>{headers}<th></th></tr></thead>
          <tbody>
            {sorted(found.data ?? []).map(t => (
              <tr key={t.id}>
                <td><PlayButton player={player} track={{ song: String(t.id), file: t.id, title: t.title || t.name, name: t.rel_path }} /></td>
                <td>{t.artist || <span className="muted">—</span>}</td>
                <td title={t.rel_path}>{t.title || t.name}</td>
                <td>{t.genre || <span className="muted">—</span>}</td>
                <td className="num">{duration(t.duration_seconds)}</td>
                <td className="actions">
                  {t.in_session ? <Badge>In session</Badge> : (
                    <button className={`small ok${marked.has(t.song) ? ' on' : ''}`} aria-pressed={marked.has(t.song)}
                      onClick={() => onToggle(t)}>
                      {marked.has(t.song) ? 'Added' : 'Add'}
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {found.isLoading && <Spinner label="Loading songs…" />}
        {found.data && !found.data.length && <Empty>No songs match.</Empty>}
      </div>
    </>
  )
}
