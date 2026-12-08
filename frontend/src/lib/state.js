import { useSyncExternalStore } from 'react'

/** Minimal in-memory store: plain value + subscribers, read in components with useStore. No persistence. */
export function createStore(initial) {
  let state = initial
  const listeners = new Set()
  return {
    get: () => state,
    set(next) {
      state = typeof next === 'function' ? next(state) : next
      listeners.forEach((listener) => listener())
    },
    subscribe(listener) {
      listeners.add(listener)
      return () => listeners.delete(listener)
    },
  }
}

export const useStore = (store) => useSyncExternalStore(store.subscribe, store.get)
