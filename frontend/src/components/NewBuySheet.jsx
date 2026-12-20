import { useState } from 'react'
import { api, ApiError } from '../api.js'
import Combobox, { normalize } from './Combobox.jsx'
import { PlusIcon, XIcon } from './icons.jsx'
import { Button, Field, Input, Notice, Segmented, Sheet, Toggle } from './ui.jsx'
import { addDays, formatRupees, istToUtcIso, packLabel, paiseForGrams, parseKg, todayIST, toPaise, utcIsoToIst } from '../lib/format.js'

const MAX_LINES = 40
const MAX_QTY = 10000
const MAX_GRAMS = 1_000_000 // loose weight per buy line (1,000 kg), server limit
const MAX_PAISE = 10000000 // cost per pack, 1 to 1,00,000 rupees
const MAX_BILL = 40
const DAY_MS = 24 * 60 * 60 * 1000
const isDate = (text) => /^\d{4}-\d{2}-\d{2}$/.test(text)

let lineCounter = 0
const newLine = () => ({ key: ++lineCounter, itemText: '', packSize: '', quantity: '1', cost: '', expiry: '', expiryEdited: false })

/** Exact (ignoring case and spaces) match of typed text to a list option. The list is only the master data, so no free text gets through. */
const exactOption = (options, text) => options.find((o) => normalize(o.label) === normalize(text))

/** A single pack size is always used. Otherwise the picked one counts only if the item still has it. Loose items are always 'loose'. */
function packOf(item, line) {
  if (item.sold_loose) return 'loose'
  const sizes = item.pack_sizes.map((p) => p.size)
  return sizes.length === 1 ? sizes[0] : sizes.includes(line.packSize) ? line.packSize : ''
}

/** Expiry defaults to arrival date plus shelf life until the user types a date. */
const expiryOf = (line, arrivalDate, item) => (line.expiryEdited || !item || !isDate(arrivalDate) ? line.expiry : addDays(arrivalDate, item.shelf_life_days))

function arrivalError(date, time) {
  const iso = istToUtcIso(date, time)
  if (!iso) return 'Pick a date and time'
  const ms = Date.parse(iso)
  if (ms > Date.now() + 10 * 60 * 1000) return 'Arrival cannot be in the future'
  if (ms < Date.now() - 60 * DAY_MS) return 'Arrival can be at most 60 days ago'
  return ''
}

function lineErrors(line, item, arrivalDate) {
  const e = {}
  if (!item) e.item = 'Pick an item from the list'
  else if (!packOf(item, line)) e.pack = 'Choose a pack size'
  if (item?.sold_loose) {
    if (!parseKg(line.quantity) || parseKg(line.quantity) > MAX_GRAMS) e.quantity = 'Enter the weight in kg, like 2.5 (up to 3 decimals)'
  } else {
    const quantity = Number(line.quantity)
    if (!Number.isInteger(quantity) || quantity < 1 || quantity > MAX_QTY) e.quantity = `Enter a whole number from 1 to ${MAX_QTY}`
  }
  const paise = toPaise(line.cost)
  if (!paise || paise > MAX_PAISE) e.cost = item?.sold_loose ? 'Enter the cost per kg, like 800' : 'Enter the cost per pack, like 420 or 42.50'
  const expiry = item ? expiryOf(line, arrivalDate, item) : line.expiry
  if (!isDate(expiry)) e.expiry = 'Pick an expiry date'
  else if (isDate(arrivalDate) && expiry < arrivalDate) e.expiry = 'Expiry cannot be before the arrival date'
  return e
}

/** Line total in paise, or null while the line is incomplete. Loose lines price grams at cost per kg. Integer math only. */
function lineTotal(line, item) {
  const paise = toPaise(line.cost)
  if (item?.sold_loose) {
    const grams = parseKg(line.quantity)
    return paise && grams ? paiseForGrams(grams, paise) : null
  }
  const quantity = Number(line.quantity)
  return paise && Number.isInteger(quantity) && quantity > 0 ? quantity * paise : null
}

