import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Fragment, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, type PlaylistInfo, type PlaylistTrack } from '../api'
import { AnalyzeButton } from '../components/AnalyzeButton'
import { isActive, isRunning, startJob, useActiveJobs, useSoulseekJobs } from '../components/jobsContext'
import { ExportCsv, type CsvColumn } from '../components/ExportCsv'
import { ListToolbar } from '../components/ListToolbar'
import { useSelection } from '../components/useSelection'
import { DownloadPanel, DownloadSelectedButton } from '../components/SoulseekDownloads'
import { Badge, Card, Empty, ErrorNote, StatusBadge } from '../components/ui'
import { slug, when } from '../components/format'
import { useUrlParam } from '../components/useUrlParam'

/** The status cards, named in the URL as `?section=`. */
const SECTIONS = ['missing', 'download-waiting', 'downloading', 'check', 'in-library', 'all'] as const
type Section = typeof SECTIONS[number]

const STATUS_LABEL = { have: 'In library', maybe: 'Check', missing: 'Missing' }

const queryOf = (t: PlaylistTrack) => `${t.artists[0] ?? ''} ${t.title}`

const CSV_COLUMNS: CsvColumn<PlaylistTrack>[] = [
  { label: 'Artist', value: t => t.artists.join(', ') },
  { label: 'Title', value: t => t.title },
  { label: 'Status', value: t => STATUS_LABEL[t.status] },
  { label: 'Playlists', value: t => t.playlists.join('; ') },
  { label: 'Projects', value: t => t.projects.join('; ') },
  { label: 'Local match', value: t => t.match?.relative_path ?? '' },
  { label: 'Spotify link', value: t => `https://open.spotify.com/track/${t.spotify_id}` },
]

