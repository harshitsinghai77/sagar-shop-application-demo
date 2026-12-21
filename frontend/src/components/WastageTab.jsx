import { ChevronIcon } from './icons.jsx'
import { formatDateTime, formatQty, formatRupees, packLabel, WASTE_REASON_LABELS } from '../lib/format.js'
import { EmptyState, Notice, Spinner } from './ui.jsx'

function Stat({ label, value }) {
  return (
    <div className="rounded-xl bg-white px-4 py-3 ring-1 ring-zinc-200">
      <p className="text-xs text-zinc-500">{label}</p>
      <p className="mt-0.5 text-xl font-semibold tabular-nums">{value}</p>
    </div>
  )
}

/** WASTE-5: wastage from the last 30 days, newest first, with totals by reason. Owner sees the loss in rupees. */
export default function WastageTab({ wastage, isOwner, onOpen }) {
  const { data, error } = wastage
  // The collection keeps the response's "totals" object under the key "totals".
  const totals = wastage.totals.totals ?? {}
  if (error) return <Notice>{error}</Notice>
  if (!data) return <Spinner />

  const reasons = [
    ...Object.entries(totals.by_reason ?? {}).map(([reason, n]) => [reason, formatQty(n, 'pack'), n]),
    ...Object.entries(totals.grams_by_reason ?? {}).map(([reason, n]) => [reason, formatQty(n, 'loose'), n]),
  ]
    .filter(([, , n]) => n > 0)
    .sort((a, b) => b[2] - a[2])

  return (
    <>
      <p className="mb-2 text-xs font-medium uppercase tracking-wide text-zinc-500">Last 30 days</p>
      <div className={`mb-4 grid gap-2 ${isOwner ? 'grid-cols-2' : 'grid-cols-1'}`}>
        <Stat label="Packs wasted" value={totals.packs ?? 0} />
        {isOwner && <Stat label="Loss" value={formatRupees(totals.loss_paise ?? 0)} />}
        {totals.grams > 0 && <Stat label="Loose wasted" value={formatQty(totals.grams, 'loose')} />}
      </div>

      {reasons.length > 0 && (
        <section className="mb-6 rounded-xl bg-white px-4 py-2 ring-1 ring-zinc-200">
          <h2 className="pt-2 pb-1 text-sm font-semibold">By reason</h2>
          <ul className="divide-y divide-zinc-100">
            {reasons.map(([reason, quantity]) => (
              <li key={reason} className="flex justify-between py-2.5 text-sm">
                <span>{WASTE_REASON_LABELS[reason] ?? reason}</span>
                <span className="font-medium tabular-nums">{quantity}</span>
              </li>
            ))}
          </ul>
        </section>
      )}

      {data.length === 0 ? (
        <EmptyState title="No wastage in the last 30 days">Damaged, expired or spoiled packs are recorded from the Stock list.</EmptyState>
      ) : (
        <ul className="divide-y divide-zinc-100 overflow-hidden rounded-xl bg-white ring-1 ring-zinc-200">
          {data.map((entry) => (
            <li key={entry.id}>
              <button type="button" onClick={() => onOpen(entry.id)} className="flex w-full items-center gap-3 px-4 py-3 text-left hover:bg-zinc-50">
                <div className="min-w-0 flex-1">
                  <p className="truncate font-medium">
                    {entry.item_name} <span className="font-normal text-zinc-500">{packLabel(entry.pack_size)}</span>
                  </p>
                  <p className="mt-0.5 text-sm text-zinc-600">
                    {WASTE_REASON_LABELS[entry.reason]} · {formatQty(entry.quantity, entry.pack_size)}
                  </p>
                  <p className="mt-0.5 text-xs text-zinc-500">{formatDateTime(entry.wasted_at)}</p>
                </div>
                {isOwner && <p className="shrink-0 font-semibold tabular-nums">{formatRupees(entry.loss_paise)}</p>}
                <ChevronIcon className="size-4 shrink-0 text-zinc-300" />
              </button>
            </li>
          ))}
        </ul>
      )}
    </>
  )
}
