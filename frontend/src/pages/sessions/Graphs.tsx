import type { SessionTrack } from '../../api'
import { PieChart } from '../../components/charts'
import { duration, plural } from '../../components/format'
import { PlayButton } from '../../components/PlayButton'
import { Empty } from '../../components/ui'
import type { Player } from '../../components/usePlayer'

const COLORS = 8       // --series-1 to --series-8 in styles.css
const EXTREMES = 5

const LENGTHS = [
  { label: 'Under 3:30', below: 210 },
  { label: '3:30 to 4:30', below: 270 },
  { label: '4:30 to 6:00', below: 360 },
  { label: '6:00 and over', below: Infinity },
]

const average = (tracks: SessionTrack[]) => {
  const known = tracks.flatMap(t => t.duration_seconds ? [t.duration_seconds] : [])
  return duration(known.length ? known.reduce((sum, s) => sum + s, 0) / known.length : null)
}

/** One slice per genre. Colors go by name, so a genre keeps its own while the counts change. */
function genreSlices(tracks: SessionTrack[]) {
  const groups = new Map<string, SessionTrack[]>()
  for (const t of tracks) groups.set(t.genre || 'No genre', [...(groups.get(t.genre || 'No genre') ?? []), t])
  let kept = [...groups].sort((a, b) => b[1].length - a[1].length)
  // More genres than colors: the smallest ones share the last slice.
  const rest = kept.length > COLORS ? kept.slice(COLORS - 1).flatMap(([, songs]) => songs) : []
  if (rest.length) kept = kept.slice(0, COLORS - 1)
  const slices = kept.sort((a, b) => a[0].localeCompare(b[0])).map(([label, songs], i) => (
    { label, value: songs.length, color: `var(--series-${i + 1})`, detail: `${plural(songs.length, 'song')} · avg ${average(songs)}` }))
  slices.sort((a, b) => b.value - a.value)
  if (rest.length) {
    slices.push({ label: 'Other genres', value: rest.length, color: 'var(--muted)', detail: `${plural(rest.length, 'song')} · avg ${average(rest)}` })
  }
  return slices
}

function lengthSlices(tracks: SessionTrack[]) {
  return LENGTHS.map(({ label, below }, i) => {
    const from = i ? LENGTHS[i - 1].below : 0
    const songs = tracks.filter(t => t.duration_seconds && t.duration_seconds >= from && t.duration_seconds < below).length
    return { label, value: songs, color: `var(--step-${i + 1})`, detail: plural(songs, 'song') }
  })
}

/** What the session sounds like: genres and song lengths, with the songs at both ends. */
export function Graphs({ tracks, player }: { tracks: SessionTrack[]; player: Player }) {
  if (!tracks.length) return <div className="panel"><Empty>No songs yet.</Empty></div>
  const byLength = tracks.filter(t => t.duration_seconds).sort((a, b) => a.duration_seconds! - b.duration_seconds!)
  const ends = [
    { title: 'Longest songs', songs: byLength.slice(-EXTREMES).reverse() },
    { title: 'Shortest songs', songs: byLength.slice(0, EXTREMES) },
  ]
  return (
    <div className="grid-2">
      <div className="panel">
        <h3>Genres</h3>
        <p className="muted">Share of songs</p>
        <PieChart name="Songs per genre" slices={genreSlices(tracks)} />
      </div>
      <div className="panel">
        <h3>Song length</h3>
        <p className="muted">Average {average(tracks)}</p>
        <PieChart name="Songs per length" slices={lengthSlices(tracks)} />
      </div>
      {ends.map(({ title, songs }) => (
        <div key={title} className="panel flush table-wrap">
          <table>
            <thead><tr><th style={{ width: 56 }}></th><th>{title}</th><th className="num">Length</th></tr></thead>
            <tbody>
              {songs.map(t => (
                <tr key={t.id}>
                  <td><PlayButton player={player} track={{ song: String(t.id), file: t.id, title: t.title || t.name, name: t.rel_path }} /></td>
                  <td title={t.rel_path}>{[t.artist, t.title || t.name].filter(Boolean).join(' - ')}</td>
                  <td className="num">{duration(t.duration_seconds)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ))}
    </div>
  )
}
