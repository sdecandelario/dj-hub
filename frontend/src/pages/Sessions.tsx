import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { api, type SessionDetail, type SessionSummary, type SessionTrack } from '../api'
import { useBatch } from '../components/batchContext'
import { ExportCsv, type CsvColumn } from '../components/ExportCsv'
import { PlayButton } from '../components/PlayButton'
import { PlayerBar } from '../components/player'
import { Badge, Card, Empty, ErrorNote, Spinner } from '../components/ui'
import { duration, hours, matches, plural, slug, when } from '../components/format'
import { attempt } from '../components/errorBus'
import { usePlayer, type Player } from '../components/usePlayer'
import { useUrlParam } from '../components/useUrlParam'
import { SESSIONS } from './library/paths'
import { AddSongs } from './sessions/AddSongs'
import { Graphs } from './sessions/Graphs'
import { Mix } from './sessions/Mix'
import { usePending, type Pending } from './sessions/usePending'
import { useSort } from './sessions/useSort'

const CSV_COLUMNS: CsvColumn<SessionTrack>[] = [
  { label: 'Artist', value: t => t.artist },
  { label: 'Title', value: t => t.title || t.name },
  { label: 'Genre', value: t => t.genre },
  { label: 'Length', value: t => t.duration_seconds ? duration(t.duration_seconds) : '' },
  { label: 'File', value: t => t.rel_path, optional: true },
]

const ALL_GENRES = '*'   // '' is the songs with no genre

const total = (tracks: SessionTrack[]) => tracks.reduce((sum, t) => sum + (t.duration_seconds ?? 0), 0)

/** "57m over", "1h 10m to go": how far a length is from the target. */
function versus(seconds: number, minutes: number | null) {
  if (!minutes) return ''
  const diff = Math.round(seconds / 60) - minutes
  return diff === 0 ? 'on target' : `${hours(Math.abs(diff) * 60)} ${diff > 0 ? 'over' : 'to go'}`
}

export default function Sessions() {
  const [name, setName] = useUrlParam('session')
  const overview = useQuery({ queryKey: ['sessions'], queryFn: () => api.get<SessionSummary[]>('/sessions') })
  const pending = usePending()
  const player = usePlayer()
  const known = overview.data ?? []
  // No folder: a new session before its first batch, or one whose last song was removed.
  const unsaved = [...new Set([...pending.names, ...(name ? [name] : [])])].filter(n => !known.some(s => s.name === n))
  const create = () => {
    const typed = window.prompt('Name of the new session')?.trim()
    if (!typed) return
    if (typed.includes('/') || typed.startsWith('.')) { window.alert('A name cannot contain "/" or start with a dot.'); return }
    setName(known.find(s => s.name.toLowerCase() === typed.toLowerCase())?.name ?? typed)
  }

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Sessions</h1>
          <p className="muted">Mark songs to add or remove, watch the totals, then apply everything at once.</p>
        </div>
        <button onClick={create}>+ New session</button>
      </div>
      <ErrorNote error={overview.error} />
      {overview.isLoading && <Spinner label="Loading sessions…" />}
      <div className="cards">
        {known.map(s => (
          <Card key={s.name} label={s.name} value={hours(s.seconds)} selected={s.name === name} onClick={() => setName(s.name)}
            hint={[plural(s.songs, 'song'), versus(s.seconds, s.target_minutes), pending.names.includes(s.name) ? 'pending changes' : '']
              .filter(Boolean).join(' · ')} />
        ))}
        {overview.data && unsaved.map(n => (
          <Card key={n} label={n} value={hours(0)} hint="no songs yet" selected={n === name} onClick={() => setName(n)} />
        ))}
      </div>
      {overview.data && !known.length && !unsaved.length && <Empty>No sessions yet.</Empty>}
      {name && <Session key={name} name={name} pending={pending.of(name)} setPending={p => pending.set(name, p)} player={player} />}
      {/* The pending bar of the open session sits above this. */}
      {player.track && !name && <div className="bottombar"><PlayerBar player={player} /></div>}
    </>
  )
}

