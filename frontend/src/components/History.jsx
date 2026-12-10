import { useEffect, useState } from 'react'
import { api } from '../api.js'
import itemSchema from '../forms/item.json'
import vendorSchema from '../forms/vendor.json'
import { formatDateTime, formatDay, formatRupees, PACK_LABELS, PAYMENT_LABELS, PAYMENT_MODE_LABELS } from '../lib/format.js'
import { Spinner } from './ui.jsx'

const ACTION_LABELS = {
  create: 'Created',
  update: 'Edited',
  activate: 'Reactivated',
  deactivate: 'Deactivated',
  merge: 'Merged',
  mark_paid: 'Marked paid',
  delete: 'Deleted',
  void: 'Voided',
  mark_discount: 'Marked for discount',
  clear_discount: 'Cleared discount',
  resolve: 'Resolved',
  reopen: 'Reopened',
}
const HIDDEN = new Set(['version', 'updated_at', 'updated_by', 'created_at', 'created_by', 'id', 'merged_into', 'deleted'])
const SCHEMAS = { ITEM: itemSchema, VENDOR: vendorSchema }
const EXTRA_LABELS = {
  merged_into_name: 'Merged into',
  bill_number: 'Bill number',
  payment_type: 'Payment',
  payment_status: 'Status',
  paid_on: 'Paid on',
  lines: 'Lines',
  payment_mode: 'Payment',
  total_paise: 'Total',
  discount_paise: 'Discount',
  status: 'Status',
  description: 'Description',
  customer_name: 'Customer',
  customer_phone: 'Phone',
  purchased_at: 'Bought at',
  resolution_note: 'Resolution',
  batch_id: 'Batch',
  discount_marked: 'Discount marked',
}

/** Field labels from the form definitions, so history reads like the form. */
function labelFor(entityType, key) {
  return SCHEMAS[entityType]?.fields.find((f) => f.key === key)?.label ?? EXTRA_LABELS[key] ?? key.replaceAll('_', ' ')
}

function show(key, value) {
  if (value === true) return 'Yes'
  if (value === false) return 'No'
  if (value === null || value === undefined || value === '') return '—'
  if (key === 'lines') return `${value.length} ${value.length === 1 ? 'line' : 'lines'}`
  if (key.endsWith('_paise')) return formatRupees(value)
  if (key.endsWith('_at')) return formatDateTime(value)
  if (key === 'payment_mode') return PAYMENT_MODE_LABELS[value]
  if (key === 'paid_on') return formatDay(value)
  if (PAYMENT_LABELS[value]) return PAYMENT_LABELS[value]
  if (key === 'pack_sizes') return value.map((p) => `${PACK_LABELS[p.size]} ${formatRupees(p.price_paise)}`).join(', ')
  return String(value)
}

export function changes(record) {
  if (!record.old) return []
  return Object.keys({ ...record.old, ...record.new })
    .filter((key) => !HIDDEN.has(key) && JSON.stringify(record.old[key]) !== JSON.stringify(record.new[key]))
    .map((key) => ({ key, label: labelFor(record.entity_type, key), from: show(key, record.old[key]), to: show(key, record.new[key]) }))
}

export function ChangeList({ record }) {
  const list = changes(record)
  if (!list.length) return null
  return (
    <ul className="mt-1.5 space-y-0.5 text-xs text-zinc-600">
      {list.map((change) => (
        <li key={change.key}>
          <span className="text-zinc-500">{change.label}:</span> <span className="line-through decoration-zinc-300">{change.from}</span> → <span className="text-zinc-900">{change.to}</span>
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
