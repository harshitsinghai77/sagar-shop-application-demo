import { useState } from 'react'
import { api, ApiError } from '../api.js'
import { billName, billTotal, closeBill, lineTotal, setSaving, updateBill, useBills } from '../lib/bills.js'
import { formatQty, formatRupees, gramsForPaise, istToUtcIso, kgText, loosePrice, loosePriceText, packLabel, paiseForGrams, parseKg, PAYMENT_MODE_LABELS, perWeightText, todayIST, toPaise, toRupeesText, utcIsoToIst } from '../lib/format.js'
import Combobox, { normalize } from './Combobox.jsx'
import { XIcon } from './icons.jsx'
import { Badge, Button, Field, Input, Notice } from './ui.jsx'

const MAX_LINES = 30 // server limit: 30 lines per sale
const MAX_QTY = 1000 // server limit: quantity per line
const MAX_LOOSE_GRAMS = 50_000 // server limit: grams per loose line (50 kg)
const MAX_PAISE = 10000000 // server limit: Rs 1,00,000 per pack
const MODES = Object.keys(PAYMENT_MODE_LABELS)
const DAY_MS = 24 * 60 * 60 * 1000
const KG_CHIPS = [100, 250, 500, 1000] // grams
const AMOUNT_CHIPS = [50, 100, 200, 500] // rupees
/** The item's reference weight leads the chips when it is not a standard one (e.g. 750 g). */
const weightChips = (reference) => (KG_CHIPS.includes(reference) ? KG_CHIPS : [reference, ...KG_CHIPS])
const packWord = (n) => (n === 1 ? 'pack' : 'packs')

let lineCounter = 0

/** Server rules for a late entry: at most 10 minutes ahead, at most 7 days back. */
function soldAtError(iso) {
  const ms = Date.parse(iso)
  if (ms > Date.now() + 10 * 60 * 1000) return 'The sale time cannot be in the future'
  if (ms < Date.now() - 7 * DAY_MS) return 'A sale can be entered up to 7 days late'
  return ''
}

/** A loose line needs a weight or amount that the server will accept. */
const looseLineOk = (line) => line.quantity >= 1 && line.quantity <= MAX_LOOSE_GRAMS

/** What the line would sell at standard price, in paise. */
const standardTotal = (line) => (line.packSize === 'loose' ? paiseForGrams(line.quantity, line.standard, line.priceGrams) : line.quantity * line.standard)

/** Discount on one line in paise. Only a charged price below standard counts. Integer math only. */
const discountOf = (line) => (line.charged < line.standard ? Math.max(0, standardTotal(line) - lineTotal(line)) : 0)

/** Whole-bill discount typed in rupees, in paise. Blank is 0. Null when the text is not an amount. */
const billDiscountOf = (text) => (text.trim() === '' ? 0 : toPaise(text))

export function Stepper({ label, value, max, onChange }) {
  const button = 'flex size-11 items-center justify-center rounded-lg bg-zinc-100 text-xl font-medium text-zinc-800 hover:bg-zinc-200 disabled:opacity-40'
  return (
    <div className="flex items-center gap-1">
      <button type="button" aria-label={`Fewer ${label}`} className={button} disabled={value <= 1} onClick={() => onChange(value - 1)}>
        −
      </button>
      <span className="w-10 text-center text-base font-semibold tabular-nums" aria-live="polite">
        {value}
      </span>
      <button type="button" aria-label={`More ${label}`} className={button} disabled={value >= max} onClick={() => onChange(value + 1)}>
        +
      </button>
    </div>
  )
}

