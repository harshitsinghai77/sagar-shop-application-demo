import { useEffect, useState } from 'react'
import { api } from '../api.js'
import { actionLabel, ChangeList } from '../components/History.jsx'
import { ClockIcon } from '../components/icons.jsx'
import { EmptyState, Input, Notice, PageHeader, Spinner } from '../components/ui.jsx'
import { formatDateTime, formatRupees, todayIST } from '../lib/format.js'

const KIND_LABELS = { ITEM: 'Item', VENDOR: 'Vendor', PURCHASE: 'Buy', SALE: 'Sale', WASTE: 'Wastage', COMPLAINT: 'Complaint', BATCH: 'Batch' }

/** AUD-3: every change made on one day, newest first. Read-only for everyone. */
export default function Activity() {
  const [day, setDay] = useState(todayIST)
  const [records, setRecords] = useState(null)
  const [error, setError] = useState('')

  useEffect(() => {
    setRecords(null)
    setError('')
    api(`/audit?date=${day}`)
      .then((data) => setRecords(data.records))
      .catch((err) => setError(err.message))
  }, [day])

  return (
    <>
      <PageHeader title="Activity" subtitle="Every change, who made it and when" action={<Input type="date" name="day" value={day} max={todayIST()} onChange={(e) => e.target.value && setDay(e.target.value)} className="w-40" aria-label="Day" />} />
      {error ? (
        <Notice>{error}</Notice>
      ) : !records ? (
        <Spinner />
      ) : records.length === 0 ? (
        <EmptyState icon={ClockIcon} title="No changes on this day">Changes to items, vendors, buys, sales, wastage and complaints show here.</EmptyState>
      ) : (
        <ul className="divide-y divide-zinc-100 rounded-xl bg-white ring-1 ring-zinc-200">
          {records.map((record) => (
            <li key={record.sk} className="px-4 py-3">
              <div className="flex items-baseline justify-between gap-3">
                <p className="text-sm">
                  <span className="font-medium">{record.actor}</span> {actionLabel(record.action).toLowerCase()} {KIND_LABELS[record.entity_type]?.toLowerCase()}{' '}
                  <span className="font-medium">{record.new?.name || record.old?.name || record.new?.vendor_name || record.old?.vendor_name || record.new?.item_name || record.old?.item_name || (record.entity_type === 'SALE' && formatRupees((record.new ?? record.old).total_paise))}</span>
                </p>
                <time className="shrink-0 text-xs text-zinc-500">{formatDateTime(record.at)}</time>
              </div>
              <ChangeList record={record} />
            </li>
          ))}
        </ul>
      )}
    </>
  )
}
