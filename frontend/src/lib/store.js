import { useEffect, useSyncExternalStore } from 'react'
import { api } from '../api.js'

/**
 * Session cache for a list endpoint. Loads once, shared by every page, survives navigation.
 * After a save, upsert(record) puts the server's response in the cache instead of refetching.
 */
function createCollection(path, key, sort) {
  let state = { data: null, error: '' }
  let inFlight = null
  const listeners = new Set()

  const emit = (next) => {
    state = { ...state, ...next }
    listeners.forEach((listener) => listener())
  }

  function load(force = false) {
    if (inFlight || (state.data && !force)) return inFlight
    inFlight = api(path)
      .then((body) => emit({ data: [...body[key]].sort(sort), error: '' }))
      .catch((err) => emit({ error: err.message }))
      .finally(() => (inFlight = null))
    return inFlight
  }

  function upsert(record) {
    if (!state.data) return
    emit({ data: [...state.data.filter((r) => r.id !== record.id), record].sort(sort) })
  }

  const subscribe = (listener) => {
    listeners.add(listener)
    return () => listeners.delete(listener)
  }

  function useCollection() {
    const snapshot = useSyncExternalStore(subscribe, () => state)
    useEffect(() => {
      load()
    }, [])
    return { ...snapshot, upsert, reload: () => load(true) }
  }

  return useCollection
}

const byName = (a, b) => a.name.localeCompare(b.name, 'en', { sensitivity: 'base' })

export const useItems = createCollection('/items', 'items', byName)
export const useVendors = createCollection('/vendors', 'vendors', (a, b) => Number(b.is_main) - Number(a.is_main) || byName(a, b))
