import { useEffect } from 'react'
import { paiseForGrams } from './format.js'
import { createStore, useStore } from './state.js'

// SELL-10: up to 8 open bills on the counter. Memory only, so a page reload drops them.
export const MAX_BILLS = 8

// n is the bill's number on the strip. A number freed by a save or discard goes to the next new bill.
// sold_at is null for "now", or { date, time } in IST for a late entry (SELL-6). discount is the typed whole-bill discount in rupees (SELL-11).
const blankBill = (id, n) => ({ id, n, label: '', lines: [], payment_mode: null, sold_at: null, discount: '' })

let nextId = 2
const billsStore = createStore({ bills: [blankBill(1, 1)], activeId: 1, saving: [] })

export const useBills = () => useStore(billsStore)

const freeNumber = (bills) => {
  let n = 1
  while (bills.some((b) => b.n === n)) n += 1
  return n
}

export const billName = (bill) => bill.label.trim() || `Bill ${bill.n}`

export const billTotal = (bill) => bill.lines.reduce((sum, line) => sum + lineTotal(line), 0)

/** Line total in paise. A loose line bought by amount charges that amount; a loose line by weight prices its grams at the line's price for priceGrams. Integer math only. */
export function lineTotal(line) {
  if (line.packSize !== 'loose') return line.quantity * line.charged
  return line.by === 'amount' ? line.amount : paiseForGrams(line.quantity, line.charged, line.priceGrams)
}

/** Packs held by the other open bills, keyed "itemId|packSize". Shown as "left" elsewhere; the server does not reserve them. */
export function packsHeldElsewhere(bills, activeId) {
  const held = new Map()
  for (const bill of bills) {
    if (bill.id === activeId) continue
    for (const line of bill.lines) {
      const key = `${line.itemId}|${line.packSize}`
      held.set(key, (held.get(key) ?? 0) + line.quantity)
    }
  }
  return held
}

/** Does nothing at the limit. The caller disables the button. */
export function addBill() {
  billsStore.set((s) => {
    if (s.bills.length >= MAX_BILLS) return s
    const bill = blankBill(nextId++, freeNumber(s.bills))
    return { ...s, bills: [...s.bills, bill].sort((a, b) => a.n - b.n), activeId: bill.id }
  })
}

export function selectBill(id) {
  billsStore.set((s) => ({ ...s, activeId: id }))
}

/** change(bill) returns the fields to merge into that bill. */
export function updateBill(id, change) {
  billsStore.set((s) => ({ ...s, bills: s.bills.map((b) => (b.id === id ? { ...b, ...change(b) } : b)) }))
}

/** Removes a bill. If it was active, the bill that took its place (or the one before it) opens. Closing the last bill opens a fresh one. */
export function closeBill(id) {
  billsStore.set((s) => {
    const index = s.bills.findIndex((b) => b.id === id)
    if (index === -1) return s
    const rest = s.bills.filter((b) => b.id !== id)
    if (rest.length === 0) {
      const fresh = blankBill(nextId++, 1)
      return { ...s, bills: [fresh], activeId: fresh.id }
    }
    const next = rest[Math.min(index, rest.length - 1)]
    return { ...s, bills: rest, activeId: s.activeId === id ? next.id : s.activeId }
  })
}

/** Marks a bill whose sale is being posted, so its Save button stays disabled even after a switch. */
export function setSaving(id, on) {
  billsStore.set((s) => ({ ...s, saving: [...s.saving.filter((x) => x !== id), ...(on ? [id] : [])] }))
}

/** Sign-out: every bill is dropped and one empty bill is left. */
export function clearBills() {
  const fresh = blankBill(nextId++, 1)
  billsStore.set({ bills: [fresh], activeId: fresh.id, saving: [] })
}

/** Warns before a reload or tab close while any bill has lines. Browsers show their own wording. */
export function useLeaveWarning() {
  useEffect(() => {
    const warn = (event) => {
      if (!billsStore.get().bills.some((b) => b.lines.length > 0)) return
      event.preventDefault()
      event.returnValue = ''
    }
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [])
}