export default function Playlists() {
  const [playlist, setPlaylist] = useUrlParam('playlist')
  const [section, setSection] = useUrlParam('section', 'missing')
  const filter: Section = SECTIONS.find(s => s === section) ?? 'missing'
  const [search, setSearch] = useState('')
  const jobs = useActiveJobs()
  const downloads = useSoulseekJobs()
  const picked = useSelection()
  const lists = useQuery({ queryKey: ['playlists'], queryFn: () => api.get<PlaylistInfo[]>('/playlists') })
  // The URL names a playlist by its name; an unknown one shows all playlists.
  const current = lists.data?.find(p => slug(p.name) === playlist)
  const tab = current?.id ?? 'all'
  const tracks = useQuery({
    queryKey: ['tracks', tab],
    queryFn: () => api.get<PlaylistTrack[]>(`/playlists/tracks?playlist=${tab}`),
    // Wait for the playlists before reading a named one, so all playlists are not loaded first.
    enabled: !playlist || !!lists.data,
  })
  const qc = useQueryClient()
  const judge = useMutation({
    mutationFn: (v: { id: string; verdict: PlaylistTrack['verdict'] }) =>
      api.put(`/playlists/tracks/${v.id}/verdict`, { verdict: v.verdict }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['tracks'] }); qc.invalidateQueries({ queryKey: ['playlists'] }) },
  })
  const download = useMutation({ mutationFn: (query: string) => startJob('soulseek_download', { queries: [query] }) })

  const all = useMemo(() => tracks.data ?? [], [tracks.data])
  const downloading = (t: PlaylistTrack) => t.status !== 'have' && isActive(downloads.get(queryOf(t)))
  const counts = {
    missing: all.filter(t => t.status === 'missing').length,
    check: all.filter(t => t.status === 'maybe').length,
    'download-waiting': all.filter(t => t.status !== 'have' && t.download).length,
    downloading: all.filter(downloading).length,
    'in-library': all.filter(t => t.status === 'have').length,
    all: all.length,
  }

  // Every missing song lacks a local file, so that column only appears in the other sections.
  const showFile = filter !== 'missing'
  const q = search.toLowerCase()
  const rows = all.filter(t => {
    const ok = {
      missing: t.status === 'missing',
      check: t.status === 'maybe',
      'download-waiting': t.status !== 'have' && !!t.download,
      downloading: downloading(t),
      'in-library': t.status === 'have',
      all: true,
    }[filter]
    return ok && `${t.artists.join(' ')} ${t.title}`.toLowerCase().includes(q)
  })

  const downloadable = rows.filter(t => t.status !== 'have')
  const ticked = downloadable.filter(t => picked.selected.has(t.spotify_id))

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Playlists</h1>
          <p className="muted">Spotify playlists compared with the library. Remixes and other versions show as <b>Check</b>.</p>
        </div>
        <button className="primary" onClick={() => startJob('spotify_refresh')} disabled={isRunning(jobs, 'spotify_refresh')}>
          {isRunning(jobs, 'spotify_refresh') ? 'Refreshing…' : 'Refresh from Spotify'}
        </button>
      </div>
      <ErrorNote error={lists.error || tracks.error} />
      {(lists.isLoading || tracks.isLoading) && <Empty>Loading…</Empty>}
      {lists.data && !lists.data.length && (
        <Empty>No playlists yet. Add them in <Link to="/settings">Settings</Link>.</Empty>
      )}
      <div className="tabs">
        <button className={tab === 'all' ? 'active' : ''} onClick={() => setPlaylist('')}>All playlists</button>
        {lists.data?.map(p => (
          <button key={p.id} className={tab === p.id ? 'active' : ''} onClick={() => setPlaylist(slug(p.name))}>
            {p.name} <small>{p.counts.missing}</small>
          </button>
        ))}
      </div>
      {current && (
        <p className="muted">
          {current.owner && `${current.owner} · `}{current.counts.total} tracks · {current.project || 'No project'} ·
          read {when(current.refreshed_at)}
        </p>
      )}
      <div className="cards">
        <Card label="Missing" value={counts.missing} selected={filter === 'missing'} onClick={() => setSection('missing')} />
        <Card label="Download waiting" value={counts['download-waiting']} hint="Found in the download folders"
          selected={filter === 'download-waiting'} onClick={() => setSection('download-waiting')} />
        <Card label="Downloading" value={counts.downloading} hint="Queued or running on Soulseek"
          selected={filter === 'downloading'} onClick={() => setSection('downloading')} />
        <Card label="Check" value={counts.check} hint="Other version or similar title" selected={filter === 'check'}
          onClick={() => setSection('check')} />
        <Card label="In library" value={counts['in-library']} selected={filter === 'in-library'} onClick={() => setSection('in-library')} />
        <Card label="All" value={counts.all} selected={filter === 'all'} onClick={() => setSection('all')} />
      </div>
      <ListToolbar search={search} onSearch={setSearch} placeholder="Search artist or title" empty={!rows.length}
        copyText={() => rows.map(t => `${t.artists.join(', ')} - ${t.title}`).join('\n')}
        exportButton={<ExportCsv list="playlists" filename={`playlist-${current?.name ?? 'all'}-${filter}.csv`}
          rows={rows} columns={CSV_COLUMNS} />}>
        <DownloadSelectedButton queries={ticked.map(queryOf)} onStarted={picked.clear} />
      </ListToolbar>
      <div className="panel flush list-table">
        <table>
          <thead>
            <tr>
              <th><input type="checkbox" aria-label="Select all" disabled={!downloadable.length}
                checked={!!downloadable.length && ticked.length === downloadable.length}
                onChange={e => picked.setAll(downloadable.map(t => t.spotify_id), e.target.checked)} /></th>
              <th>Artist</th><th>Title</th><th>Status</th>{showFile && <th>Local file or download</th>}
              <th>Projects</th>{tab === 'all' && <th>Playlists</th>}<th></th>
            </tr>
          </thead>
          <tbody>
            {rows.map(t => {
              const query = queryOf(t)
              const job = downloads.get(query)
              return (
              <Fragment key={t.spotify_id}>
              <tr className={picked.selected.has(t.spotify_id) ? 'selected' : undefined}>
                <td>
                  {t.status !== 'have' && (
                    <input type="checkbox" aria-label="Select" checked={picked.selected.has(t.spotify_id)}
                      onChange={() => picked.toggle(t.spotify_id)} />
                  )}
                </td>
                <td>{t.artists.join(', ')}</td>
                <td><a href={`https://open.spotify.com/track/${t.spotify_id}`} target="_blank" rel="noreferrer">{t.title}</a></td>
                <td><StatusBadge status={t.status} label={STATUS_LABEL[t.status]} /></td>
                {showFile && <td>
                  {t.match && <><small title={t.match.path}>{t.match.relative_path}{t.match.note && ` · ${t.match.note}`}</small> <AnalyzeButton path={t.match.path} /></>}
                  {t.status !== 'have' && t.download && (
                    <div><Link to={`/downloads?song=${t.download.song_key}`}><Badge tone="accent">Download waiting</Badge></Link></div>
                  )}
                </td>}
                <td>{t.projects.map(p => <Badge key={p}>{p}</Badge>)}</td>
                {tab === 'all' && <td><small>{t.playlists.join(', ')}</small></td>}
                <td className="actions">
                  {t.status === 'maybe' && <>
                    <button className="small" disabled={judge.isPending} title="The matched file is this song: count it as in the library."
                      onClick={() => judge.mutate({ id: t.spotify_id, verdict: 'same' })}>Same song</button>{' '}
                    <button className="small" disabled={judge.isPending} title="The matched file is another song: count this one as missing."
                      onClick={() => judge.mutate({ id: t.spotify_id, verdict: 'different' })}>Different song</button>{' '}
                  </>}
                  {t.verdict && (
                    <button className="small" disabled={judge.isPending} title="Back to Check"
                      onClick={() => judge.mutate({ id: t.spotify_id, verdict: '' })}>Undo</button>
                  )}{' '}
                  {t.status !== 'have' && (
                    <button className="small" disabled={isActive(job) || download.isPending}
                      title="Search Soulseek (MP3 320) and download the best versions into the download folder. Waits if another download runs."
                      onClick={() => download.mutate(query)}>
                      Download
                    </button>
                  )}
                </td>
              </tr>
              {job && t.status !== 'have' && (
                <tr><td colSpan={6 + Number(showFile) + Number(tab === 'all')}><DownloadPanel job={job} query={query} /></td></tr>
              )}
              </Fragment>
              )
            })}
          </tbody>
        </table>
        {!rows.length && tracks.data && <Empty>No tracks match this filter.</Empty>}
      </div>
    </>
  )
}
