import { useEffect, useState } from 'react'
import { api, ApiError } from '../api.js'
import History from './History.jsx'
import { Badge, Button, Field, Input, Notice, Segmented, Sheet, Spinner } from './ui.jsx'
import { formatDateTime, formatDay, formatQty, formatRupees, packLabel, PAYMENT_LABELS, todayIST } from '../lib/format.js'

const MAX_BILL = 40
const isDate = (text) => /^\d{4}-\d{2}-\d{2}$/.test(text)

/** Stock from this buy is still on the shelf only when every batch has all its packs left. */
const stockUntouched = (purchase) => (purchase.batches ?? []).every((b) => b.quantity_left === b.quantity)

function LineRow({ line, batches }) {
  const batch = batches?.find((b) => b.id === line.batch_id)
  const loose = line.pack_size === 'loose'
  const costParts = line.cost_paise !== undefined ? [`${formatRupees(line.cost_paise)}/pack`, formatRupees(line.line_total_paise)] : []
  if (line.cost_per_kg_paise !== undefined) costParts.push(`${formatRupees(line.cost_per_kg_paise)}/kg`, formatRupees(line.line_total_paise))
  return (
    <li className="py-3">
      <p className="font-medium">{line.item_name}</p>
      <p className="mt-0.5 text-sm text-zinc-600">
        {[packLabel(line.pack_size), formatQty(line.quantity, line.pack_size), ...costParts].join(' · ')}
      </p>
      <p className="mt-0.5 text-xs text-zinc-500">
        Expires {formatDay(line.expiry_date)}
        {batch && (loose ? ` · ${formatQty(batch.quantity_left, 'loose')} of ${formatQty(line.quantity, 'loose')} left` : ` · ${batch.quantity_left} of ${line.quantity} left`)}
      </p>
    </li>
  )
}

