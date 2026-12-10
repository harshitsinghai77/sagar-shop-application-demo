import { useId, useMemo, useRef, useState } from 'react'
import { PlusIcon } from './icons.jsx'

export const normalize = (text) => text.toLowerCase().replace(/\s+/g, '')

function editDistance(a, b) {
  if (Math.abs(a.length - b.length) > 2) return 3
  let prev = Array.from({ length: b.length + 1 }, (_, i) => i)
  for (let i = 1; i <= a.length; i++) {
    const row = [i]
    for (let j = 1; j <= b.length; j++) row[j] = Math.min(prev[j] + 1, row[j - 1] + 1, prev[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1))
    prev = row
  }
  return prev[b.length]
}

/** Rank options for a query: prefix > word prefix > contains > close typo (edit distance <= 2). */
export function rankOptions(options, query, limit = 8) {
  const q = normalize(query)
  if (!q) return options.slice(0, limit)
  const words = query.toLowerCase().split(/\s+/).filter(Boolean)
  return options
    .map((option) => {
      const name = normalize(option.label)
      const labelWords = option.label.toLowerCase().split(/\s+/)
      let score = 0
      if (name.startsWith(q)) score = 4
      else if (words.every((w) => labelWords.some((lw) => lw.startsWith(w)))) score = 3
      else if (name.includes(q)) score = 2
      else if (q.length >= 4 && editDistance(q, name.slice(0, q.length + 1)) <= 2) score = 1
      return { option, score }
    })
    .filter((r) => r.score > 0)
    .sort((a, b) => b.score - a.score || a.option.label.localeCompare(b.option.label))
    .slice(0, limit)
    .map((r) => r.option)
}

/**
 * Type-ahead input with a filtered list (ARIA combobox pattern).
 * options: [{ value, label, hint }]. onSelect(option) runs when a listed option is picked.
 * createLabel(text) adds a final "create new" row; picking it keeps the typed text.
 */
export default function Combobox({ value, onChange, options, onSelect, createLabel, placeholder, autoFocus, className = '', invalid, name }) {
  const [open, setOpen] = useState(false)
  const [active, setActive] = useState(0)
  const listId = useId()
  const inputRef = useRef(null)
  const matches = useMemo(() => rankOptions(options, value), [options, value])
  // An exact match closes the list so it cannot cover a note under the field.
  const exact = options.some((o) => normalize(o.label) === normalize(value))
  const rows = [...matches.map((option) => ({ type: 'option', option })), ...(createLabel && value.trim() && !exact ? [{ type: 'create' }] : [])]
  const showList = open && rows.length > 0 && !exact

  function pick(row) {
    if (!row) return
    if (row.type === 'option') onSelect(row.option)
    setOpen(false)
  }

  function onKeyDown(e) {
    if (e.key === 'ArrowDown') {
      e.preventDefault()
      setOpen(true)
      setActive((i) => Math.min(i + 1, rows.length - 1))
    } else if (e.key === 'ArrowUp') {
      e.preventDefault()
      setActive((i) => Math.max(i - 1, 0))
    } else if (e.key === 'Enter' && showList) {
      e.preventDefault()
      pick(rows[active])
    } else if (e.key === 'Escape' && showList) {
      e.preventDefault()
      e.stopPropagation()
      setOpen(false)
    }
  }

  return (
    <div className={`relative ${className}`}>
      <input
        ref={inputRef}
        role="combobox"
        aria-expanded={showList}
        aria-controls={listId}
        aria-autocomplete="list"
        aria-activedescendant={showList ? `${listId}-${active}` : undefined}
        aria-invalid={invalid || undefined}
        autoComplete="off"
        name={name}
        value={value}
        placeholder={placeholder}
        autoFocus={autoFocus}
        onChange={(e) => {
          onChange(e.target.value)
          setOpen(true)
          setActive(0)
        }}
        onFocus={() => setOpen(true)}
        onBlur={() => setTimeout(() => setOpen(false), 120)}
        onKeyDown={onKeyDown}
        className={`block h-11 w-full rounded-lg border-0 bg-white px-3 text-base text-zinc-900 ring-1 ring-inset placeholder:text-zinc-400 focus:ring-2 focus:outline-none sm:text-sm ${invalid ? 'ring-red-300 focus:ring-red-500' : 'ring-zinc-200 focus:ring-amber-500'}`}
      />
      {showList && (
        <ul id={listId} role="listbox" className="absolute z-20 mt-1 max-h-72 w-full overflow-auto rounded-lg bg-white py-1 shadow-lg ring-1 ring-zinc-200">
          {rows.map((row, i) => (
            <li
              key={row.type === 'option' ? row.option.value : '__create'}
              id={`${listId}-${i}`}
              role="option"
              aria-selected={i === active}
              onMouseDown={(e) => e.preventDefault()}
              onMouseEnter={() => setActive(i)}
              onClick={() => pick(row)}
              className={`flex cursor-pointer items-center justify-between gap-3 px-3 py-2.5 text-sm ${i === active ? 'bg-zinc-100' : ''} ${row.type === 'create' ? 'border-t border-zinc-100 text-zinc-600' : ''}`}
            >
              {row.type === 'option' ? (
                <>
                  <span className="truncate text-zinc-900">{row.option.label}</span>
                  {row.option.hint && <span className="shrink-0 text-xs text-zinc-500">{row.option.hint}</span>}
                </>
              ) : (
                <span className="flex items-center gap-2">
                  <PlusIcon className="size-4" /> {createLabel(value.trim())}
                </span>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