function Session({ name, pending, setPending, player }: {
  name: string; pending: Pending; setPending: (p: Pending) => void; player: Player
}) {
  const [tab, setTab] = useUrlParam('tab', 'songs')
  const batch = useBatch()
  const client = useQueryClient()
  const { data, error } = useQuery({
    queryKey: ['sessions', name], queryFn: () => api.get<SessionDetail>(`/sessions/${encodeURIComponent(name)}`),
  })
  const [target, setTarget] = useState<string | null>(null)
  const [search, setSearch] = useState('')
  const [genre, setGenre] = useState(ALL_GENRES)
  const { headers, sorted } = useSort()

  // Drop marks the folder no longer needs (applied, or changed elsewhere), so an undo does not bring them back.
  useEffect(() => {
    if (!data) return
    const songs = new Set(data.tracks.map(t => t.song))
    const paths = new Set(data.tracks.map(t => t.rel_path))
    const remove = pending.remove.filter(p => paths.has(p))
    const add = pending.add.filter(t => !songs.has(t.song))
    if (add.length !== pending.add.length || remove.length !== pending.remove.length) setPending({ add, remove })
  }, [data, pending, setPending])

  if (!data) return error ? <ErrorNote error={error} /> : <Spinner label={`Loading ${name}…`} />

  const removing = new Set(pending.remove)
  const after = [...data.tracks.filter(t => !removing.has(t.rel_path)), ...pending.add]
  const changed = pending.add.length + pending.remove.length > 0
  const toggleAdd = (track: SessionTrack) => setPending({
    ...pending, add: pending.add.some(t => t.song === track.song)
      ? pending.add.filter(t => t.song !== track.song) : [...pending.add, track] })
  const toggleRemove = (path: string) => setPending({
    ...pending, remove: removing.has(path) ? pending.remove.filter(p => p !== path) : [...pending.remove, path] })
  const saveTarget = async () => {
    if (target === null) return
    const minutes = Math.round(Number(target)) || null
    if (await attempt(api.put(`/sessions/${encodeURIComponent(name)}/target`, { minutes }))) {
      await client.invalidateQueries({ queryKey: ['sessions'] })
    }
    setTarget(null)
  }
  // Removals first: they free the file names the copies may need.
  const apply = () => batch.plan('apply', { items: [
    ...pending.remove.map(source => ({ source, action: 'remove' })),
    ...pending.add.map(t => ({ source: t.rel_path, to: `${SESSIONS}/${name}`, action: 'copy' })),
  ] })
  const rows = sorted([...pending.add.map(t => ({ ...t, adding: true })), ...data.tracks.map(t => ({ ...t, adding: false }))])
  const genres = [...new Set(rows.map(t => t.genre))].sort((a, b) => a.localeCompare(b))
  // Cancelling the only added song of a genre takes the genre off the list.
  const selected = genres.includes(genre) ? genre : ALL_GENRES
  const shown = rows.filter(t => (selected === ALL_GENRES || t.genre === selected)
    && matches(`${t.artist} ${t.title || t.name}`, search))

  return (
    <>
      <div className="row" style={{ marginBottom: 4 }}>
        <h2 style={{ margin: 0 }}>{name}</h2>
        <span className="spacer" />
        <label className="row">Target
          <input type="number" min={1} style={{ width: 90 }} value={target ?? data.target_minutes ?? ''}
            onChange={e => setTarget(e.target.value)} onBlur={saveTarget}
            onKeyDown={e => { if (e.key === 'Enter') e.currentTarget.blur() }} /> min
        </label>
      </div>
      <p>{[plural(data.tracks.length, 'song'), hours(total(data.tracks)), versus(total(data.tracks), data.target_minutes)].filter(Boolean).join(' · ')}</p>
      {changed && (
        <p><b>After pending changes:</b> {[plural(after.length, 'song'), hours(total(after)), versus(total(after), data.target_minutes)].filter(Boolean).join(' · ')}</p>
      )}
      {after.length > 0 && <Mix tracks={after} />}

      <div className="tabs">
        {[['songs', 'Songs'], ['add', 'Add songs'], ['graphs', 'Graphs'], ['history', 'History']].map(([key, label]) => (
          <button key={key} className={tab === key ? 'active' : ''} onClick={() => setTab(key)}>{label}</button>
        ))}
      </div>

      {tab === 'add' && <AddSongs name={name} added={pending.add} player={player} onToggle={toggleAdd} />}

      {tab === 'graphs' && <Graphs tracks={after} player={player} />}

      {tab === 'songs' && (
        <>
          <div className="row" style={{ marginBottom: 10 }}>
            <span className="search-wrap">
              <input className="search" placeholder="Search artist or title" aria-label="Search artist or title"
                value={search} onChange={e => setSearch(e.target.value)} />
              {search && <button className="clear" aria-label="Clear search" title="Clear" onClick={() => setSearch('')}>×</button>}
            </span>
            <label className="row">Genre
              <select value={selected} onChange={e => setGenre(e.target.value)}>
                <option value={ALL_GENRES}>All genres</option>
                {genres.map(g => <option key={g} value={g}>{g || 'No genre'}</option>)}
              </select>
            </label>
            {shown.length < rows.length && <span className="muted">{shown.length} of {plural(rows.length, 'song')}</span>}
            <span className="spacer" />
            <ExportCsv className="small" list="session" filename={`session-${slug(name)}.csv`} rows={data.tracks} columns={CSV_COLUMNS} />
          </div>
          <div className="panel flush table-wrap">
            <table>
              <thead><tr><th></th>{headers}<th></th></tr></thead>
              <tbody>
                {shown.map(t => (
                  <tr key={`${t.adding}|${t.id}`} className={removing.has(t.rel_path) && !t.adding ? 'muted' : undefined}>
                    <td><PlayButton player={player} track={{ song: String(t.id), file: t.id, title: t.title || t.name, name: t.rel_path }} /></td>
                    <td>{t.artist || <span className="muted">—</span>}</td>
                    <td title={t.rel_path}>
                      {t.title || t.name}
                      {t.adding && <> <Badge tone="ok">to add</Badge></>}
                      {!t.adding && removing.has(t.rel_path) && <> <Badge tone="danger">to remove</Badge></>}
                    </td>
                    <td>{t.genre || <span className="muted">—</span>}</td>
                    <td className="num">{duration(t.duration_seconds)}</td>
                    <td className="actions">
                      {t.adding ? <button className="small" onClick={() => toggleAdd(t)}>Cancel</button>
                        : removing.has(t.rel_path) ? <button className="small" onClick={() => toggleRemove(t.rel_path)}>Keep</button>
                          : <button className="small danger" onClick={() => toggleRemove(t.rel_path)}>Remove</button>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            {!rows.length && <Empty>No songs yet. Use <b>Add songs</b>.</Empty>}
            {rows.length > 0 && !shown.length && <Empty>No songs match.</Empty>}
          </div>
        </>
      )}

      {tab === 'history' && (
        <div className="panel flush table-wrap">
          <table>
            <thead><tr><th>When</th><th>Change</th><th className="num">Time</th><th className="num">Total after</th></tr></thead>
            <tbody>
              {data.history.map(h => (
                <tr key={h.batch_id}>
                  <td>{when(h.at)}</td>
                  <td>
                    <details>
                      <summary>{[h.added.length && `+${h.added.length} added`, h.removed.length && `−${h.removed.length} removed`].filter(Boolean).join(' · ')}</summary>
                      {h.added.map(s => <div key={`+${s}`}>+ {s}</div>)}
                      {h.removed.map(s => <div key={`-${s}`}>− {s}</div>)}
                    </details>
                  </td>
                  <td className="num">{h.seconds_delta < 0 ? '−' : '+'}{hours(Math.abs(h.seconds_delta))}</td>
                  <td className="num">{hours(h.total_seconds)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {!data.history.length && <Empty>No changes made with DJ Hub yet.</Empty>}
        </div>
      )}

      {(changed || player.track) && (
        <div className="bottombar">
          {player.track && <PlayerBar player={player} />}
          {changed && (
            <div className="decisionbar">
              <b>Pending</b>
              <span className="muted">+{pending.add.length} to add · −{pending.remove.length} to remove</span>
              <span className="spacer" />
              <button onClick={() => setPending({ add: [], remove: [] })}>Discard</button>
              <button className="primary" onClick={apply}>Review & apply</button>
            </div>
          )}
        </div>
      )}
    </>
  )
}