/** Tap the price to change it. Blur or Enter keeps the new price; an invalid amount is dropped. */
function PriceEdit({ value, standard, unit = 'per pack', onChange }) {
  const [draft, setDraft] = useState(null)
  if (draft !== null) {
    return (
      <div className="flex items-center gap-2 text-sm text-zinc-600">
        <span>₹ {unit}</span>
        <Input
          name="price"
          inputMode="decimal"
          aria-label={`Price ${unit}`}
          autoFocus
          value={draft}
          className="w-28"
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={(e) => e.key === 'Enter' && e.currentTarget.blur()}
          onBlur={() => {
            const paise = toPaise(draft)
            if (paise !== null && paise <= MAX_PAISE && paise !== value) onChange(paise)
            setDraft(null)
          }}
        />
      </div>
    )
  }
  const discounted = value < standard
  return (
    <button type="button" onClick={() => setDraft(toRupeesText(value))} className="flex flex-wrap items-center gap-2 rounded-lg px-2 py-1.5 text-sm hover:bg-zinc-100">
      {discounted && <s className="text-zinc-400">{formatRupees(standard)}</s>}
      <span className="font-medium text-zinc-800">{formatRupees(value)}</span>
      <span className="text-zinc-500">{unit}</span>
      {discounted && <Badge tone="amber">Discount</Badge>}
    </button>
  )
}

function CartLine({ line, left, onChange, onRemove }) {
  const pack = packLabel(line.packSize)
  const short = line.quantity > left
  return (
    <li className="py-4">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="font-medium">{line.itemName}</p>
          <p className="text-sm text-zinc-500">{pack}</p>
        </div>
        <button type="button" onClick={onRemove} aria-label={`Remove ${line.itemName} ${pack}`} className="-mt-1 -mr-2 rounded-lg p-2 text-zinc-500 hover:bg-zinc-100">
          <XIcon className="size-4" />
        </button>
      </div>
      <div className="mt-3 flex items-center justify-between gap-3">
        <Stepper label={`packs of ${line.itemName} ${pack}`} value={line.quantity} max={Math.min(MAX_QTY, left)} onChange={(quantity) => onChange({ quantity })} />
        <p className="text-base font-semibold tabular-nums">{formatRupees(line.quantity * line.charged)}</p>
      </div>
      <div className="mt-1">
        <PriceEdit value={line.charged} standard={line.standard} onChange={(charged) => onChange({ charged })} />
      </div>
      {line.error && (
        <p role="alert" className="mt-2 text-sm text-red-600">
          {line.error}
        </p>
      )}
      {!line.error && short && <p className="mt-2 text-sm text-amber-700">Only {left} {packWord(left)} left. Lower the quantity before saving.</p>}
    </li>
  )
}

function Chip({ label, onClick }) {
  return (
    <button type="button" onClick={onClick} className="h-11 rounded-lg bg-white px-3 text-sm font-medium text-zinc-800 ring-1 ring-inset ring-zinc-200 hover:bg-zinc-50">
      {label}
    </button>
  )
}

