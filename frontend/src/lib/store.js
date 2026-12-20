import { useEffect } from 'react'
import { api } from '../api.js'
import { createStore, useStore } from './state.js'

const collections = []
// Bumped on every clear. A response that arrives after a clear belongs to the signed-out session and is dropped.
let epoch = 0

/**
 * Session cache for a list endpoint. Loads once, shared by every page, survives navigation.
 * After a save, upsert(record) puts the server's response in the cache instead of refetching.
 * totals holds the other top-level fields of the list response (e.g. unpaid_total_paise).
 * adjustTotals(totals, before, after) keeps them right after an upsert.
 */
function createCollection(path, key, sort, adjustTotals = (totals) => totals) {
  const store = createStore({ data: null, error: '', totals: {} })
  let inFlight = null

  function load(force = false) {
    if (inFlight || (store.get().data && !force)) return inFlight
    const started = epoch
    inFlight = api(path)
      .then(({ [key]: rows, ...totals }) => started === epoch && store.set({ data: [...rows].sort(sort), totals, error: '' }))
      .catch((err) => started === epoch && store.set({ data: null, totals: {}, error: err.message }))
      .finally(() => {
        if (started === epoch) inFlight = null
      })
    return inFlight
  }

  function upsert(record) {
    store.set((s) => {
      if (!s.data) return s
      const before = s.data.find((r) => r.id === record.id)
      const rest = s.data.filter((r) => r.id !== record.id)
      // A deleted record leaves the default list.
      const data = record.deleted ? rest : [...rest, record].sort(sort)
      return { ...s, data, totals: adjustTotals(s.totals, before, record.deleted ? undefined : record) }
    })
  }

  collections.push(() => {
    inFlight = null
    store.set({ data: null, error: '', totals: {} })
  })

  return function useCollection() {
    const snapshot = useStore(store)
    useEffect(() => {
      load()
    }, [snapshot.data])
    return { ...snapshot, upsert, reload: () => load(true) }
  }
}

/** Drop every cached list, e.g. on sign-out or when the signed-in role changes. Mounted pages reload on their own. */
export const clearCollections = () => {
  epoch += 1
  collections.forEach((clear) => clear())
}

const byName = (a, b) => a.name.localeCompare(b.name, 'en', { sensitivity: 'base' })

export const useItems = createCollection('/items', 'items', byName)
export const useVendors = createCollection('/vendors', 'vendors', (a, b) => Number(b.is_main) - Number(a.is_main) || byName(a, b))

// Owner-only total. Staff responses have no totals, so nothing is adjusted for them.
const unpaidOf = (p) => (p && !p.deleted && p.payment_status === 'unpaid' ? p.total_paise ?? 0 : 0)
const adjustUnpaid = (totals, before, after) =>
  totals.unpaid_total_paise === undefined ? totals : { ...totals, unpaid_total_paise: totals.unpaid_total_paise - unpaidOf(before) + unpaidOf(after) }

export const usePurchases = createCollection('/purchases', 'purchases', (a, b) => b.arrived_at.localeCompare(a.arrived_at), adjustUnpaid)

export const useStock = createCollection('/stock', 'stock', (a, b) => a.item_id.localeCompare(b.item_id) || a.pack_size.localeCompare(b.pack_size))

/** Units left on a stock row: grams for a loose row (unit 'g'), packs for a packed row. */
export const stockLeft = (row) => (row.unit === 'g' ? row.grams_left : row.packs_left)

// Wastage changes stock, so callers reload useStock too. No upsert: the totals would need recounting.
export const useWastage = createCollection('/wastage', 'wastage', (a, b) => b.wasted_at.localeCompare(a.wasted_at))

// Expiry alerts (EXP-1 to EXP-3). The API sorts them by urgency, so the comparator keeps that order.
export const useExpiry = createCollection('/expiry', 'alerts', () => 0)

// Open batches with stock left. Sell reads discount_marked from here; Alerts reads the batch cost for wastage.
export const useBatches = createCollection('/batches', 'batches', (a, b) => a.arrived_at.localeCompare(b.arrived_at))

// Sales depend on the day and the owner's filter, so they cannot use createCollection. One cached list is kept.
// After a save or void, reload() refetches the list; totals change with the filter, so no upsert.
const salesStore = createStore({ key: '', data: null, totals: null, error: '' })
collections.push(() => salesStore.set({ key: '', data: null, totals: null, error: '' }))

function fetchSales(day, discounted) {
  const key = `${day}|${discounted}`
  const started = epoch
  const isCurrent = () => started === epoch && salesStore.get().key === key
  salesStore.set((s) => (s.key === key ? s : { key, data: null, totals: null, error: '' }))
  api(`/sales?from=${day}&to=${day}&discounted=${discounted}`)
    .then(({ sales, totals }) => isCurrent() && salesStore.set({ key, data: sales, totals, error: '' }))
    .catch((err) => isCurrent() && salesStore.set({ key, data: null, totals: null, error: err.message }))
}

export function useSales(day, discounted) {
  const key = `${day}|${discounted}`
  const snapshot = useStore(salesStore)
  useEffect(() => {
    if (snapshot.key !== key) fetchSales(day, discounted)
  }, [key, snapshot.key, day, discounted])
  const current = snapshot.key === key ? snapshot : { data: null, totals: null, error: '' }
  return { ...current, reload: () => fetchSales(day, discounted) }
}
