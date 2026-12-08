import type { Player, Track } from './usePlayer'

/** The play / pause button used in every table. */
export function PlayButton({ player, track }: { player: Player; track: Track }) {
  const playing = player.isPlaying(track.file)
  return (
    // `data-current` marks the song in the player, so its row stands out (styles.css).
    <button data-current={player.track?.file === track.file || undefined} className={`small${playing ? ' on' : ''}`} aria-label={`${playing ? 'Pause' : 'Play'} ${track.title}`}
      onClick={() => player.play(track)}>
      {playing ? '❚❚' : '▶'}
    </button>
  )
}
