import type { KeyboardEvent } from 'react'

export const num = (v: number | null | undefined, digits = 1) =>
  typeof v === 'number' && Number.isFinite(v) ? v.toFixed(digits) : '—'

export const signed = (v: number | null | undefined, digits = 1) =>
  typeof v === 'number' && Number.isFinite(v) ? (v > 0 ? '+' : '') + v.toFixed(digits) : '—'

export const duration = (seconds: number | null | undefined) => {
  if (typeof seconds !== 'number' || !Number.isFinite(seconds)) return '—'
  const s = Math.round(seconds)
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`
}

/** A total length: "8h 57m", "34m". */
export const hours = (seconds: number) => {
  const m = Math.round(seconds / 60)
  return m < 60 ? `${m}m` : `${Math.floor(m / 60)}h ${String(m % 60).padStart(2, '0')}m`
}

export const when = (iso: string | null | undefined) => {
  if (!iso) return '—'
  const d = new Date(iso)
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })
}

export const plural = (n: number, word: string, many = word + 's') => `${n} ${n === 1 ? word : many}`

/** Lower case without accents, so "beyonce" finds "Beyoncé". */
const fold = (text: string) => text.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase()

/** Whether every word of a search is somewhere in the text. */
export const matches = (text: string, search: string) => {
  const haystack = fold(text)
  return fold(search).split(/\s+/).every(word => haystack.includes(word))
}

/** A URL-friendly name: "EBM & Industrial" → "ebm-industrial". */
export const slug = (text: string) =>
  fold(text).replace(/['’]/g, '').replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '')

export const basename = (path: string) => path.split('/').pop() || path

export const JOB_LABELS: Record<string, string> = {
  analyze: 'Loudness analysis',
  review_downloads: 'Downloads review',
  spotify_refresh: 'Spotify refresh',
  library_scan: 'Library scan',
  match_playlists: 'Playlist matching',
  discover: 'Finding new songs',
  soulseek_download: 'Soulseek download',
  suggest_genres: 'Genre suggestions',
}

/** Props that make a clickable table row work with the keyboard too (Enter or Space on the row itself). */
export const clickableRow = (onActivate: () => void, selected?: boolean) => ({
  className: `clickable${selected ? ' selected' : ''}`,
  tabIndex: 0,
  'aria-selected': selected,
  onClick: onActivate,
  onKeyDown: (e: KeyboardEvent) => {
    if (e.target === e.currentTarget && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); onActivate() }
  },
})
