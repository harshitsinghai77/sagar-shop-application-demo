import { useEffect, useState } from 'react'
import { api } from '../api.js'
import { addDays, formatDay, formatRupees, PACK_LABELS, packWord, todayIST, utcIsoToIst } from '../lib/format.js'
import { Button, Notice, Sheet, Spinner } from './ui.jsx'

/** Expiry colour: red once expired, amber within two days (STOCK-1). */
function expiryTone(expiry) {
  const today = todayIST()
  if (expiry < today) return 'font-medium text-red-600'
  if (expiry <= addDays(today, 2)) return 'font-medium text-amber-700'
  return 'text-zinc-500'
}

function BatchRow({ batch, isOwner, onRecord, onCount }) {
  const arrived = formatDay(utcIsoToIst(batch.arrived_at).date)
  const expired = batch.expiry_date < todayIST()
  return (
    <li className="py-3">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="font-medium">
            {arrived} · {batch.vendor_name}
          </p>
          <p className={`mt-0.5 text-sm ${expiryTone(batch.expiry_date)}`}>
            {expired ? 'Expired' : 'Expires'} {formatDay(batch.expiry_date)}
          </p>
          {isOwner && <p className="mt-0.5 text-sm text-zinc-600">Cost {formatRupees(batch.cost_paise)} per pack</p>}
        </div>
        <p className="shrink-0 text-right tabular-nums">
          <span className="text-base font-semibold">{batch.quantity_left}</span>
          <span className="text-sm text-zinc-500"> of {batch.quantity}</span>
          <span className="block text-xs text-zinc-500">packs left</span>
        </p>
      </div>
      <div className="mt-3 flex flex-wrap gap-2">
        <Button size="sm" variant="secondary" onClick={() => onRecord(batch)}>
          Record wastage
        </Button>
        {isOwner && (
          <Button size="sm" variant="ghost" onClick={() => onCount(batch)}>
            Count
          </Button>
        )}
      </div>
    </li>
  )
}

/**
 * One item's batches per pack size, oldest first (STOCK-1). rev changes after a stock change so the list refetches.
 * onRecord(batch) and onCount(batch) open the action sheets on the Stock page.
 */
export default function StockSheet({ item, isOwner, rev, onClose, onRecord, onCount }) {
  const [batches, setBatches] = useState(null)
  const [error, setError] = useState('')

  useEffect(() => {
    let current = true
    setError('')
    api(`/batches?item_id=${encodeURIComponent(item.id)}`)
      .then((data) => current && setBatches(data.batches))
      .catch((err) => current && setError(err.message))
    return () => {
      current = false
    }
  }, [item.id, rev])

  return (
    <Sheet open onClose={onClose} title={item.name}>
      <p className="mb-4 text-sm text-zinc-500">{item.category}</p>
      {error && <Notice>{error}</Notice>}
      {!batches && !error ? (
        <Spinner />
      ) : (
        <div className="space-y-6">
          {item.pack_sizes.map((pack) => {
            const rows = (batches ?? []).filter((b) => b.item_id === item.id && b.pack_size === pack.size) // local server ignores ?item_id
            const total = rows.reduce((sum, b) => sum + b.quantity_left, 0)
            return (
              <section key={pack.size}>
                <div className="flex items-baseline justify-between gap-3 border-b border-zinc-100 pb-2">
                  <h3 className="font-semibold">{PACK_LABELS[pack.size]}</h3>
                  <p className="text-sm text-zinc-600">
                    {total} {packWord(total)} left
                  </p>
                </div>
                {rows.length === 0 ? (
                  <p className="py-4 text-sm text-zinc-500">None in stock. Record a buy to add packs.</p>
                ) : (
                  <ul className="divide-y divide-zinc-100">
                    {rows.map((batch) => (
                      <BatchRow key={batch.id} batch={batch} isOwner={isOwner} onRecord={onRecord} onCount={onCount} />
                    ))}
                  </ul>
                )}
              </section>
            )
          })}
        </div>
      )}
    </Sheet>
  )
}
