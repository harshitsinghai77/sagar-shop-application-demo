import { useEffect, useState } from 'react'
import { api } from '../api.js'
import { formatDateTime } from '../lib/format.js'
import { Spinner } from './ui.jsx'

const ACTION_LABELS = { create: 'Created', update: 'Edited', activate: 'Reactivated', deactivate: 'Deactivated', merge: 'Merged' }
const HIDDEN = new Set(['version', 'updated_at', 'updated_by', 'created_at', 'created_by', 'id'])

function show(value) {
  if (value === true) return 'Yes'
  if (value === false) return 'No'
  if (value === null || value === undefined || value === '') return '—'
  if (Array.isArray(value)) return value.map((v) => (typeof v === 'object' ? `${v.size} ₹${v.price_paise / 100}` : v)).join(', ')
  return String(value)
}

export function changes(record) {
  if (!record.old) return []
  return Object.keys({ ...record.old, ...record.new })
    .filter((key) => !HIDDEN.has(key) && JSON.stringify(record.old[key]) !== JSON.stringify(record.new[key]))
    .map((key) => ({ key: key.replaceAll('_', ' ').replace(' paise', ''), from: show(record.old[key]), to: show(record.new[key]) }))
}

export function ChangeList({ record }) {
  const list = changes(record)
  if (!list.length) return null
  return (
    <ul className="mt-1.5 space-y-0.5 text-xs text-zinc-600">
      {list.map((change) => (
        <li key={change.key}>
          <span className="text-zinc-500">{change.key}:</span> <span className="line-through decoration-zinc-300">{change.from}</span> → <span className="text-zinc-900">{change.to}</span>
        </li>
      ))}
    </ul>
  )
}

export function actionLabel(action) {
  return ACTION_LABELS[action] || action
}

/** AUD-3: the history of one entry, newest first. */
export default function History({ kind, id }) {
  const [records, setRecords] = useState(null)
  const [error, setError] = useState('')
  useEffect(() => {
    api(`/history/${kind}/${id}`)
      .then((data) => setRecords(data.history))
      .catch((err) => setError(err.message))
  }, [kind, id])

  if (error) return <p className="text-sm text-red-600">{error}</p>
  if (!records) return <Spinner />
  return (
    <ol className="relative space-y-4 border-l border-zinc-200 pl-4">
      {records.map((record) => (
        <li key={record.sk} className="relative">
          <span className="absolute top-1.5 -left-[21px] size-2.5 rounded-full border-2 border-white bg-zinc-300" />
          <p className="text-sm">
            <span className="font-medium">{actionLabel(record.action)}</span> by {record.actor}
          </p>
          <p className="text-xs text-zinc-500">{formatDateTime(record.at)}</p>
          <ChangeList record={record} />
        </li>
      ))}
    </ol>
  )
}
