import { useState } from 'react'

export type ComboOption = { value: string; label: string; hint?: string }

/** A searchable select: type to filter, click (or Enter) to pick. The list opens right under the box. */
export function Combobox({ options, value, onPick, label }: {
  options: ComboOption[]; value: string; onPick: (value: string) => void; label: string
}) {
  const [text, setText] = useState<string | null>(null)   // null = not editing, show the current value
  const q = (text ?? '').toLowerCase()
  const shown = options.filter(o => o.label.toLowerCase().includes(q))
  const pick = (v: string) => { onPick(v); setText(null); (document.activeElement as HTMLElement | null)?.blur() }
  return (
    <div className="combobox">
      <input aria-label={label} placeholder="Search folders…" value={text ?? options.find(o => o.value === value)?.label ?? ''}
        onFocus={e => { setText(''); e.target.select() }} onBlur={() => setText(null)}
        onChange={e => setText(e.target.value)}
        onKeyDown={e => { if (e.key === 'Enter' && shown[0]) pick(shown[0].value); if (e.key === 'Escape') e.currentTarget.blur() }} />
      {text !== null && (
        <ul>
          {shown.map(o => (
            <li key={o.value} className={o.value === value ? 'active' : ''} onMouseDown={e => { e.preventDefault(); pick(o.value) }}>
              <span>{o.label}</span>{o.hint && <small>{o.hint}</small>}
            </li>
          ))}
          {!shown.length && <li className="none">No folder matches</li>}
        </ul>
      )}
    </div>
  )
}
