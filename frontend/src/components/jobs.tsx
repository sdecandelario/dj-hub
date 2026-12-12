import { useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState, type ReactNode, type RefObject } from 'react'
import { api, type Job } from '../api'
import { attempt } from './errorBus'
import { JOB_LABELS } from './format'
import { JobsContext, useActiveJobs } from './jobsContext'
import { SoulseekSongs } from './SoulseekDownloads'
import { StatusBadge } from './ui'

// Which cached queries to refresh when a job of this type finishes.
const REFRESH: Record<string, string[]> = {
  analyze: ['analysis', 'files', 'file', 'summary'],
  review_downloads: ['downloads', 'pending', 'summary', 'playlists', 'tracks', 'files'],
  spotify_refresh: ['playlists', 'tracks', 'summary', 'downloads'],
  library_scan: ['files', 'tree', 'summary', 'playlists', 'tracks', 'file', 'sessions'],
  match_playlists: ['playlists', 'tracks', 'summary', 'downloads', 'file'],
  discover: ['candidates'],
  soulseek_download: ['downloads', 'pending'],
  suggest_genres: ['files'],
}

/** Subscribes to /api/events and keeps the list of active jobs; refreshes data when jobs finish. */
export function JobsProvider({ children }: { children: ReactNode }) {
  const [jobs, setJobs] = useState<Job[]>([])
  const [offline, setOffline] = useState(false)
  const seen = useRef(new Map<number, string>())
  const client = useQueryClient()

  useEffect(() => {
    // Browsers allow ~6 connections per site, so only the visible tab keeps the stream open.
    let source: EventSource | null = null
    const onJobs = (event: Event) => {
      const list = JSON.parse((event as MessageEvent).data) as Job[]
      for (const job of list) {
        const before = seen.current.get(job.id)
        if (before !== job.status) {
          seen.current.set(job.id, job.status)
          if (!['queued', 'running'].includes(job.status)) {
            for (const key of REFRESH[job.type] ?? []) client.invalidateQueries({ queryKey: [key] })
            client.invalidateQueries({ queryKey: ['jobs'] })
          }
        }
      }
      setJobs(list)
    }
    const sync = () => {
      if (document.hidden) {
        source?.close()
        source = null
      } else if (!source) {
        source = new EventSource('/api/events')
        source.addEventListener('jobs', onJobs)
        source.onopen = () => setOffline(false)
        source.onerror = () => setOffline(true)   // the browser keeps retrying by itself
        // Catch up on anything that finished while the tab was hidden.
        client.invalidateQueries()
      }
    }
    sync()
    document.addEventListener('visibilitychange', sync)
    return () => {
      document.removeEventListener('visibilitychange', sync)
      source?.close()
    }
  }, [client])

  return (
    <JobsContext.Provider value={jobs}>
      {offline && <div className="callout warn offline-note" role="status">Lost the live connection to the app. Retrying…</div>}
      {children}
    </JobsContext.Provider>
  )
}

/** Keeps --bottombar-h equal to the height of the fixed bottom bar (player or decisions), so job cards sit above it. */
function useBottomBarOffset() {
  useEffect(() => {
    const root = document.documentElement
    let watched: Element | null = null
    const resize = new ResizeObserver(() => root.style.setProperty('--bottombar-h', `${watched?.getBoundingClientRect().height ?? 0}px`))
    const look = () => {
      const bar = document.querySelector('.bottombar')
      if (bar === watched) return
      if (watched) resize.unobserve(watched)
      watched = bar
      if (bar) resize.observe(bar); else root.style.setProperty('--bottombar-h', '0px')
    }
    const mutations = new MutationObserver(look)
    mutations.observe(document.body, { childList: true, subtree: true })
    look()
    return () => { mutations.disconnect(); resize.disconnect(); root.style.removeProperty('--bottombar-h') }
  }, [])
}

/** Keeps --jobbar-h equal to the height of the job cards, so the page can scroll its last rows clear of them. */
function useJobBarHeight(ref: RefObject<HTMLDivElement | null>, shown: boolean) {
  useEffect(() => {
    const root = document.documentElement
    const el = ref.current
    if (!el) return
    const resize = new ResizeObserver(() => root.style.setProperty('--jobbar-h', `${el.getBoundingClientRect().height}px`))
    resize.observe(el)
    return () => { resize.disconnect(); root.style.removeProperty('--jobbar-h') }
  }, [ref, shown])
}

export function JobBar() {
  useBottomBarOffset()
  const jobs = useActiveJobs()
  // A card collapsed in one status reopens when the job moves on (finished, failed), so the outcome is seen.
  const [collapsed, setCollapsed] = useState<Map<number, string>>(new Map())
  const [hidden, setHidden] = useState<Set<number>>(new Set())
  const ref = useRef<HTMLDivElement>(null)
  const visible = jobs.filter(j => !hidden.has(j.id))
  useJobBarHeight(ref, visible.length > 0)
  if (!visible.length) return null
  const setFold = (job: Job, fold: boolean) => {
    const next = new Map(collapsed)
    if (fold) next.set(job.id, job.status); else next.delete(job.id)
    setCollapsed(next)
  }
  return (
    <div className="jobbar" role="status" aria-live="polite" ref={ref}>
      {visible.map(job => {
        const active = job.status === 'running' || job.status === 'queued'
        const pct = job.total ? Math.round((100 * job.done) / job.total) : 0
        const label = JOB_LABELS[job.type] ?? job.type
        if (collapsed.get(job.id) === job.status) {
          return (
            <button className="job-chip" key={job.id} title="Show details" onClick={() => setFold(job, false)}>
              <b>{label}</b>
              <StatusBadge status={job.status} label={active && job.total ? `${pct}%` : undefined} />
              {active && <span className={`chip-bar${job.total ? '' : ' indeterminate'}`}><span style={job.total ? { width: `${pct}%` } : undefined} /></span>}
            </button>
          )
        }
        return (
          <div className="job" key={job.id}>
            <div className="row">
              <b>{label}</b>
              <StatusBadge status={job.status} />
              <span className="spacer" />
              {active && <button className="small" onClick={() => attempt(api.post(`/jobs/${job.id}/cancel`))}>Cancel</button>}
              <button className="small ghost" aria-label="Minimize" title="Minimize" onClick={() => setFold(job, true)}>–</button>
              {!active && <button className="small ghost" aria-label="Dismiss" title="Dismiss" onClick={() => setHidden(new Set(hidden).add(job.id))}>✕</button>}
            </div>
            <small>{job.total ? `${job.done}/${job.total} · ` : ''}{job.message}</small>
            {job.type === 'soulseek_download' && <SoulseekSongs job={job} />}
            {active && (
              <div className={`progress${job.total ? '' : ' indeterminate'}`}>
                <div style={job.total ? { width: `${pct}%` } : undefined} />
              </div>
            )}
          </div>
        )
      })}
    </div>
  )
}
