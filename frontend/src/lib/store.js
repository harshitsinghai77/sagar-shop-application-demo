import { useEffect } from 'react'
import { api } from '../api.js'
import { createStore, useStore } from './state.js'

const collections = []

/**
 * Session cache for a list endpoint. Loads once, shared by every page, survives navigation.
 * After a save, upsert(record) puts the server's response in the cache instead of refetching.
 */
function createCollection(path, key, sort) {
  const store = createStore({ data: null, error: '' })
  let inFlight = null

  function load(force = false) {
    if (inFlight || (store.get().data && !force)) return inFlight
    inFlight = api(path)
      .then((body) => store.set({ data: [...body[key]].sort(sort), error: '' }))
      .catch((err) => store.set({ data: null, error: err.message }))
      .finally(() => (inFlight = null))
    return inFlight
  }

  function upsert(record) {
    store.set((s) => (s.data ? { ...s, data: [...s.data.filter((r) => r.id !== record.id), record].sort(sort) } : s))
  }

  collections.push(() => store.set({ data: null, error: '' }))

  return function useCollection() {
    const snapshot = useStore(store)
    useEffect(() => {
      load()
    }, [snapshot.data])
    return { ...snapshot, upsert, reload: () => load(true) }
  }
}

/** Drop every cached list, e.g. when the signed-in role changes. Mounted pages reload on their own. */
export const clearCollections = () => collections.forEach((clear) => clear())

const byName = (a, b) => a.name.localeCompare(b.name, 'en', { sensitivity: 'base' })

export const useItems = createCollection('/items', 'items', byName)
export const useVendors = createCollection('/vendors', 'vendors', (a, b) => Number(b.is_main) - Number(a.is_main) || byName(a, b))
