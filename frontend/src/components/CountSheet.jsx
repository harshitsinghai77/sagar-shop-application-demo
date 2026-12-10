import { useState } from 'react'
import { api, ApiError } from '../api.js'
import { formatDay, formatRupees, PACK_LABELS, packWord, utcIsoToIst } from '../lib/format.js'
import { Button, Field, Input, Notice, Sheet } from './ui.jsx'

/** STOCK-3, owner only. The counted packs are compared with the system figure. Only a lower count is saved, as wastage. */
export default function CountSheet({ batch, item, onClose, onSaved }) {
  const [text, setText] = useState('')
  const [error, setError] = useState('')
  const [saving, setSaving] = useState(false)
  const left = batch.quantity_left
  const counted = /^\d+$/.test(text.trim()) ? Number(text.trim()) : null
  const status = counted === null ? null : counted > left ? 'high' : counted === left ? 'match' : 'short'
  const missing = status === 'short' ? left - counted : 0
  const arrived = formatDay(utcIsoToIst(batch.arrived_at).date)

  async function save() {
    setError('')
    setSaving(true)
    try {
      await api('/wastage', { method: 'POST', body: { batch_id: batch.id, reason: 'count_difference', counted, note: '' } })
      onSaved(`Count saved · ${missing} ${packWord(missing)} written off`)
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not save the count. Try again.')
    } finally {
      setSaving(false)
    }
  }

  return (
    <Sheet
      open
      onClose={onClose}
      title="Count stock"
      footer={
        <Button size="lg" className="flex-1" onClick={save} disabled={status !== 'short' || saving}>
          {saving ? 'Saving…' : 'Save count'}
        </Button>
      }
    >
      <div className="space-y-6">
        {error && <Notice>{error}</Notice>}
        <div className="rounded-xl bg-zinc-50 p-3">
          <p className="font-medium">
            {item.name} · {PACK_LABELS[batch.pack_size]}
          </p>
          <p className="mt-0.5 text-sm text-zinc-600">
            Batch from {arrived} · {batch.vendor_name}
          </p>
        </div>

        <p className="text-base">
          System says <span className="font-semibold">{left} {packWord(left)}</span>. How many did you count?
        </p>

        <Field label="Packs counted">
          <Input name="counted" inputMode="numeric" autoFocus value={text} onChange={(e) => setText(e.target.value)} />
        </Field>

        {status === 'high' && <Notice>The count is higher than the stock. Enter a buy to add stock.</Notice>}
        {status === 'match' && <p className="text-sm text-zinc-600">The count matches the system. Nothing to record.</p>}
        {status === 'short' && (
          <div className="flex items-center justify-between rounded-xl bg-amber-50 px-4 py-3 ring-1 ring-inset ring-amber-200">
            <span className="text-sm font-medium text-amber-900">
              {missing} {packWord(missing)} missing
            </span>
            <span className="text-lg font-semibold tabular-nums text-amber-900">Loss {formatRupees(missing * batch.cost_paise)}</span>
          </div>
        )}
      </div>
    </Sheet>
  )
}