/** SELL-8, SELL-9: a loose line. Weight and amount are linked, and the field typed last decides the sale (grams or amount_paise). */
function LooseLine({ line, left, onChange, onRemove }) {
  const weightText = line.by === 'weight' ? line.text : line.quantity ? kgText(line.quantity) : ''
  const amountText = line.by === 'amount' ? line.text : line.quantity ? toRupeesText(lineTotal(line)) : ''
  const short = line.quantity > left
  return (
    <li className="py-4">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="font-medium">{line.itemName}</p>
          <p className="text-sm text-zinc-500">By weight · {formatRupees(line.charged)} per {perWeightText(line.priceGrams)}</p>
        </div>
        <button type="button" onClick={onRemove} aria-label={`Remove ${line.itemName}`} className="-mt-1 -mr-2 rounded-lg p-2 text-zinc-500 hover:bg-zinc-100">
          <XIcon className="size-4" />
        </button>
      </div>
      <div className="mt-3 grid grid-cols-2 gap-3">
        <Field label="Weight (kg)">
          <Input
            name="weight"
            inputMode="decimal"
            placeholder="e.g. 0.25"
            value={weightText}
            onChange={(e) => onChange({ by: 'weight', text: e.target.value, quantity: parseKg(e.target.value) ?? 0 })}
          />
        </Field>
        <Field label="Amount (₹)">
          <Input
            name="amount"
            inputMode="decimal"
            placeholder="e.g. 100"
            value={amountText}
            onChange={(e) => {
              const paise = toPaise(e.target.value) ?? 0
              onChange({ by: 'amount', text: e.target.value, amount: paise, quantity: gramsForPaise(paise, line.charged, line.priceGrams) })
            }}
          />
        </Field>
      </div>
      <div className="mt-2 flex flex-wrap gap-2" aria-label="Quick weights and amounts">
        {weightChips(line.priceGrams).map((g) => (
          <Chip key={g} label={formatQty(g, 'loose')} onClick={() => onChange({ by: 'weight', text: kgText(g), quantity: g })} />
        ))}
        {AMOUNT_CHIPS.map((rupees) => (
          <Chip key={rupees} label={`₹${rupees}`} onClick={() => onChange({ by: 'amount', text: String(rupees), amount: rupees * 100, quantity: gramsForPaise(rupees * 100, line.charged, line.priceGrams) })} />
        ))}
      </div>
      <div className="mt-3 flex items-center justify-between gap-3">
        <p className="text-base font-semibold tabular-nums">{line.quantity ? `${formatQty(line.quantity, 'loose')} · ${formatRupees(lineTotal(line))}` : 'No weight yet'}</p>
        <PriceEdit value={line.charged} standard={line.standard} unit={`per ${perWeightText(line.priceGrams)}`} onChange={(charged) => onChange({ charged })} />
      </div>
      {line.error && (
        <p role="alert" className="mt-2 text-sm text-red-600">
          {line.error}
        </p>
      )}
      {!line.error && !looseLineOk(line) && line.quantity === 0 && <p className="mt-2 text-sm text-amber-700">Enter a weight like 0.25, or an amount like 100. Up to 50 kg.</p>}
      {!line.error && short && <p className="mt-2 text-sm text-amber-700">Only {formatQty(left, 'loose')} left. Lower the weight before saving.</p>}
    </li>
  )
}

/** Pack chips for the picked item, each with its standard price, packs left and a Discount tag when marked (EXP-4). A loose item gets one by-weight choice. */
/** Pack chips for the picked item, each with its standard price, packs left and a Discount tag when marked (EXP-4). A weight price adds a By weight chip (SELL-8). */
function PackChoices({ item, packsLeft, isMarked, onPick, onAddLoose }) {
  const weight = loosePrice(item)
  const weightLeft = weight ? packsLeft(item.id, 'loose') : 0
  const allOut = weightLeft === 0 && item.pack_sizes.every((p) => packsLeft(item.id, p.size) === 0)
  const chip = 'flex min-w-28 flex-col items-start rounded-lg bg-white px-3 py-2 text-left ring-1 ring-inset ring-zinc-200 transition hover:ring-zinc-400 disabled:opacity-50'
  return (
    <div className="rounded-xl bg-zinc-50 p-3">
      <div className="flex items-center justify-between gap-2">
        <p className="font-medium">{item.name}</p>
        {allOut && <Badge tone="red">Out of stock</Badge>}
      </div>
      <div className="mt-3 flex flex-wrap gap-2">
        {item.pack_sizes.map((pack) => {
          const left = packsLeft(item.id, pack.size)
          return (
            <button key={pack.size} type="button" disabled={left === 0} onClick={() => onPick(pack)} className={chip}>
              <span className="text-sm font-semibold">
                {packLabel(pack.size)} · {formatRupees(pack.price_paise)}
              </span>
              <span className="flex flex-wrap items-center gap-1.5 text-xs text-zinc-500">
                {left === 0 ? 'Out of stock' : `${left} left`}
                {left > 0 && isMarked(item.id, pack.size) && <Badge tone="amber">Discount</Badge>}
              </span>
            </button>
          )
        })}
        {weight && (
          <button type="button" disabled={weightLeft === 0} onClick={onAddLoose} className={chip}>
            <span className="text-sm font-semibold">By weight · {loosePriceText(item)}</span>
            <span className="text-xs text-zinc-500">{weightLeft === 0 ? 'Out of stock' : `${formatQty(weightLeft, 'loose')} left`}</span>
          </button>
        )}
      </div>
    </div>
  )
}

