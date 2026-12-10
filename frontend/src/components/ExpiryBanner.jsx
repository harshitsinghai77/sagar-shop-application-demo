import { useExpiry } from '../lib/store.js'

/** EXP-1: slim bar on every page when batches are expired or near expiry. Red when something has expired. */
export default function ExpiryBanner() {
  const { data, totals } = useExpiry()
  const expired = totals.counts?.expired ?? 0
  const final = totals.counts?.final ?? 0
  if (!data || expired + final === 0) return null

  const parts = []
  if (expired) parts.push(`${expired} ${expired === 1 ? 'batch' : 'batches'} expired`)
  if (final) parts.push(`${final} expiring soon`)
  const tone = expired ? 'bg-red-50 text-red-800 ring-red-200' : 'bg-amber-50 text-amber-900 ring-amber-200'

  return (
    <a href="#/alerts" role="status" className={`mb-4 flex items-center justify-between gap-3 rounded-lg px-4 py-2.5 text-sm font-medium ring-1 ring-inset ${tone}`}>
      <span>{parts.join(', ')}.</span>
      <span className="shrink-0 underline underline-offset-4">Review</span>
    </a>
  )
}
