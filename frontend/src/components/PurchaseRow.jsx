import { ChevronIcon } from './icons.jsx'
import { Badge } from './ui.jsx'
import { formatDateTime, formatRupees } from '../lib/format.js'

/** One buy in a list. Totals are only in the response for the owner, so the row shows them only when present. */
export default function PurchaseRow({ purchase }) {
  const count = purchase.lines?.length ?? 0
  return (
    <a href={`#/buy/${purchase.id}`} className="flex items-center gap-3 px-4 py-3.5 hover:bg-zinc-50">
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-2">
          <p className="truncate font-medium">{purchase.vendor_name}</p>
          {purchase.payment_status === 'unpaid' && <Badge tone="amber">Unpaid</Badge>}
          {purchase.deleted && <Badge tone="red">Deleted</Badge>}
        </div>
        <p className="mt-0.5 text-sm text-zinc-500">
          {formatDateTime(purchase.arrived_at)} · {count} {count === 1 ? 'item' : 'items'}
        </p>
      </div>
      {purchase.total_paise !== undefined && <p className="shrink-0 font-semibold tabular-nums">{formatRupees(purchase.total_paise)}</p>}
      <ChevronIcon className="size-4 shrink-0 text-zinc-300" />
    </a>
  )
}
