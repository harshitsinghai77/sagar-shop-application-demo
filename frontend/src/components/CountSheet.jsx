import { useState } from 'react'
import { api, ApiError } from '../api.js'
import { formatDay, formatQty, formatRupees, kgText, packLabel, paiseForGrams, parseKg, utcIsoToIst } from '../lib/format.js'
import { Button, Field, Input, Notice, Sheet } from './ui.jsx'

/** STOCK-3, owner only. The counted packs (or kg for loose stock) are compared with the system figure. Only a lower count is saved, as wastage. */
export default function CountSheet({ batch, item, onClose, onSaved }) {
  const [text, setText] = useState('')
  const [error, setError] = useState('')
  const [saving, setSaving] = useState(false)
  const loose = batch.pack_size === 'loose'
  const left = batch.quantity_left
  // Loose counts come in kg and are sent as whole grams.
  const counted = loose ? (/^0*\.?0*$/.test(text.trim()) && text.trim() ? 0 : parseKg(text)) : /^\d+$/.test(text.trim()) ? Number(text.trim()) : null
  const status = counted === null ? null : counted > left ? 'high' : counted === left ? 'match' : 'short'
  const missing = status === 'short' ? left - counted : 0
  const loss = loose ? paiseForGrams(missing, batch.cost_per_kg_paise ?? 0) : missing * batch.cost_paise
  const arrived = formatDay(utcIsoToIst(batch.arrived_at).date)

  async function save() {
    setError('')
    setSaving(true)
    try {
      await api('/wastage', { method: 'POST', body: { batch_id: batch.id, reason: 'count_difference', counted, note: '' } })
      onSaved(`Count saved · ${formatQty(missing, batch.pack_size)} written off`)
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
            {item.name} · {packLabel(batch.pack_size)}
          </p>
          <p className="mt-0.5 text-sm text-zinc-600">
            Batch from {arrived} · {batch.vendor_name}
          </p>
        </div>

        <p className="text-base">
          System says <span className="font-semibold">{formatQty(left, batch.pack_size)}</span>. How much did you count{loose ? ' (kg)' : ''}?
        </p>

        <Field label={loose ? 'Weight counted (kg)' : 'Packs counted'}>
          <Input name="counted" inputMode={loose ? 'decimal' : 'numeric'} autoFocus value={text} onChange={(e) => setText(e.target.value)} placeholder={loose ? `e.g. ${kgText(left)}` : ''} />
        </Field>

        {status === 'high' && <Notice>The count is higher than the stock. Enter a buy to add stock.</Notice>}
        {status === 'match' && <p className="text-sm text-zinc-600">The count matches the system. Nothing to record.</p>}
        {status === 'short' && (
          <div className="flex items-center justify-between rounded-xl bg-amber-50 px-4 py-3 ring-1 ring-inset ring-amber-200">
            <span className="text-sm font-medium text-amber-900">{formatQty(missing, batch.pack_size)} missing</span>
            <span className="text-lg font-semibold tabular-nums text-amber-900">Loss {formatRupees(loss)}</span>
          </div>
        )}
      </div>
    </Sheet>
  )
}
