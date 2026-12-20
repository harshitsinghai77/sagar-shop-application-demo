import { useEffect, useState } from 'react'
import { api, ApiError } from '../api.js'
import { formatDay, formatQty, istToUtcIso, packLabel, utcIsoToIst } from '../lib/format.js'
import Combobox, { normalize } from './Combobox.jsx'
import { PHONE } from './SchemaForm.jsx'
import { Button, Field, Input, Notice, Sheet, Spinner, Textarea } from './ui.jsx'

const MAX_DESCRIPTION = 500
const MAX_NAME = 80
const DAY_MS = 24 * 60 * 60 * 1000
const nowIst = () => utcIsoToIst(new Date().toISOString())

/** Server rules for the purchase time: not in the future, up to 60 days back. Null when it is fine. */
function purchaseError(iso) {
  if (!iso) return 'Pick a valid date and time'
  const ms = Date.parse(iso)
  if (ms > Date.now() + 10 * 60 * 1000) return 'The purchase time cannot be in the future'
  if (ms < Date.now() - 60 * DAY_MS) return 'A purchase can be up to 60 days back'
  return null
}

function BatchChoice({ selected, onClick, title, detail }) {
  return (
    <button
      type="button"
      aria-pressed={selected}
      onClick={onClick}
      className={`w-full rounded-xl px-4 py-3 text-left ring-1 ring-inset transition ${selected ? 'bg-zinc-900 text-white ring-zinc-900' : 'bg-white text-zinc-900 ring-zinc-200 hover:bg-zinc-50'}`}
    >
      <span className="block font-medium">{title}</span>
      {detail && <span className={`mt-0.5 block text-sm ${selected ? 'text-zinc-300' : 'text-zinc-500'}`}>{detail}</span>}
    </button>
  )
}

