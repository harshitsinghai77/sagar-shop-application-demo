/** Column chart from plain divs. Bars scale to the largest value. `current` marks today in amber. */
export function BarChart({ bars, label }) {
  const max = Math.max(1, ...bars.map((bar) => bar.value))
  return (
    <div role="img" aria-label={label} className="flex h-44 items-stretch gap-1.5 sm:gap-2">
      {bars.map((bar) => (
        <div key={bar.key} title={bar.title} className="flex min-w-0 flex-1 flex-col">
          <div className="relative flex-1">
            <div
              className={`absolute inset-x-0 bottom-0 rounded-t-md ${bar.current ? 'bg-amber-500' : 'bg-zinc-900'}`}
              style={{ height: `${(bar.value / max) * 100}%`, minHeight: bar.value > 0 ? 2 : 0 }}
            />
          </div>
          <span className="h-6 pt-1.5 text-center text-[11px] leading-none text-zinc-500">{bar.label}</span>
        </div>
      ))}
    </div>
  )
}

export function StatCard({ label, value, hint, tone = 'text-zinc-900', href }) {
  const Tag = href ? 'a' : 'div'
  return (
    <Tag href={href} className={`block rounded-xl bg-white p-4 ring-1 ring-zinc-200 ${href ? 'hover:bg-zinc-50' : ''}`}>
      <p className="text-xs font-medium text-zinc-500">{label}</p>
      <p className={`mt-1 text-xl font-semibold tabular-nums sm:text-2xl ${tone}`}>{value}</p>
      {hint && <p className="mt-0.5 text-xs text-zinc-500">{hint}</p>}
    </Tag>
  )
}

export function Panel({ title, subtitle, children }) {
  return (
    <section className="rounded-2xl bg-white p-5 ring-1 ring-zinc-200">
      <h2 className="text-base font-semibold">{title}</h2>
      {subtitle && <p className="mt-0.5 text-sm text-zinc-500">{subtitle}</p>}
      <div className="mt-4">{children}</div>
    </section>
  )
}

/** One row of a ranked list: name and detail on the left, amount on the right. */
export function Line({ label, sub, value, tone = 'text-zinc-900' }) {
  return (
    <li className="flex items-center justify-between gap-3 py-2.5">
      <div className="min-w-0">
        <p className="truncate text-sm font-medium">{label}</p>
        {sub && <p className="text-xs text-zinc-500">{sub}</p>}
      </div>
      <p className={`shrink-0 text-sm font-semibold tabular-nums ${tone}`}>{value}</p>
    </li>
  )
}