/** SELL-6: the sale is recorded as now, unless the counter enters one that happened earlier. */
function SaleTime({ lateAt, onChange }) {
  if (!lateAt) {
    return (
      <div className="flex items-center justify-between text-sm">
        <span className="text-zinc-600">
          Sold at <span className="font-medium text-zinc-900">Now</span>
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
        <p className="text-sm font-medium text-zinc-800">Sale time</p>
        <button type="button" onClick={() => onChange(null)} className="inline-flex min-h-11 items-center rounded-md px-3 text-sm font-medium text-zinc-900 underline underline-offset-4 hover:bg-zinc-100">
          Use now
        </button>
      </div>
      <div className="grid grid-cols-2 gap-3">
        <Field label="Date">
          <Input type="date" name="sold_date" max={todayIST()} value={lateAt.date} onChange={(e) => onChange({ ...lateAt, date: e.target.value })} />
        </Field>
        <Field label="Time">
          <Input type="time" name="sold_time" value={lateAt.time} onChange={(e) => onChange({ ...lateAt, time: e.target.value })} />
        </Field>
      </div>
    </div>
  )
}

/**
 * The counter cart for one open bill (SELL-1 to SELL-10). The bill's lines, payment mode and sale time live in the store.
 * packsLeft(itemId, packSize) comes from the stock list (packs, or grams for 'loose'), minus what other open bills hold.
 * onSaved(sale, billId) runs after a save. refresh() runs after a stock conflict.
 */
export default function SaleCart({ bill, items, packsLeft, isMarked, onSaved, refresh }) {
  const { bills, saving: savingIds } = useBills()
  const saving = savingIds.includes(bill.id)
  const [text, setText] = useState('')
  const [modeMissing, setModeMissing] = useState(false)
  const [notice, setNotice] = useState('')
  const [confirmDiscard, setConfirmDiscard] = useState(false)

  const { lines, payment_mode: mode, sold_at: lateAt } = bill
  const setLines = (change) => updateBill(bill.id, (b) => ({ lines: change(b.lines) }))
  const setMode = (value) => updateBill(bill.id, () => ({ payment_mode: value }))
  const setLateAt = (value) => updateBill(bill.id, () => ({ sold_at: value }))

  const options = items.filter((i) => i.active && !i.merged_into).map((i) => ({ value: i.id, label: i.name, hint: i.category, item: i }))
  const picked = options.find((o) => normalize(o.label) === normalize(text))?.item
  const total = billTotal(bill)
  const lineDiscount = lines.reduce((sum, line) => sum + discountOf(line), 0)
  // SELL-11: the whole-bill discount is taken off the subtotal of line totals.
  const billDiscount = billDiscountOf(bill.discount)
  const discountError = billDiscount === null ? 'Enter an amount like 20' : billDiscount > total ? `More than the bill subtotal of ${formatRupees(total)}` : ''
  const discount = lineDiscount + (billDiscount ?? 0)

  function discard() {
    if (lines.length === 0) return closeBill(bill.id)
    setConfirmDiscard(true)
  }

  // A loose line bought by amount keeps its grams in step with the amount and the price for its weight.
  function changeLine(key, patch) {
    setLines((ls) =>
      ls.map((l) => {
        if (l.key !== key) return l
        const next = { ...l, ...patch, error: '' }
        if (next.packSize === 'loose' && next.by === 'amount') next.quantity = gramsForPaise(next.amount, next.charged, next.priceGrams)
        return next
      }),
    )
  }

  function addPack(item, pack) {
    const left = packsLeft(item.id, pack.size)
    const existing = lines.find((l) => l.itemId === item.id && l.packSize === pack.size)
    if (existing) {
      if (existing.quantity >= left) return setNotice(`Only ${left} ${packWord(left)} of ${item.name} ${packLabel(pack.size)} left.`)
      changeLine(existing.key, { quantity: existing.quantity + 1 })
    } else {
      if (lines.length >= MAX_LINES) return setNotice(`A sale can have up to ${MAX_LINES} items.`)
      const line = { key: ++lineCounter, itemId: item.id, itemName: item.name, packSize: pack.size, quantity: 1, standard: pack.price_paise, charged: pack.price_paise, error: '' }
      setLines((ls) => [...ls, line])
    }
    setNotice('')
    setText('')
  }

  function addLoose(item) {
    if (lines.some((l) => l.itemId === item.id && l.packSize === 'loose')) return setNotice(`${item.name} is already in this bill. Change its weight below.`)
    if (lines.length >= MAX_LINES) return setNotice(`A sale can have up to ${MAX_LINES} items.`)
    const { paise, grams } = loosePrice(item)
    const line = { key: ++lineCounter, itemId: item.id, itemName: item.name, packSize: 'loose', by: 'weight', text: '', quantity: 0, amount: 0, standard: paise, charged: paise, priceGrams: grams, error: '' }
    setLines((ls) => [...ls, line])
    setNotice('')
    setText('')
  }

  async function save() {
    setNotice('')
    const bad = lines.find((l) => l.packSize === 'loose' && !looseLineOk(l))
    if (bad) return setNotice(`Enter a weight or amount for ${bad.itemName}.`)
    if (!mode) return setModeMissing(true)
    if (discountError) return
    let soldAt
    if (lateAt) {
      soldAt = istToUtcIso(lateAt.date, lateAt.time)
      const problem = soldAt ? soldAtError(soldAt) : 'Pick a valid date and time'
      if (problem) return setNotice(problem)
    }
    setSaving(bill.id, true)
    try {
      const sale = await api('/sales', {
        method: 'POST',
        body: {
          ...(soldAt && { sold_at: soldAt }),
          ...(billDiscount > 0 && { bill_discount_paise: billDiscount }),
          payment_mode: mode,
          lines: lines.map((l) => ({
            item_id: l.itemId,
            pack_size: l.packSize,
            // A loose line sends either grams or the amount the customer pays. The server rejects both at once.
            ...(l.packSize === 'loose' && l.by === 'amount' ? { amount_paise: l.amount } : { quantity: l.quantity }),
            charged_price_paise: l.charged,
          })),
        },
      })
      onSaved(sale, bill.id)
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        refresh()
        const stock = err.body?.stock
        const hit = lines.find((l) => stock && l.itemId === stock.item_id && l.packSize === stock.pack_size)
        if (hit) setLines((ls) => ls.map((l) => (l.key === hit.key ? { ...l, error: err.message } : l)))
        else setNotice(err.message)
      } else {
        setNotice(err instanceof ApiError ? err.message : 'Could not save the sale. Try again.')
      }
    } finally {
      setSaving(bill.id, false)
    }
  }

  return (
    <section aria-label="New sale" className="rounded-2xl bg-white ring-1 ring-zinc-200">
      <div className="space-y-4 p-4 md:p-5">
        <div className="flex items-end gap-3">
          <Field label="Name or note (optional)" className="min-w-0 flex-1">
            <Input name="bill_label" maxLength={30} placeholder="e.g. Name or red bag" value={bill.label} onChange={(e) => updateBill(bill.id, () => ({ label: e.target.value }))} />
          </Field>
          {(lines.length > 0 || bills.length > 1) && (
            <Button variant="ghost" className="shrink-0" onClick={discard}>
              Discard bill
            </Button>
          )}
        </div>
        {confirmDiscard && (
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg bg-amber-50 p-3 ring-1 ring-inset ring-amber-200">
            <p className="text-sm font-medium text-amber-900">
              Discard {billName(bill)} ({formatRupees(total)})?
            </p>
            <div className="flex gap-2">
              <Button variant="secondary" size="sm" onClick={() => setConfirmDiscard(false)}>
                Keep bill
              </Button>
              <Button variant="danger" size="sm" onClick={() => closeBill(bill.id)}>
                Discard
              </Button>
            </div>
          </div>
        )}

        <Field label="Add item">
          <Combobox name="item" value={text} onChange={setText} options={options} onSelect={(o) => setText(o.label)} placeholder="Type an item name" />
        </Field>
        {picked && <PackChoices item={picked} packsLeft={packsLeft} isMarked={isMarked} onPick={(pack) => addPack(picked, pack)} onAddLoose={() => addLoose(picked)} />}
        {notice && <Notice>{notice}</Notice>}

        {lines.length === 0 ? (
          <p className="py-6 text-center text-sm text-zinc-500">No items yet. Pick an item, then a pack size or weight.</p>
        ) : (
          <ul className="divide-y divide-zinc-100">
            {lines.map((line) =>
              line.packSize === 'loose' ? (
                <LooseLine key={line.key} line={line} left={packsLeft(line.itemId, 'loose')} onChange={(patch) => changeLine(line.key, patch)} onRemove={() => setLines((ls) => ls.filter((l) => l.key !== line.key))} />
              ) : (
                <CartLine key={line.key} line={line} left={packsLeft(line.itemId, line.packSize)} onChange={(patch) => changeLine(line.key, patch)} onRemove={() => setLines((ls) => ls.filter((l) => l.key !== line.key))} />
              ),
            )}
          </ul>
        )}

        <SaleTime lateAt={lateAt} onChange={setLateAt} />
      </div>

      <div className="sticky bottom-16 space-y-3 rounded-b-2xl border-t border-zinc-200 bg-white p-4 md:bottom-0 md:p-5">
        {billDiscount > 0 && (
          <dl className="space-y-1 text-sm text-zinc-600">
            <div className="flex justify-between">
              <dt>Subtotal</dt>
              <dd className="tabular-nums">{formatRupees(total)}</dd>
            </div>
            <div className="flex justify-between">
              <dt>Bill discount</dt>
              <dd className="tabular-nums">-{formatRupees(billDiscount)}</dd>
            </div>
          </dl>
        )}
        <div className="flex items-end justify-between gap-3">
          <div className="min-w-0">
            <p className="flex items-center gap-2 text-sm text-zinc-500">
              {billDiscount > 0 ? 'Total to pay' : 'Bill total'}
              {discount > 0 && <Badge tone="amber">Discount {formatRupees(discount)}</Badge>}
            </p>
            <p className="text-2xl font-semibold tabular-nums">{formatRupees(total - (billDiscount ?? 0))}</p>
          </div>
          <Field label="Bill discount (₹)" className="w-36 shrink-0">
            <Input name="bill_discount" inputMode="decimal" placeholder="0" aria-invalid={discountError ? true : undefined} value={bill.discount} onChange={(e) => updateBill(bill.id, () => ({ discount: e.target.value }))} />
          </Field>
        </div>
        {discountError && (
          <p role="alert" className="-mt-2 text-sm text-red-600">
            {discountError}
          </p>
        )}
        <div role="group" aria-label="Payment mode" className="grid grid-cols-3 gap-2">
          {MODES.map((m) => (
            <button
              key={m}
              type="button"
              aria-pressed={mode === m}
              onClick={() => {
                setMode(m)
                setModeMissing(false)
              }}
              className={`h-12 rounded-lg text-sm font-semibold ring-1 ring-inset transition ${mode === m ? 'bg-zinc-900 text-white ring-zinc-900' : 'bg-white text-zinc-800 ring-zinc-200 hover:bg-zinc-50'}`}
            >
              {PAYMENT_MODE_LABELS[m]}
            </button>
          ))}
        </div>
        {modeMissing && (
          <p role="alert" className="text-sm text-red-600">
            Pick Cash, UPI or Card before saving.
          </p>
        )}
        <Button size="lg" className="w-full" disabled={lines.length === 0 || saving || Boolean(discountError)} onClick={save}>
          {saving ? 'Saving…' : 'Save sale'}
        </Button>
      </div>
    </section>
  )
}
