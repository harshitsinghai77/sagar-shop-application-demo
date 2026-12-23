import { useEffect, useState } from 'react'
import { api } from '../api.js'
import { formatDateTime, formatQty, formatRupees, formatTime, packLabel, PAYMENT_MODE_LABELS, perWeightText } from '../lib/format.js'
import History from './History.jsx'
import { Badge, Button, Notice, Segmented, Sheet, Spinner } from './ui.jsx'

const LATE_AFTER_MS = 5 * 60 * 1000 // SELL-6: say "Entered later" only past this gap

/** One sale: both prices per line, when it was entered, history, and the owner's void (AUD-2: soft delete). */
export default function SaleSheet({ id, isOwner, onClose, onChanged }) {
  const [sale, setSale] = useState(null)
  const [loadError, setLoadError] = useState('')
  const [tab, setTab] = useState('details')
  const [confirmVoid, setConfirmVoid] = useState(false)
  const [busy, setBusy] = useState(false)
  const [actionError, setActionError] = useState('')

  useEffect(() => {
    api(`/sales/${id}`)
      .then(setSale)
      .catch((err) => setLoadError(err.message))
  }, [id])

  async function voidSale() {
    setBusy(true)
    setActionError('')
    try {
      const voided = await api(`/sales/${id}?version=${sale.version}`, { method: 'DELETE' })
      setSale({ ...sale, ...voided, deleted: true })
      setConfirmVoid(false)
      onChanged()
    } catch (err) {
      setActionError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const late = sale && Math.abs(Date.parse(sale.created_at) - Date.parse(sale.sold_at)) > LATE_AFTER_MS
  // SELL-11: discount_paise includes the bill discount, so show the price-only part on its own row
  const billDiscountPaise = sale?.bill_discount_paise ?? 0
  const priceDiscountPaise = (sale?.discount_paise ?? 0) - billDiscountPaise

  return (
    <Sheet open onClose={onClose} title={sale ? `Sale ${formatRupees(sale.total_paise)}` : 'Sale'}>
      {!sale ? (
        loadError ? <Notice>{loadError}</Notice> : <Spinner />
      ) : (
        <>
          <div className="mb-4">
            <Segmented options={[{ value: 'details', label: 'Details' }, { value: 'history', label: 'History' }]} value={tab} onChange={setTab} />
          </div>

          {tab === 'history' ? (
            <History kind="sale" id={id} />
          ) : (
            <div className="space-y-6">
              {sale.deleted && (
                <Notice tone="warning" title="This sale was voided">
                  Its packs went back to stock. The record stays in history.
                </Notice>
              )}
              {actionError && <Notice>{actionError}</Notice>}

              <dl className="grid grid-cols-2 gap-x-4 gap-y-3 text-sm">
                <div>
                  <dt className="text-zinc-500">Sold</dt>
                  <dd className="font-medium">{formatDateTime(sale.sold_at)}</dd>
                  {late && <dd className="mt-0.5 text-xs text-amber-700">Entered later at {formatTime(sale.created_at)}</dd>}
                </div>
                <div>
                  <dt className="text-zinc-500">Payment</dt>
                  <dd className="font-medium">{PAYMENT_MODE_LABELS[sale.payment_mode]}</dd>
                </div>
                <div className="col-span-2">
                  <dt className="text-zinc-500">Entered by</dt>
                  <dd className="font-medium">
                    {sale.created_by} · {formatDateTime(sale.created_at)}
                  </dd>
                </div>
              </dl>

              <section>
                <h3 className="text-sm font-medium text-zinc-700">Items</h3>
                <ul className="mt-1 divide-y divide-zinc-100">
                  {sale.lines.map((line) => {
                    const discounted = line.charged_price_paise < line.standard_price_paise
                    return (
                      <li key={line.line_no} className="flex items-start justify-between gap-3 py-3">
                        <div className="min-w-0">
                          <p className="font-medium">{line.item_name}</p>
                          <p className="mt-0.5 text-sm text-zinc-600">
                            {packLabel(line.pack_size)} · {line.pack_size === 'loose' ? `${formatQty(line.quantity, 'loose')} at ${formatRupees(line.charged_price_paise)} per ${perWeightText(line.price_grams ?? 1000)}` : `${line.quantity} × ${formatRupees(line.charged_price_paise)}`}
                          </p>
                          {discounted && (
                            <p className="mt-0.5 flex flex-wrap items-center gap-2 text-xs text-zinc-500">
                              Standard <s>{formatRupees(line.standard_price_paise)}</s> per {line.pack_size === 'loose' ? perWeightText(line.price_grams ?? 1000) : 'pack'} <Badge tone="amber">Discount</Badge>
                            </p>
                          )}
                        </div>
                        <p className="font-semibold tabular-nums">{formatRupees(line.line_total_paise)}</p>
                      </li>
                    )
                  })}
                </ul>
              </section>

              <div className="space-y-1 border-t border-zinc-100 pt-4">
                {priceDiscountPaise > 0 && (
                  <div className="flex justify-between text-sm text-zinc-600">
                    <span>Price discounts</span>
                    <span className="tabular-nums">{formatRupees(priceDiscountPaise)}</span>
                  </div>
                )}
                {billDiscountPaise > 0 && (
                  <>
                    <div className="flex justify-between text-sm text-zinc-600">
                      <span>Subtotal</span>
                      <span className="tabular-nums">{formatRupees(sale.subtotal_paise)}</span>
                    </div>
                    <div className="flex justify-between text-sm text-zinc-600">
                      <span>Bill discount</span>
                      <span className="tabular-nums">-{formatRupees(billDiscountPaise)}</span>
                    </div>
                  </>
                )}
                <div className="flex justify-between text-base font-semibold">
                  <span>Total</span>
                  <span className="tabular-nums">{formatRupees(sale.total_paise)}</span>
                </div>
              </div>

              {isOwner && !sale.deleted && (
                <section className="border-t border-zinc-100 pt-4">
                  {confirmVoid ? (
                    <div className="space-y-3">
                      <p className="text-sm font-medium text-zinc-800">Void this sale? The packs go back to stock.</p>
                      <div className="flex gap-2">
                        <Button variant="secondary" className="flex-1" onClick={() => setConfirmVoid(false)}>
                          Keep sale
                        </Button>
                        <Button variant="danger" className="flex-1" onClick={voidSale} disabled={busy}>
                          Yes, void
                        </Button>
                      </div>
                    </div>
                  ) : (
                    <Button variant="danger" className="w-full" onClick={() => setConfirmVoid(true)}>
                      Void sale
                    </Button>
                  )}
                </section>
              )}
            </div>
          )}
        </>
      )}
    </Sheet>
  )
}