function Stepper({ value, onChange }) {
  const step = (delta) => onChange(String(Math.min(MAX_QTY, Math.max(1, (Number(value) || 0) + delta))))
  const button = 'flex size-11 shrink-0 items-center justify-center rounded-lg bg-zinc-100 text-xl font-medium text-zinc-800 hover:bg-zinc-200 disabled:opacity-40'
  return (
    <div className="flex items-center gap-2">
      <button type="button" aria-label="One less" className={button} onClick={() => step(-1)} disabled={Number(value) <= 1}>
        −
      </button>
      <Input name="quantity" inputMode="numeric" aria-label="Packs" value={value} onChange={(e) => onChange(e.target.value)} className="text-center font-medium tabular-nums" />
      <button type="button" aria-label="One more" className={button} onClick={() => step(1)} disabled={Number(value) >= MAX_QTY}>
        +
      </button>
    </div>
  )
}

function BuyLine({ index, line, itemOptions, arrivalDate, errors, onChange, onRemove, canRemove }) {
  const option = exactOption(itemOptions, line.itemText)
  const item = option?.item
  const pack = item ? packOf(item, line) : ''
  const expiry = item ? expiryOf(line, arrivalDate, item) : line.expiry
  const total = lineTotal(line, item)
  const set = (changes) => onChange({ ...line, ...changes })

  return (
    <section className="space-y-3 rounded-xl p-4 ring-1 ring-zinc-200" aria-label={`Item ${index + 1}`}>
      <div className="flex items-center justify-between">
        <h3 className="text-sm font-medium text-zinc-500">Item {index + 1}</h3>
        {canRemove && (
          <button type="button" onClick={onRemove} className="-mr-2 rounded-lg p-2 text-zinc-500 hover:bg-zinc-100" aria-label={`Remove item ${index + 1}`}>
            <XIcon className="size-4" />
          </button>
        )}
      </div>

      <Field label="Item" error={errors.item}>
        <Combobox
          name="item"
          value={line.itemText}
          onChange={(text) => set({ itemText: text })}
          options={itemOptions}
          onSelect={(o) => set({ itemText: o.label })}
          placeholder="Type an item name"
          invalid={!!errors.item}
        />
      </Field>

      {item && !item.sold_loose && (
        <div>
          <p className="mb-1.5 text-sm font-medium text-zinc-700">Pack size</p>
          <div className="flex flex-wrap gap-2">
            {item.pack_sizes.map((p) => (
              <button
                key={p.size}
                type="button"
                aria-pressed={pack === p.size}
                onClick={() => set({ packSize: p.size })}
                className={`h-11 min-w-16 rounded-lg px-4 text-sm font-medium ring-1 ring-inset transition ${pack === p.size ? 'bg-zinc-900 text-white ring-zinc-900' : 'bg-white text-zinc-800 ring-zinc-200 hover:bg-zinc-50'}`}
              >
                {packLabel(p.size)}
              </button>
            ))}
          </div>
          {errors.pack && <p className="mt-1.5 text-sm text-red-600">{errors.pack}</p>}
        </div>
      )}

      <div className="grid grid-cols-2 gap-3">
        {item?.sold_loose ? (
          <Field label="Weight (kg)" error={errors.quantity}>
            <Input name="weight" inputMode="decimal" value={line.quantity} placeholder="e.g. 2.5" onChange={(e) => set({ quantity: e.target.value })} aria-invalid={!!errors.quantity || undefined} />
          </Field>
        ) : (
          <Field label="Packs" error={errors.quantity}>
            <Stepper value={line.quantity} onChange={(quantity) => set({ quantity })} />
          </Field>
        )}
        <Field label={item?.sold_loose ? 'Cost per kg' : 'Cost per pack'} error={errors.cost}>
          <div className="relative">
            <span className="pointer-events-none absolute top-1/2 left-3 -translate-y-1/2 text-sm text-zinc-400">₹</span>
            <Input name="cost" inputMode="decimal" value={line.cost} placeholder="0" onChange={(e) => set({ cost: e.target.value })} className="pl-7" aria-invalid={!!errors.cost || undefined} />
          </div>
        </Field>
      </div>

      <div className="grid grid-cols-2 gap-3">
        <Field label="Expiry date" error={errors.expiry}>
          <Input name="expiry" type="date" value={expiry} onChange={(e) => set({ expiry: e.target.value, expiryEdited: true })} aria-invalid={!!errors.expiry || undefined} />
        </Field>
        <div className="flex flex-col justify-end">
          <span className="mb-1.5 text-sm font-medium text-zinc-700">Line total</span>
          <p className="flex h-11 items-center text-base font-semibold tabular-nums">{total === null ? '—' : formatRupees(total)}</p>
        </div>
      </div>
    </section>
  )
}

