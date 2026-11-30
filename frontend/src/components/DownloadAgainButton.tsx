import { isActive, startJob, useSoulseekJobs } from './jobsContext'

/** Search Soulseek for another version of a song, named `Artist - Title.mp3` (the downloads go through the normal review). */
export function DownloadAgainButton({ filename }: { filename: string }) {
  const downloads = useSoulseekJobs()
  const query = filename.replace(/\.[^.]+$/, '').replace(' - ', ' ')
  return (
    <button className="small" disabled={isActive(downloads.get(query))}
      title="Search Soulseek (MP3 320) and download another version into the download folder. The library file is not touched."
      onClick={e => { e.stopPropagation(); startJob('soulseek_download', { queries: [query] }) }}>
      Download again
    </button>
  )
}
