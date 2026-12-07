import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Fragment, useMemo, useState } from 'react'
import { api, type Candidate } from '../api'
import { isActive, isRunning, startJob, useActiveJobs, useSoulseekJobs } from '../components/jobsContext'
import { Combobox } from '../components/Combobox'
import { ExportCsv, type CsvColumn } from '../components/ExportCsv'
import { ListToolbar } from '../components/ListToolbar'
import { useSelection } from '../components/useSelection'
import { DownloadPanel, DownloadSelectedButton } from '../components/SoulseekDownloads'
import { Badge, Card, Empty, ErrorNote } from '../components/ui'
import { slug } from '../components/format'
import { useUrlParam } from '../components/useUrlParam'

type Status = Candidate['status']
/** The status cards plus "Downloading": songs of any status with a queued or running Soulseek job. */
type View = Status | 'downloading'

const ANY = '*any'
const NONE = '*none'

const LABEL: Record<View, string> = {
  new: 'New', wanted: 'Wanted', downloading: 'Downloading', dismissed: 'Dismissed', in_library: 'In library',
}
const VIEWS: View[] = ['new', 'wanted', 'downloading', 'in_library', 'dismissed']

/** 'Genres/House' shows as 'House'; a session says it is one. */
const folderName = (folder: string) => folder.replace(/^Genres\//, '').replace(/^Sessions\//, 'Session: ')

const queryOf = (c: Candidate) => `${c.artist} ${c.title}`

const CSV_COLUMNS: CsvColumn<Candidate>[] = [
  { label: 'Artist', value: c => c.artist },
  { label: 'Title', value: c => c.title },
  { label: 'Found in', value: c => Object.keys(c.found_in).join('; ') },
  { label: 'Score', value: c => c.score },
  { label: 'Because', value: c => c.because.join('; ') },
  { label: 'Already in playlists', value: c => c.in_playlists.map(p => p.playlist).join('; ') },
]

export default function Discover() {
  // The URL names the card (`?section=in-library`) and the folder (`?folder=genres-ebm-industrial`).
  const [section, setSection] = useUrlParam('section', 'new')
  const status = VIEWS.find(v => slug(v) === section) ?? 'new'
  const [folder, setFolder] = useUrlParam('folder')
  const [search, setSearch] = useState('')
  const [playlist, setPlaylist] = useState('')   // '' all, ANY / NONE, or a playlist name
  const jobs = useActiveJobs()
  const downloads = useSoulseekJobs()
  const picked = useSelection()
  const client = useQueryClient()
  const folders = useQuery({ queryKey: ['candidates', 'folders'], queryFn: () => api.get<string[]>('/candidates/folders') })
  const list = useQuery({ queryKey: ['candidates', 'list'], queryFn: () => api.get<Candidate[]>('/candidates') })
  const mark = useMutation({
    mutationFn: ({ ids, to }: { ids: number[]; to: Status }) => api.put('/candidates/status', { ids, status: to }),
    onSuccess: () => client.invalidateQueries({ queryKey: ['candidates'] }),
  })
  const run = useMutation({ mutationFn: (f: string) => startJob('discover', { folder: f }) })
  const download = useMutation({ mutationFn: (c: Candidate) => startJob('soulseek_download', { queries: [queryOf(c)] }) })

  // An unknown folder shows the first one, which the URL leaves out.
  const selected = folders.data?.find(f => slug(f) === folder) ?? folders.data?.[0] ?? ''

  const everything = useMemo(() => list.data ?? [], [list.data])
  // The songs the folder found, with its own score and reasons.
  const all = useMemo(() => everything.filter(c => selected in c.found_in)
    .map(c => ({ ...c, ...c.found_in[selected] }))
    .sort((a, b) => b.score - a.score), [everything, selected])
  const q = search.toLowerCase()
  const downloading = (c: Candidate) => isActive(downloads.get(queryOf(c)))
  const counts = {
    new: all.filter(c => c.status === 'new').length,
    wanted: all.filter(c => c.status === 'wanted').length,
    dismissed: all.filter(c => c.status === 'dismissed').length,
    in_library: all.filter(c => c.status === 'in_library').length,
    downloading: all.filter(downloading).length,
  }
  const inStatus = all.filter(c => status === 'downloading' ? downloading(c) : c.status === status)
  const playlistNames = [...new Set(inStatus.flatMap(c => c.in_playlists.map(p => p.playlist)))].sort()
  const filter = playlist === ANY || playlist === NONE || playlistNames.includes(playlist) ? playlist : ''
  const rows = inStatus.filter(c => `${c.artist} ${c.title}`.toLowerCase().includes(q) && ({
    '': true, [ANY]: c.in_playlists.length > 0, [NONE]: c.in_playlists.length === 0,
  }[filter] ?? c.in_playlists.some(p => p.playlist === filter)))
  const running = isRunning(jobs, 'discover')


  const downloadable = rows.filter(c => c.status !== 'in_library')
  const ticked = downloadable.filter(c => picked.selected.has(String(c.id)))

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Discover</h1>
          <p className="muted">
            New songs for a genre or session folder, found through Deezer from the artists you already have there. Songs you
            own are never listed. Nothing here changes your files. Data from{' '}
            <a href="https://www.deezer.com" target="_blank" rel="noreferrer">Deezer</a>.
          </p>
        </div>
      </div>
      <ErrorNote error={list.error || folders.error || run.error} />
      <div className="page-head">
        <div className="cards" style={{ marginBottom: 0, gridTemplateColumns: 'repeat(5, 200px)' }}>
          {VIEWS.map(s => (
            <Card key={s} label={LABEL[s]} value={counts[s]} selected={status === s} onClick={() => setSection(slug(s))}
              hint={{ new: 'Waiting for your decision', wanted: 'Download these from Soulseek',
                downloading: 'Queued or running on Soulseek',
                in_library: 'Wanted, now in a genre folder', dismissed: 'Never suggested again' }[s]} />
          ))}
        </div>
        <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
          <Combobox label="Folder" value={selected}
            options={(folders.data ?? []).map(f => ({ value: f, label: folderName(f),
              hint: `${everything.filter(c => f in c.found_in && c.status === 'new').length} new` }))}
            onPick={f => setFolder(f === folders.data?.[0] ? '' : slug(f))} />
        <button className="primary" disabled={!selected || running || run.isPending} onClick={() => run.mutate(selected)}>
          {running ? 'Searching…' : 'Find new songs'}
        </button>
        </div>
      </div>
      <ListToolbar search={search} onSearch={setSearch} placeholder="Search artist or title" empty={!rows.length}
        copyText={() => rows.map(c => `${c.artist} - ${c.title}`).join('\n')}
        exportButton={<ExportCsv list="discover" filename={`discover-${status}.csv`} rows={rows} columns={CSV_COLUMNS} />}>
        <select aria-label="Filter by playlist" value={filter} onChange={e => setPlaylist(e.target.value)}>
          <option value="">All songs</option>
          <option value={ANY}>Already in a playlist</option>
          <option value={NONE}>Not in any playlist</option>
          {playlistNames.map(n => <option key={n} value={n}>In {n}</option>)}
        </select>
        <DownloadSelectedButton queries={ticked.map(queryOf)} onStarted={picked.clear} />
      </ListToolbar>
      <div className="panel flush list-table">
        <table className="fixed">
          <colgroup>
            <col style={{ width: 36 }} /><col style={{ width: '14%' }} /><col style={{ width: '20%' }} /><col style={{ width: '24%' }} />
            <col /><col style={{ width: 250 }} />
          </colgroup>
          <thead>
            <tr>
              <th><input type="checkbox" aria-label="Select all" disabled={!downloadable.length}
                checked={!!downloadable.length && ticked.length === downloadable.length}
                onChange={e => picked.setAll(downloadable.map(c => String(c.id)), e.target.checked)} /></th>
              <th>Artist</th><th>Title</th><th>Because you have</th><th>Notes</th><th className="actions">Decision</th>
            </tr>
          </thead>
          <tbody>
            {rows.map(c => (
              <Fragment key={c.id}>
              <tr>
                <td>
                  {c.status !== 'in_library' && (
                    <input type="checkbox" aria-label="Select" checked={picked.selected.has(String(c.id))}
                      onChange={() => picked.toggle(String(c.id))} />
                  )}
                </td>
                <td>{c.artist}</td>
                <td>
                  <a href={`https://open.spotify.com/search/${encodeURIComponent(`${c.artist} ${c.title}`)}`}
                    target="_blank" rel="noreferrer">{c.title}</a>
                </td>
                <td><small title={`Score ${c.score.toFixed(1)}`}>{c.because.join(', ')}</small></td>
                <td>
                  {c.in_playlists.map(p => (
                    <div key={p.playlist}>
                      <Badge tone="accent" title="Already in this Spotify playlist, so it is on your list">
                        {p.playlist}
                      </Badge>
                    </div>
                  ))}
                  {c.you_own > 0 && <div><small>You own {c.you_own} by this artist</small></div>}
                  {c.check && (
                    <div><Badge tone="warn" title={c.check.relative_path}>
                      Check: you may have {c.check.artist} - {c.check.title}
                    </Badge></div>
                  )}
                </td>
                <td className="actions">
                  <div className="row">
                    <button className="small" disabled={downloading(c) || download.isPending}
                      title="Search Soulseek (MP3 320) and download the best versions into the download folder. Waits if another download runs."
                      onClick={() => download.mutate(c)}>
                      Download
                    </button>
                    <button className={`small ok${c.status === 'wanted' ? ' on' : ''}`}
                      title={c.status === 'wanted' ? 'Click again to undo' : 'Add to the wanted list'}
                      onClick={() => mark.mutate({ ids: [c.id], to: c.status === 'wanted' ? 'new' : 'wanted' })}>
                      Want
                    </button>
                    <button className={`small danger${c.status === 'dismissed' ? ' on' : ''}`}
                      title={c.status === 'dismissed' ? 'Click again to undo' : 'Never suggest this again'}
                      onClick={() => mark.mutate({ ids: [c.id], to: c.status === 'dismissed' ? 'new' : 'dismissed' })}>
                      Dismiss
                    </button>
                  </div>
                </td>
              </tr>
              {downloads.get(queryOf(c)) && (
                <tr><td colSpan={6}><DownloadPanel job={downloads.get(queryOf(c))!} query={queryOf(c)} /></td></tr>
              )}
              </Fragment>
            ))}
          </tbody>
        </table>
        {!rows.length && list.data && (
          <Empty>
            {all.length ? 'Nothing here.' : 'No suggestions yet for this folder. Press Find new songs.'}
          </Empty>
        )}
      </div>
    </>
  )
}
