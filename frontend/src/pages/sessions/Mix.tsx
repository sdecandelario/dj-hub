import type { SessionTrack } from '../../api'
import { hours } from '../../components/format'

const REPEATED = 5

/** Songs and time per genre folder, and the artists with more than one song. */
export function Mix({ tracks }: { tracks: SessionTrack[] }) {
  const genres = new Map<string, { songs: number; seconds: number }>()
  const artists = new Map<string, number>()
  for (const t of tracks) {
    const g = genres.get(t.genre) ?? { songs: 0, seconds: 0 }
    genres.set(t.genre, { songs: g.songs + 1, seconds: g.seconds + (t.duration_seconds ?? 0) })
    if (t.artist) artists.set(t.artist, (artists.get(t.artist) ?? 0) + 1)
  }
  const rows = [...genres].sort((a, b) => b[1].songs - a[1].songs)
  const seconds = rows.reduce((sum, [, g]) => sum + g.seconds, 0)
  const percent = (part: number, whole: number) => <span className="muted"> · {whole ? Math.round((100 * part) / whole) : 0}%</span>
  const repeated = [...artists].filter(([, n]) => n > 1).sort((a, b) => b[1] - a[1]).slice(0, REPEATED)
  return (
    <div className="grid-2">
      <div className="panel flush">
        <table>
          <thead><tr><th>Genre mix</th><th style={{ width: '30%' }}></th><th className="num">Songs</th><th className="num">Time</th></tr></thead>
          <tbody>
            {rows.map(([genre, g]) => (
              <tr key={genre}>
                <td>{genre || <span className="muted">No genre</span>}</td>
                <td><div className="progress"><div style={{ width: `${(100 * g.songs) / tracks.length}%` }} /></div></td>
                <td className="num">{g.songs}{percent(g.songs, tracks.length)}</td>
                <td className="num">{hours(g.seconds)}{percent(g.seconds, seconds)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {repeated.length > 0 && (
        <div className="panel flush">
          <table>
            <thead><tr><th>Most repeated artists</th><th className="num">Songs</th></tr></thead>
            <tbody>{repeated.map(([artist, n]) => <tr key={artist}><td>{artist}</td><td className="num">{n}</td></tr>)}</tbody>
          </table>
        </div>
      )}
    </div>
  )
}
