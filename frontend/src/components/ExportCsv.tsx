import { useState } from 'react'
import { createPortal } from 'react-dom'
import { attempt } from './errorBus'

export type CsvColumn<T> = {
  label: string
  value: (row: T) => string | number
  /** Left unticked until the user ticks it. */
  optional?: boolean
}

const hiddenKey = (list: string) => `djhub.csv-hidden.${list}`

/** The saved choice, or null when the user has not made one. */
function readHidden(list: string): string[] | null {
  try { return JSON.parse(localStorage.getItem(hiddenKey(list)) ?? 'null') } catch { return null }
}

function download(filename: string, lines: (string | number)[][]) {
  const text = lines.map(r => r.map(c => `"${String(c).replace(/"/g, '""')}"`).join(',')).join('\n')
  const url = URL.createObjectURL(new Blob([text], { type: 'text/csv;charset=utf-8' }))
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  a.click()
  URL.revokeObjectURL(url)
}

/** "Export CSV" button: asks which columns to export, remembers the choice for each `list`, and downloads them
 *  or copies them to paste into a spreadsheet. */
export function ExportCsv<T>({ list, filename, rows, columns, className }: {
  list: string
  filename: string
  rows: T[]
  columns: CsvColumn<T>[]
  className?: string
}) {
  const [open, setOpen] = useState(false)
  const [copied, setCopied] = useState(false)
  const [hidden, setHidden] = useState(() => readHidden(list) ?? columns.filter(c => c.optional).map(c => c.label))
  const chosen = columns.filter(c => !hidden.includes(c.label))
  const toggle = (label: string) => {
    const next = hidden.includes(label) ? hidden.filter(l => l !== label) : [...hidden, label]
    setHidden(next)
    setCopied(false)
    try { localStorage.setItem(hiddenKey(list), JSON.stringify(next)) } catch { /* private window */ }
  }
  const lines = () => [chosen.map(c => c.label), ...rows.map(row => chosen.map(c => c.value(row)))]
  const close = () => { setOpen(false); setCopied(false) }
  const save = () => { download(filename, lines()); close() }
  // Tab separated, which spreadsheets split into columns on paste.
  const copy = () => attempt(navigator.clipboard
    .writeText(lines().map(r => r.map(c => String(c).replace(/[\t\r\n]+/g, ' ')).join('\t')).join('\n'))
    .then(() => setCopied(true)))
  return (
    <>
      <button className={className} disabled={!rows.length} onClick={() => setOpen(true)}>Export CSV</button>
      {/* In the body, so a sticky toolbar's stacking order does not trap the dialog. */}
      {open && createPortal(
        <div className="overlay" onClick={close} onKeyDown={e => { if (e.key === 'Escape') close() }}>
          <div className="dialog narrow" role="dialog" aria-modal="true" aria-label="Export CSV" onClick={e => e.stopPropagation()}>
            <header><h2 style={{ margin: 0 }}>Columns to export</h2></header>
            <div className="body checklist">
              {columns.map((c, i) => (
                <label key={c.label}>
                  <input type="checkbox" autoFocus={i === 0} checked={!hidden.includes(c.label)} onChange={() => toggle(c.label)} />
                  {c.label}
                </label>
              ))}
            </div>
            <footer>
              <button onClick={close}>Close</button>
              <button disabled={!chosen.length} onClick={copy} title="Paste into Google Sheets or any spreadsheet">
                {copied ? 'Copied' : 'Copy for Sheets'}
              </button>
              <button className="primary" disabled={!chosen.length} onClick={save}>Download</button>
            </footer>
          </div>
        </div>,
        document.body,
      )}
    </>
  )
}