/** Record a vendor bill: one vendor, arrival time, payment, and up to 40 lines of item, pack, quantity and cost. */
export default function NewBuySheet({ vendors, items, onClose, onSaved }) {
  const now = utcIsoToIst(new Date().toISOString())
  const vendorOptions = vendors.filter((v) => v.active).map((v) => ({ value: v.id, label: v.name }))
  const itemOptions = items.filter((i) => i.active && !i.merged_into).map((i) => ({ value: i.id, label: i.name, hint: i.category, item: i }))

  const [vendorText, setVendorText] = useState(() => vendors.find((v) => v.is_main && v.active)?.name ?? '')
  const [arrivalDate, setArrivalDate] = useState(now.date)
  const [arrivalTime, setArrivalTime] = useState(now.time)
  const [billNumber, setBillNumber] = useState('')
  const [paymentType, setPaymentType] = useState('on_delivery')
  const [paid, setPaid] = useState(true)
  const [paidOn, setPaidOn] = useState(todayIST)
  const [lines, setLines] = useState(() => [newLine()])
  const [submitted, setSubmitted] = useState(false)
  const [busy, setBusy] = useState(false)
  const [serverError, setServerError] = useState('')

  const vendor = exactOption(vendorOptions, vendorText)
  const errors = submitted ? validate() : {}
  const hasErrors = submitted && (errors.vendor || errors.arrival || errors.bill || errors.paidOn || Object.keys(errors.lines).length > 0)
  const total = lines.reduce((sum, line) => sum + (lineTotal(line, exactOption(itemOptions, line.itemText)?.item) ?? 0), 0)

  function validate() {
    const e = { lines: {} }
    if (!vendor) e.vendor = 'Pick a vendor from the list'
    e.arrival = arrivalError(arrivalDate, arrivalTime)
    if (billNumber.trim().length > MAX_BILL) e.bill = `At most ${MAX_BILL} characters`
    if (paid && !isDate(paidOn)) e.paidOn = 'Pick the date it was paid'
    for (const line of lines) {
      const option = exactOption(itemOptions, line.itemText)
      const le = lineErrors(line, option?.item, arrivalDate)
      if (Object.keys(le).length) e.lines[line.key] = le
    }
    return e
  }

  function changeLine(next) {
    setLines((ls) => ls.map((l) => (l.key === next.key ? next : l)))
  }

  function changePayment(type) {
    setPaymentType(type)
    if (type === 'credit') setPaid(false)
  }

  async function save(e) {
    e.preventDefault()
    setSubmitted(true)
    setServerError('')
    if (Object.values(validate()).some((v) => (typeof v === 'object' ? Object.keys(v).length : v))) return
    const body = {
      vendor_id: vendor.value,
      arrived_at: istToUtcIso(arrivalDate, arrivalTime),
      bill_number: billNumber.trim(),
      payment_type: paymentType,
      payment_status: paid ? 'paid' : 'unpaid',
      paid_on: paid ? paidOn : null,
      lines: lines.map((line) => {
        const item = exactOption(itemOptions, line.itemText).item
        const common = { item_id: item.id, pack_size: packOf(item, line), expiry_date: expiryOf(line, arrivalDate, item) }
        return item.sold_loose
          ? { ...common, quantity: parseKg(line.quantity), cost_per_kg_paise: toPaise(line.cost) }
          : { ...common, quantity: Number(line.quantity), cost_paise: toPaise(line.cost) }
      }),
    }
    setBusy(true)
    try {
      onSaved(await api('/purchases', { method: 'POST', body }))
    } catch (err) {
      setServerError(err instanceof ApiError ? err.message : 'Could not save the buy. Try again.')
    } finally {
      setBusy(false)
    }
  }

  const options = [
    { value: 'on_delivery', label: 'Pay on delivery' },
    { value: 'credit', label: 'Credit' },
  ]

  return (
    <Sheet
      open
      onClose={onClose}
      title="New buy"
      footer={
        <div className="flex w-full flex-col gap-3">
          <div className="flex items-baseline justify-between">
            <span className="text-sm text-zinc-500">Bill total</span>
            <span className="text-lg font-semibold tabular-nums">{formatRupees(total)}</span>
          </div>
          <div className="flex gap-2">
            <Button variant="secondary" className="flex-1" onClick={onClose}>
              Cancel
            </Button>
            <Button className="flex-1" type="submit" form="buy-form" disabled={busy}>
              {busy ? 'Saving…' : 'Save buy'}
            </Button>
          </div>
        </div>
      }
    >
      <form id="buy-form" className="space-y-6" onSubmit={save} noValidate>
        {serverError && <Notice>{serverError}</Notice>}
        {hasErrors && <Notice>Fix the fields marked in red, then save.</Notice>}

        <section className="grid grid-cols-2 gap-3">
          <Field label="Vendor" error={errors.vendor} className="col-span-2">
            <Combobox
              name="vendor"
              value={vendorText}
              onChange={setVendorText}
              options={vendorOptions}
              onSelect={(o) => setVendorText(o.label)}
              placeholder="Type a vendor name"
              invalid={!!errors.vendor}
            />
          </Field>
          <Field label="Arrival date" error={errors.arrival}>
            <Input name="arrival_date" type="date" value={arrivalDate} onChange={(e) => setArrivalDate(e.target.value)} aria-invalid={!!errors.arrival || undefined} />
          </Field>
          <Field label="Arrival time">
            <Input name="arrival_time" type="time" value={arrivalTime} onChange={(e) => setArrivalTime(e.target.value)} />
          </Field>
          <Field label="Bill number" hint="Optional" error={errors.bill} className="col-span-2">
            <Input name="bill_number" value={billNumber} onChange={(e) => setBillNumber(e.target.value)} placeholder="e.g. A-1021" aria-invalid={!!errors.bill || undefined} />
          </Field>
        </section>

        <section className="space-y-3">
          <p className="text-sm font-medium text-zinc-700">Payment</p>
          <Segmented options={options} value={paymentType} onChange={changePayment} />
          <Toggle name="paid" label="Paid" description={paymentType === 'credit' ? 'Turn on once the vendor is paid' : 'Turn off if the vendor is not paid yet'} checked={paid} onChange={setPaid} />
          {paid && (
            <Field label="Paid on" error={errors.paidOn}>
              <Input name="paid_on" type="date" value={paidOn} onChange={(e) => setPaidOn(e.target.value)} aria-invalid={!!errors.paidOn || undefined} />
            </Field>
          )}
        </section>

        <section className="space-y-3">
          <p className="text-sm font-medium text-zinc-700">Items</p>
          {lines.map((line, i) => (
            <BuyLine
              key={line.key}
              index={i}
              line={line}
              itemOptions={itemOptions}
              arrivalDate={arrivalDate}
              errors={errors.lines?.[line.key] ?? {}}
              onChange={changeLine}
              onRemove={() => setLines((ls) => ls.filter((l) => l.key !== line.key))}
              canRemove={lines.length > 1}
            />
          ))}
          <Button
            type="button"
            variant="secondary"
            className="w-full"
            disabled={lines.length >= MAX_LINES}
            onClick={() => setLines((ls) => [...ls, newLine()])}
          >
            <PlusIcon className="size-4" /> {lines.length >= MAX_LINES ? `Up to ${MAX_LINES} items per buy` : 'Add item'}
          </Button>
        </section>
      </form>
    </Sheet>
  )
}