/** COMP-1, COMP-2: log a customer complaint about a bought item. The batch is picked from the batches on sale at the purchase time. */
export default function NewComplaintSheet({ items, onClose, onSaved }) {
  const [now] = useState(nowIst)
  const [itemText, setItemText] = useState('')
  const [date, setDate] = useState(now.date)
  const [time, setTime] = useState(now.time)
  const [description, setDescription] = useState('')
  const [customerName, setCustomerName] = useState('')
  const [customerPhone, setCustomerPhone] = useState('')
  const [batchPick, setBatchPick] = useState({ key: '', id: null }) // id null = Not sure
  const [submitted, setSubmitted] = useState(false)
  const [busy, setBusy] = useState(false)
  const [serverError, setServerError] = useState('')
  const [candidates, setCandidates] = useState({ key: '', rows: null, error: '' })

  const itemOptions = items.filter((i) => !i.merged_into).map((i) => ({ value: i.id, label: i.name, hint: i.category, item: i }))
  const item = itemOptions.find((o) => normalize(o.label) === normalize(itemText))?.item
  const purchasedAt = istToUtcIso(date, time)
  const timeProblem = purchaseError(purchasedAt)
  // Batches are fetched again whenever the item or the purchase time changes. A pick made for other values does not apply.
  const candidateKey = item && !timeProblem ? `${item.id}|${purchasedAt}` : ''
  const batchId = batchPick.key === candidateKey ? batchPick.id : null

  useEffect(() => {
    if (!candidateKey) return
    const [itemId, at] = candidateKey.split('|')
    let current = true
    api(`/complaints/batches?item_id=${encodeURIComponent(itemId)}&at=${encodeURIComponent(at)}`)
      .then((data) => current && setCandidates({ key: candidateKey, rows: data.batches, error: '' }))
      .catch((err) => current && setCandidates({ key: candidateKey, rows: null, error: err.message }))
    return () => {
      current = false
    }
  }, [candidateKey])

  function validate() {
    const e = {}
    if (!item) e.item = 'Pick an item from the list'
    if (timeProblem) e.time = timeProblem
    if (!description.trim()) e.description = 'Describe what the customer said or found'
    else if (description.trim().length > MAX_DESCRIPTION) e.description = `At most ${MAX_DESCRIPTION} characters`
    if (customerName.trim().length > MAX_NAME) e.name = `At most ${MAX_NAME} characters`
    if (customerPhone.trim() && !PHONE.test(customerPhone.trim())) e.phone = 'Enter a phone number'
    return e
  }

  const errors = submitted ? validate() : {}
  const hasErrors = submitted && Object.keys(errors).length > 0
  const loaded = candidates.key === candidateKey
  const candidateRows = loaded ? candidates.rows ?? [] : []

  async function save(e) {
    e.preventDefault()
    setSubmitted(true)
    setServerError('')
    if (Object.keys(validate()).length) return
    setBusy(true)
    try {
      const body = {
        item_id: item.id,
        purchased_at: purchasedAt,
        description: description.trim(),
        customer_name: customerName.trim(),
        customer_phone: customerPhone.trim(),
        ...(batchId && { batch_id: batchId }),
      }
      onSaved(await api('/complaints', { method: 'POST', body }))
    } catch (err) {
      setServerError(err instanceof ApiError ? err.message : 'Could not save the complaint. Try again.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <Sheet
      open
      onClose={onClose}
      title="New complaint"
      footer={
        <>
          <Button variant="secondary" className="flex-1" onClick={onClose}>
            Cancel
          </Button>
          <Button className="flex-1" type="submit" form="complaint-form" disabled={busy}>
            {busy ? 'Saving…' : 'Save complaint'}
          </Button>
        </>
      }
    >
      <form id="complaint-form" className="space-y-6" onSubmit={save} noValidate>
        {serverError && <Notice>{serverError}</Notice>}
        {hasErrors && <Notice>Fix the fields marked in red, then save.</Notice>}

        <Field label="Item" error={errors.item}>
          <Combobox name="item" value={itemText} onChange={setItemText} options={itemOptions} onSelect={(o) => setItemText(o.label)} placeholder="Type an item name" invalid={!!errors.item} />
        </Field>

        <div className="grid grid-cols-2 gap-3">
          <Field label="Bought on" error={errors.time}>
            <Input name="purchase_date" type="date" value={date} onChange={(e) => setDate(e.target.value)} aria-invalid={!!errors.time || undefined} />
          </Field>
          <Field label="Time">
            <Input name="purchase_time" type="time" value={time} onChange={(e) => setTime(e.target.value)} />
          </Field>
        </div>

        <Field label="What happened" error={errors.description}>
          <Textarea name="description" rows={3} value={description} onChange={(e) => setDescription(e.target.value)} placeholder="e.g. Ladoo was dry and stale" aria-invalid={!!errors.description || undefined} />
        </Field>

        <div className="grid grid-cols-2 gap-3">
          <Field label="Customer name" hint="Optional" error={errors.name}>
            <Input name="customer_name" value={customerName} onChange={(e) => setCustomerName(e.target.value)} aria-invalid={!!errors.name || undefined} />
          </Field>
          <Field label="Customer phone" hint="Optional" error={errors.phone}>
            <Input name="customer_phone" type="tel" inputMode="tel" value={customerPhone} onChange={(e) => setCustomerPhone(e.target.value)} aria-invalid={!!errors.phone || undefined} />
          </Field>
        </div>

        <section className="space-y-3">
          <div>
            <p className="text-sm font-medium text-zinc-700">Which batch?</p>
            <p className="text-xs text-zinc-500">Batches of this item on sale at the purchase time. Pick Not sure if you cannot tell.</p>
          </div>
          {!item ? (
            <p className="text-sm text-zinc-500">Pick an item to see its batches.</p>
          ) : timeProblem ? (
            <p className="text-sm text-zinc-500">Fix the purchase time to see its batches.</p>
          ) : !loaded ? (
            <Spinner />
          ) : candidates.error ? (
            <Notice>{candidates.error}</Notice>
          ) : (
            <>
              {candidateRows.map((batch) => (
                <BatchChoice
                  key={batch.id}
                  selected={batchId === batch.id}
                  onClick={() => setBatchPick({ key: candidateKey, id: batch.id })}
                  title={`Arrived ${formatDay(utcIsoToIst(batch.arrived_at).date)} · ${batch.vendor_name}`}
                  detail={`${packLabel(batch.pack_size)} · Expires ${formatDay(batch.expiry_date)} · ${batch.quantity_left > 0 ? `${formatQty(batch.quantity_left, batch.pack_size)} left` : 'Sold out'}`}
                />
              ))}
              {candidateRows.length === 0 && <p className="text-sm text-zinc-500">No batch of this item was on sale then. Save with Not sure.</p>}
            </>
          )}
          {item && !timeProblem && loaded && !candidates.error && <BatchChoice selected={batchId === null} onClick={() => setBatchPick({ key: candidateKey, id: null })} title="Not sure" detail="Save without a batch" />}
        </section>
      </form>
    </Sheet>
  )
}
