import { formatDay, formatQty, formatRupees, formatTime, packLabel, PAYMENT_MODE_LABELS, todayIST } from '../lib/format.js'
import { Badge, EmptyState, Input, Notice, Spinner, Toggle } from './ui.jsx'

const MODES = Object.keys(PAYMENT_MODE_LABELS)

function SaleRow({ sale }) {
  const names = sale.lines.map((l) => `${l.item_name} ${l.pack_size === 'loose' ? formatQty(l.quantity, 'loose') : `${packLabel(l.pack_size)} × ${l.quantity}`}`).join(', ')
  return (
    <a href={`#/sell/${sale.id}`} className="flex items-center gap-3 px-4 py-3 hover:bg-zinc-50">
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-2">
          <p className="text-sm font-medium tabular-nums">{formatTime(sale.sold_at)}</p>
          <Badge>{PAYMENT_MODE_LABELS[sale.payment_mode]}</Badge>
          {sale.discount_paise > 0 && <Badge tone="amber">Discount</Badge>}
        </div>
        <p className="mt-0.5 truncate text-sm text-zinc-500">{names}</p>
      </div>
      <p className="shrink-0 font-semibold tabular-nums">{formatRupees(sale.total_paise)}</p>
    </a>
  )
}

/** SELL-3, AUD-1: one day's sales with totals split by payment mode. The owner can narrow the list to discounted sales. */
export default function SalesPanel({ sales, day, onDayChange, isOwner, discounted, onDiscountedChange }) {
  const { data, totals, error } = sales
  const count = totals?.count ?? 0

  return (
    <section aria-label="Sales list" className="mt-8 md:mt-0">
      <div className="mb-3 flex items-center justify-between gap-3">
        <h2 className="text-base font-semibold">{day === todayIST() ? 'Today' : formatDay(day)}</h2>
        <Input type="date" name="day" aria-label="Day" value={day} max={todayIST()} onChange={(e) => e.target.value && onDayChange(e.target.value)} className="w-40" />
      </div>

      {isOwner && (
        <div className="mb-3 rounded-xl bg-white px-4 py-2 ring-1 ring-zinc-200">
          <Toggle name="discounted" label="Discounted only" description="Sales charged below the standard price" checked={discounted} onChange={onDiscountedChange} />
        </div>
      )}

      <div className="rounded-xl bg-white p-4 ring-1 ring-zinc-200">
        <p className="text-sm text-zinc-500">
          {discounted ? 'Discounted sales' : 'Total'} · {count} {count === 1 ? 'sale' : 'sales'}
        </p>
        <p className="mt-1 text-3xl font-semibold tabular-nums">{totals ? formatRupees(totals.total_paise) : '–'}</p>
        <dl className="mt-4 grid grid-cols-3 gap-2">
          {MODES.map((mode) => (
            <div key={mode} className="rounded-lg bg-zinc-50 px-2 py-2 text-center">
              <dt className="text-xs text-zinc-500">{PAYMENT_MODE_LABELS[mode]}</dt>
              <dd className="font-semibold tabular-nums">{totals ? formatRupees(totals.by_mode?.[mode] ?? 0) : '–'}</dd>
            </div>
          ))}
        </dl>
      </div>

      <div className="mt-4">
        {error ? (
          <Notice>{error}</Notice>
        ) : !data ? (
          <Spinner />
        ) : data.length === 0 ? (
          <EmptyState title={discounted ? 'No discounted sales' : 'No sales yet'}>{discounted ? 'Nothing was charged below the standard price on this day.' : 'Sales you save show up here.'}</EmptyState>
        ) : (
          <ul className="divide-y divide-zinc-100 overflow-hidden rounded-xl bg-white ring-1 ring-zinc-200">
            {data.map((sale) => (
              <li key={sale.id}>
                <SaleRow sale={sale} />
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  )
}
