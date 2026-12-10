import { useEffect, useState } from 'react'
import { api } from '../api.js'
import { addDays } from './format.js'

const DAY_MS = 24 * 60 * 60 * 1000
export const MAX_RANGE_DAYS = 366 // same limit the API enforces

export const PRESETS = [
  { value: 'today', label: 'Today' },
  { value: 'week', label: 'This week' },
  { value: 'month', label: 'This month' },
  { value: 'custom', label: 'Custom' },
]

/** Preset to an inclusive IST date range. The week starts on Monday. */
export function presetRange(preset, today) {
  if (preset === 'week') {
    const dayOfWeek = new Date(`${today}T00:00:00Z`).getUTCDay()
    return { from: addDays(today, -((dayOfWeek + 6) % 7)), to: today }
  }
  if (preset === 'month') return { from: `${today.slice(0, 8)}01`, to: today }
  return { from: today, to: today }
}

/** Text to show when a custom range cannot be sent to the API. Empty when the range is fine. */
export function rangeProblem(from, to) {
  if (!from || !to) return 'Pick both dates.'
  if (from > to) return 'The start date is after the end date.'
  if (Math.round((Date.parse(to) - Date.parse(from)) / DAY_MS) + 1 > MAX_RANGE_DAYS) return `Pick a range of ${MAX_RANGE_DAYS} days or less.`
  return ''
}

/** Loads GET /api/reports for one range. Empty from or to means no request. Stale responses are dropped. */
export function useReport(from, to) {
  const key = `${from}|${to}`
  const [state, setState] = useState({ key: '', data: null, error: '' })
  useEffect(() => {
    if (!from || !to) return undefined
    let current = true
    api(`/reports?from=${from}&to=${to}`)
      .then((data) => current && setState({ key, data, error: '' }))
      .catch((err) => current && setState({ key, data: null, error: err.message }))
    return () => {
      current = false
    }
  }, [key, from, to])
  const shown = state.key === key ? state : { data: null, error: '' }
  return { data: shown.data, error: shown.error }
}