/** Header and payment fields can change after save. Lines cannot, so a wrong line means deleting the buy. */
export default function PurchaseSheet({ id, onClose, onChanged }) {
  const [purchase, setPurchase] = useState(null)
  const [loadError, setLoadError] = useState('')
  const [tab, setTab] = useState('details')
  const [actionError, setActionError] = useState('')
  const [busy, setBusy] = useState(false)
  const [paidOn, setPaidOn] = useState(todayIST)
  const [editingBill, setEditingBill] = useState(false)
  const [billText, setBillText] = useState('')
  const [confirmDelete, setConfirmDelete] = useState(false)

  function load() {
    setLoadError('')
    return api(`/purchases/${id}`)
      .then(setPurchase)
      .catch((err) => setLoadError(err.message))
  }
  useEffect(() => {
    load()
  }, [id])

  /** PUT the header and payment fields. Unchanged fields are sent too, so the server sees the full state. */
  async function update(changes) {
    setBusy(true)
    setActionError('')
    try {
      const saved = await api(`/purchases/${id}`, {
        method: 'PUT',
        body: {
          version: purchase.version,
          bill_number: purchase.bill_number ?? '',
          payment_type: purchase.payment_type,
          payment_status: purchase.payment_status,
          paid_on: purchase.paid_on ?? null,
          ...changes,
        },
      })
      setPurchase((p) => ({ ...p, ...saved }))
      onChanged(saved)
      setEditingBill(false)
    } catch (err) {
      setActionError(err instanceof ApiError && err.status === 409 ? 'This buy was changed by someone else. Reload it to see the latest.' : err.message)
    } finally {
      setBusy(false)
    }
  }

  async function remove() {
    setBusy(true)
    setActionError('')
    try {
      const saved = await api(`/purchases/${id}?version=${purchase.version}`, { method: 'DELETE' })
      const gone = { ...purchase, ...saved, deleted: true }
      setPurchase(gone)
      onChanged(gone)
      setConfirmDelete(false)
    } catch (err) {
      setActionError(err.message)
    } finally {
      setBusy(false)
    }
  }

  function startEditBill() {
    setBillText(purchase.bill_number ?? '')
    setEditingBill(true)
  }

  const title = purchase ? purchase.vendor_name : 'Buy'
  const canEdit = purchase && !purchase.deleted

  return (
    <Sheet open onClose={onClose} title={title}>
      {!purchase ? (
        loadError ? <Notice>{loadError}</Notice> : <Spinner />
      ) : (
        <>
          <div className="mb-4">
            <Segmented options={[{ value: 'details', label: 'Details' }, { value: 'history', label: 'History' }]} value={tab} onChange={setTab} />
          </div>

          {tab === 'history' ? (
            <History kind="purchase" id={id} />
          ) : (
            <div className="space-y-6">
              {purchase.deleted && (
                <Notice tone="warning" title="This buy was deleted">
                  Its stock was removed. The record stays in history.
                </Notice>
              )}
              {actionError && <Notice>{actionError}</Notice>}

              <dl className="grid grid-cols-2 gap-x-4 gap-y-3 text-sm">
                <div>
                  <dt className="text-zinc-500">Arrived</dt>
                  <dd className="font-medium">{formatDateTime(purchase.arrived_at)}</dd>
                </div>
                <div>
                  <dt className="text-zinc-500">Entered by</dt>
                  <dd className="font-medium">
                    {purchase.created_by} · {formatDateTime(purchase.created_at)}
                  </dd>
                </div>
                <div>
                  <dt className="text-zinc-500">Payment</dt>
                  <dd className="flex flex-wrap items-center gap-2 font-medium">
                    {PAYMENT_LABELS[purchase.payment_type]}
                    <Badge tone={purchase.payment_status === 'paid' ? 'green' : 'amber'}>{PAYMENT_LABELS[purchase.payment_status]}</Badge>
                  </dd>
                </div>
                {purchase.paid_on && (
                  <div>
                    <dt className="text-zinc-500">Paid on</dt>
                    <dd className="font-medium">{formatDay(purchase.paid_on)}</dd>
                  </div>
                )}
                {purchase.total_paise !== undefined && (
                  <div>
                    <dt className="text-zinc-500">Total</dt>
                    <dd className="text-base font-semibold">{formatRupees(purchase.total_paise)}</dd>
                  </div>
                )}
                <div className="col-span-2">
                  <dt className="text-zinc-500">Bill number</dt>
                  <dd className="mt-1">
                    {editingBill ? (
                      <form
                        className="flex gap-2"
                        onSubmit={(e) => {
                          e.preventDefault()
                          if (billText.trim().length > MAX_BILL) return setActionError(`Bill number: at most ${MAX_BILL} characters`)
                          update({ bill_number: billText.trim() })
                        }}
                      >
                        <Input name="bill_number" aria-label="Bill number" value={billText} onChange={(e) => setBillText(e.target.value)} autoFocus />
                        <Button type="submit" disabled={busy}>
                          Save
                        </Button>
                        <Button type="button" variant="secondary" onClick={() => setEditingBill(false)}>
                          Cancel
                        </Button>
                      </form>
                    ) : (
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-medium">{purchase.bill_number || '—'}</span>
                        {canEdit && (
                          <Button size="sm" variant="ghost" onClick={startEditBill}>
                            Edit
                          </Button>
                        )}
                      </div>
                    )}
                  </dd>
                </div>
              </dl>

              {canEdit && purchase.payment_status === 'unpaid' && (
                <form
                  className="space-y-3 rounded-xl bg-amber-50 p-4 ring-1 ring-inset ring-amber-200"
                  onSubmit={(e) => {
                    e.preventDefault()
                    if (!isDate(paidOn)) return setActionError('Pick the date it was paid')
                    update({ payment_status: 'paid', paid_on: paidOn })
                  }}
                >
                  <p className="text-sm font-medium text-amber-900">Not paid yet</p>
                  <div className="flex items-end gap-2">
                    <Field label="Paid on" className="flex-1">
                      <Input name="paid_on" type="date" value={paidOn} onChange={(e) => setPaidOn(e.target.value)} />
                    </Field>
                    <Button type="submit" disabled={busy}>
                      Mark paid
                    </Button>
                  </div>
                </form>
              )}

              <section>
                <h3 className="text-sm font-medium text-zinc-700">Items</h3>
                <ul className="mt-1 divide-y divide-zinc-100">
                  {purchase.lines.map((line) => (
                    <LineRow key={line.line_no} line={line} batches={purchase.batches} />
                  ))}
                </ul>
              </section>

              {canEdit && (
                <section className="border-t border-zinc-100 pt-4">
                  {confirmDelete ? (
                    <div className="space-y-3">
                      <p className="text-sm font-medium text-zinc-800">Delete this buy? Stock from it will be removed.</p>
                      <div className="flex gap-2">
                        <Button variant="secondary" className="flex-1" onClick={() => setConfirmDelete(false)}>
                          Keep buy
                        </Button>
                        <Button variant="danger" className="flex-1" onClick={remove} disabled={busy}>
                          Yes, delete
                        </Button>
                      </div>
                    </div>
                  ) : (
                    stockUntouched(purchase) && (
                      <Button variant="danger" className="w-full" onClick={() => setConfirmDelete(true)}>
                        Delete buy
                      </Button>
                    )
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
