import { billName, billTotal, MAX_BILLS } from '../lib/bills.js'
import { formatRupees } from '../lib/format.js'

const chip = 'flex h-11 shrink-0 items-center gap-1.5 whitespace-nowrap rounded-lg px-3 text-sm font-medium transition focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-amber-500'

/** SELL-10: one chip per open bill and a + New chip. Scrolls sideways on a phone. */
export default function BillStrip({ bills, activeId, onSelect, onNew }) {
  const full = bills.length >= MAX_BILLS
  return (
    <div className="mb-4">
      <div role="group" aria-label="Open bills" className="flex gap-2 overflow-x-auto pb-1">
        {bills.map((bill) => {
          const active = bill.id === activeId
          const total = billTotal(bill)
          return (
            <button
              key={bill.id}
              type="button"
              aria-pressed={active}
              onClick={() => onSelect(bill.id)}
              className={`${chip} ${active ? 'bg-zinc-900 text-white' : 'bg-white text-zinc-800 ring-1 ring-inset ring-zinc-200 hover:bg-zinc-50'}`}
            >
              <span className="max-w-36 truncate">{billName(bill)}</span>
              <span aria-hidden="true">·</span>
              <span className="tabular-nums">{total ? formatRupees(total) : 'empty'}</span>
            </button>
          )
        })}
        <button
          type="button"
          disabled={full}
          aria-describedby={full ? 'bill-limit' : undefined}
          onClick={onNew}
          className={`${chip} bg-white text-zinc-900 ring-1 ring-inset ring-zinc-300 hover:bg-zinc-50 disabled:opacity-50`}
        >
          + New
        </button>
      </div>
      {full && (
        <p id="bill-limit" className="mt-2 text-sm text-zinc-600">
          Save or discard a bill first.
        </p>
      )}
    </div>
  )
}
