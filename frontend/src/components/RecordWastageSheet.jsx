import { useState } from 'react'
import { api, ApiError } from '../api.js'
import { addDays, formatDay, formatQty, formatRupees, istToUtcIso, kgText, packLabel, paiseForGrams, parseKg, todayIST, utcIsoToIst, WASTE_REASON_LABELS } from '../lib/format.js'
import { Stepper } from './SaleCart.jsx'
import { Button, Field, Input, Notice, Sheet, Textarea } from './ui.jsx'

// Counts come from the Count sheet, so they are not offered as a reason here.
const REASONS = Object.keys(WASTE_REASON_LABELS).filter((reason) => reason !== 'count_difference')

/** WASTE-2: "Now" unless an earlier time is entered, up to 7 days back. */
function WastedAt({ value, onChange }) {
  if (!value) {
    return (
      <div className="flex items-center justify-between text-sm">
        <span className="text-zinc-600">
          Wasted at <span className="font-medium text-zinc-900">Now</span>
        </span>
        <button type="button" onClick={() => onChange(utcIsoToIst(new Date().toISOString()))} className="inline-flex min-h-11 items-center rounded-md px-3 font-medium text-zinc-900 underline underline-offset-4 hover:bg-zinc-100">
          Change
        </button>
      </div>
    )
  }
  return (
    <div className="space-y-3 rounded-xl bg-zinc-50 p-3">
      <div className="flex items-center justify-between">
        <p className="text-sm font-medium text-zinc-800">Wasted at</p>
        <button type="button" onClick={() => onChange(null)} className="inline-flex min-h-11 items-center rounded-md px-3 text-sm font-medium text-zinc-900 underline underline-offset-4 hover:bg-zinc-100">
          Use now
        </button>
      </div>
      <div className="grid grid-cols-2 gap-3">
        <Field label="Date">
          <Input type="date" name="wasted_date" min={addDays(todayIST(), -7)} max={todayIST()} value={value.date} onChange={(e) => onChange({ ...value, date: e.target.value })} />
        </Field>
        <Field label="Time">
          <Input type="time" name="wasted_time" value={value.time} onChange={(e) => onChange({ ...value, time: e.target.value })} />
        </Field>
      </div>
    </div>
  )
}

/** WASTE-1 to WASTE-4. Staff and owner both record wastage. The owner also sees its loss value as they type. initialReason and initialQuantity preset the form for Move to wastage (grams for a loose batch). */
export default function RecordWastageSheet({ batch, item, isOwner, onClose, onSaved, initialReason = null, initialQuantity = 1 }) {
  const loose = batch.pack_size === 'loose'
  const [packQty, setPackQty] = useState(initialQuantity)
  const [weightText, setWeightText] = useState(() => (loose ? kgText(initialQuantity) : ''))
  const quantity = loose ? (parseKg(weightText) ?? 0) : packQty
  const [reason, setReason] = useState(initialReason)
  const [reasonMissing, setReasonMissing] = useState(false)
  const [note, setNote] = useState('')
  const [wastedAt, setWastedAt] = useState(null)
  const [error, setError] = useState('')
  const [saving, setSaving] = useState(false)
  const left = batch.quantity_left

  async function save() {
    setError('')
    if (!reason) return setReasonMissing(true)
    if (quantity < 1 || quantity > left) return setError(`Enter up to ${formatQty(left, batch.pack_size)}`)
    let wasted
    if (wastedAt) {
      wasted = istToUtcIso(wastedAt.date, wastedAt.time)
      if (!wasted) return setError('Pick a valid date and time')
    }
    setSaving(true)
    try {
      await api('/wastage', { method: 'POST', body: { batch_id: batch.id, quantity, reason, note: note.trim(), ...(wasted && { wasted_at: wasted }) } })
      onSaved(`Wastage saved · ${formatQty(quantity, batch.pack_size)}`)
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not save the wastage. Try again.')
    } finally {
      setSaving(false)
    }
  }

  const loss = loose ? paiseForGrams(quantity, batch.cost_per_kg_paise ?? 0) : quantity * batch.cost_paise

  return (
    <Sheet
      open
      onClose={onClose}
      title="Record wastage"
      footer={
        <Button size="lg" className="flex-1" onClick={save} disabled={saving}>
          {saving ? 'Saving…' : 'Save wastage'}
        </Button>
      }
    >
      <div className="space-y-6">
        {error && <Notice>{error}</Notice>}

        <div className="rounded-xl bg-zinc-50 p-3">
          <p className="font-medium">
            {item.name} · {packLabel(batch.pack_size)}
          </p>
          <p className="mt-0.5 text-sm text-zinc-600">
            {formatQty(left, batch.pack_size)} left · Expires {formatDay(batch.expiry_date)} · {batch.vendor_name}
          </p>
        </div>

        {loose ? (
          <Field label="Weight wasted (kg)" hint={`Up to ${formatQty(left, 'loose')}`}>
            <Input name="wasted_weight" inputMode="decimal" value={weightText} onChange={(e) => setWeightText(e.target.value)} aria-invalid={quantity < 1 || quantity > left || undefined} />
          </Field>
        ) : (
          <div className="flex items-center justify-between gap-3">
            <div>
              <p className="text-sm font-medium text-zinc-700">Packs wasted</p>
              <p className="text-xs text-zinc-500">Up to {left}</p>
            </div>
            <Stepper label="packs" value={packQty} max={left} onChange={setPackQty} />
          </div>
        )}

        <div>
          <p className="mb-2 text-sm font-medium text-zinc-700">Reason</p>
          <div role="group" aria-label="Reason" className="grid grid-cols-2 gap-2">
            {REASONS.map((r) => (
              <button
                key={r}
                type="button"
                aria-pressed={reason === r}
                onClick={() => {
                  setReason(r)
                  setReasonMissing(false)
                }}
                className={`min-h-11 rounded-lg px-3 text-sm font-medium ring-1 ring-inset transition ${reason === r ? 'bg-zinc-900 text-white ring-zinc-900' : 'bg-white text-zinc-800 ring-zinc-200 hover:bg-zinc-50'}`}
              >
                {WASTE_REASON_LABELS[r]}
              </button>
            ))}
          </div>
          {reasonMissing && (
            <p role="alert" className="mt-2 text-sm text-red-600">
              Pick a reason.
            </p>
          )}
        </div>

        <Field label="Note (optional)">
          <Textarea name="note" maxLength={200} value={note} onChange={(e) => setNote(e.target.value)} />
        </Field>

        <WastedAt value={wastedAt} onChange={setWastedAt} />

        {isOwner && (
          <div className="flex items-center justify-between rounded-xl bg-amber-50 px-4 py-3 ring-1 ring-inset ring-amber-200">
            <span className="text-sm font-medium text-amber-900">Loss from this wastage</span>
            <span className="text-lg font-semibold tabular-nums text-amber-900">{formatRupees(loss)}</span>
          </div>
        )}
      </div>
    </Sheet>
  )
}
