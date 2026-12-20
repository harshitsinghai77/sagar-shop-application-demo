import { useEffect, useState } from 'react'
import { api } from '../api.js'
import { addDays, formatDay, formatQty, formatRupees, packLabel, todayIST, utcIsoToIst } from '../lib/format.js'
import { Badge, Button, Notice, Sheet, Spinner } from './ui.jsx'

/** Expiry colour: red once expired, amber within two days (STOCK-1). */
function expiryTone(expiry) {
  const today = todayIST()
  if (expiry < today) return 'font-medium text-red-600'
  if (expiry <= addDays(today, 2)) return 'font-medium text-amber-700'
  return 'text-zinc-500'
}

/** Expired packs are not sellable (EXP-5). They leave the counter only through wastage, so the sheet offers that move. */
function BatchRow({ batch, isOwner, complaints, onRecord, onCount }) {
  const arrived = formatDay(utcIsoToIst(batch.arrived_at).date)
  const expired = batch.expiry_date < todayIST()
  const loose = batch.pack_size === 'loose'
  const preset = expired ? { reason: 'expired', quantity: batch.quantity_left } : undefined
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
          {expired && (
            <div className="mt-1.5">
              <Badge tone="red">Expired, not sellable</Badge>
            </div>
          )}
          {isOwner && (
            <p className="mt-0.5 text-sm text-zinc-600">{loose ? `Cost ${formatRupees(batch.cost_per_kg_paise)} per kg` : `Cost ${formatRupees(batch.cost_paise)} per pack`}</p>
          )}
          {complaints > 0 && (
            <a href={`#/complaints?batch_id=${batch.id}`} className="mt-1 inline-block text-sm font-medium text-zinc-900 underline underline-offset-4">
              {complaints} {complaints === 1 ? 'complaint' : 'complaints'}
            </a>
          )}
        </div>
        <p className="shrink-0 text-right tabular-nums">
          <span className="text-base font-semibold">{loose ? formatQty(batch.quantity_left, 'loose') : batch.quantity_left}</span>
          <span className="text-sm text-zinc-500"> of {loose ? formatQty(batch.quantity, 'loose') : batch.quantity}</span>
          <span className="block text-xs text-zinc-500">{loose ? 'left' : 'packs left'}</span>
        </p>
      </div>
      <div className="mt-3 flex flex-wrap gap-2">
        <Button size="sm" variant={expired ? 'primary' : 'secondary'} onClick={() => onRecord(batch, preset)}>
          {expired ? 'Move to wastage' : 'Record wastage'}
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
 * onRecord(batch, preset) and onCount(batch) open the action sheets on the Stock page. preset preselects reason and quantity.
 */
export default function StockSheet({ item, isOwner, rev, onClose, onRecord, onCount }) {
  const [batches, setBatches] = useState(null)
  const [complaintCounts, setComplaintCounts] = useState({})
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

  // COMP-4: one request for the item's complaints, counted per batch.
  useEffect(() => {
    let current = true
    api(`/complaints?item_id=${encodeURIComponent(item.id)}`)
      .then(({ complaints }) => {
        if (!current) return
        const counts = {}
        for (const c of complaints) if (c.batch_id) counts[c.batch_id] = (counts[c.batch_id] ?? 0) + 1
        setComplaintCounts(counts)
      })
      .catch(() => {})
    return () => {
      current = false
    }
  }, [item.id])

  const today = todayIST()
  return (
    <Sheet open onClose={onClose} title={item.name}>
      <p className="mb-4 text-sm text-zinc-500">{item.category}</p>
      {error && <Notice>{error}</Notice>}
      {!batches && !error ? (
        <Spinner />
      ) : (
        <div className="space-y-6">
          {(item.sold_loose ? [{ size: 'loose' }] : item.pack_sizes).map((pack) => {
            const rows = (batches ?? []).filter((b) => b.item_id === item.id && b.pack_size === pack.size) // local server ignores ?item_id
            const sellable = rows.filter((b) => b.expiry_date >= today).reduce((sum, b) => sum + b.quantity_left, 0)
            return (
              <section key={pack.size}>
                <div className="flex items-baseline justify-between gap-3 border-b border-zinc-100 pb-2">
                  <h3 className="font-semibold">{pack.size === 'loose' ? 'Loose' : packLabel(pack.size)}</h3>
                  <p className="text-sm text-zinc-600">{formatQty(sellable, pack.size)} left</p>
                </div>
                {rows.length === 0 ? (
                  <p className="py-4 text-sm text-zinc-500">None in stock. Record a buy to add packs.</p>
                ) : (
                  <ul className="divide-y divide-zinc-100">
                    {rows.map((batch) => (
                      <BatchRow
                        key={batch.id}
                        batch={batch}
                        isOwner={isOwner}
                        complaints={complaintCounts[batch.id] ?? 0}
                        onRecord={onRecord}
                        onCount={onCount}
                      />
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
