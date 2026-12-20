import { useEffect, useState } from 'react'
import { api } from '../api.js'
import { BarChart, Panel, StatCard } from '../components/ReportParts.jsx'
import { ChevronIcon } from '../components/icons.jsx'
import { Badge, ChartSkeleton, EmptyState, Notice, PageHeader, Spinner } from '../components/ui.jsx'
import { addDays, expiryText, formatDay, formatLongDay, formatQty, formatRupees, formatWeekday, packLabel, profitTone, todayIST } from '../lib/format.js'
import { useReport } from '../lib/reports.js'
import { useExpiry, useItems, usePurchases, useStock, stockLeft } from '../lib/store.js'

const LEVELS = {
  expired: { label: 'Expired', tone: 'red' },
  final: { label: 'Final', tone: 'amber' },
  first: { label: 'Early', tone: 'neutral' },
}

/** A "Needs attention" card. Tapping it opens the page that fixes the problem. */
function AttentionCard({ href, label, value, hint, tone = 'text-zinc-900' }) {
  return (
    <a href={href} className="flex items-center gap-3 rounded-xl bg-white p-4 ring-1 ring-zinc-200 hover:bg-zinc-50">
      <div className="min-w-0 flex-1">
        <p className="text-xs font-medium text-zinc-500">{label}</p>
        <p className={`mt-1 text-xl font-semibold tabular-nums sm:text-2xl ${tone}`}>{value}</p>
        <p className="mt-0.5 truncate text-xs text-zinc-500">{hint}</p>
      </div>
      <ChevronIcon className="size-4 shrink-0 text-zinc-300" />
    </a>
  )
}

/** Owner landing page: today's numbers, what needs attention, expiring stock and the last 7 days of sales. */
export default function Home() {
  const [today] = useState(todayIST)
  const report = useReport(addDays(today, -6), today)
  const expiry = useExpiry()
  const stock = useStock()
  const items = useItems()
  const purchases = usePurchases()
  const [openComplaints, setOpenComplaints] = useState(null)

  useEffect(() => {
    expiry.reload()
    stock.reload()
    purchases.reload()
    api('/complaints?status=open')
      .then((data) => setOpenComplaints(data.counts.open))
      .catch(() => setOpenComplaints(null))
  }, [])

  const todayRow = report.data?.by_day.find((d) => d.date === today)
  // The API returns every day in the range, so a day with no sales has a row of zeros. Missing before the report loads.
  const todayValue = (key, format) => (report.data ? format(todayRow?.[key] ?? 0) : '-')
  const noSalesToday = Boolean(report.data) && !todayRow?.sale_count
  const counts = expiry.totals.counts ?? {}
  const expiringCount = (counts.expired ?? 0) + (counts.final ?? 0)

  const packs = new Map()
  for (const s of stock.data ?? []) packs.set(s.item_id, (packs.get(s.item_id) ?? 0) + stockLeft(s))
  const lowIds = new Set(stock.totals.low ?? [])
  const activeItems = (items.data ?? []).filter((i) => i.active && !i.merged_into)
  const stockReady = Boolean(items.data && stock.data)
  const outCount = activeItems.filter((i) => !packs.get(i.id)).length
  const lowCount = activeItems.filter((i) => packs.get(i.id) > 0 && lowIds.has(i.id)).length
  const unpaid = purchases.totals.unpaid_total_paise

  const weekBars = (report.data?.by_day ?? []).map((d) => ({
    key: d.date,
    label: formatWeekday(d.date),
    value: d.sales_paise,
    title: `${formatDay(d.date)}: ${formatRupees(d.sales_paise)}`,
    current: d.date === today,
  }))

  return (
    <>
      <PageHeader title="Home" subtitle={formatLongDay(today)} />

      <div className="space-y-6">
        <section aria-label="Today">
          <h2 className="mb-3 text-base font-semibold">Today</h2>
          {report.error ? (
            <Notice>{report.error}</Notice>
          ) : (
            <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
              <StatCard label="Sales" value={todayValue('sales_paise', formatRupees)} hint={noSalesToday ? 'No sales yet today' : undefined} />
              <StatCard label="Net profit" value={todayValue('net_profit_paise', formatRupees)} tone={todayRow ? profitTone(todayRow.net_profit_paise) : ''} />
              <StatCard label="Sales count" value={todayValue('sale_count', String)} />
              <StatCard label="Discounts given" value={todayValue('discount_paise', formatRupees)} />
            </div>
          )}
        </section>

        <section aria-label="Needs attention">
          <h2 className="mb-3 text-base font-semibold">Needs attention</h2>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <AttentionCard
              href="#/alerts"
              label="Expiring or expired"
              value={expiry.data ? expiringCount : '-'}
              hint={`${counts.expired ?? 0} expired, ${counts.final ?? 0} expiring soon`}
              tone={counts.expired ? 'text-red-600' : counts.final ? 'text-amber-700' : undefined}
            />
            <AttentionCard
              href="#/stock"
              label="Low or out of stock"
              value={stockReady ? lowCount + outCount : '-'}
              hint={`${lowCount} low, ${outCount} out of stock`}
              tone={outCount ? 'text-red-600' : lowCount ? 'text-amber-700' : undefined}
            />
            <AttentionCard href="#/buy" label="Unpaid to vendors" value={unpaid === undefined ? '-' : formatRupees(unpaid)} hint="Buys not yet paid" />
            <AttentionCard
              href="#/complaints"
              label="Open complaints"
              value={openComplaints ?? '-'}
              hint={openComplaints === null ? 'Could not load' : 'Waiting for a resolution'}
              tone={openComplaints ? 'text-amber-700' : undefined}
            />
          </div>
        </section>

        <div className="grid gap-6 md:grid-cols-2">
          <Panel title="Expiring soon" subtitle="Most urgent first">
            {expiry.error ? (
              <Notice>{expiry.error}</Notice>
            ) : !expiry.data ? (
              <Spinner />
            ) : expiry.data.length === 0 ? (
              <EmptyState title="Nothing expiring soon" />
            ) : (
              <>
                <ul className="divide-y divide-zinc-100">
                  {expiry.data.slice(0, 5).map((alert) => {
                    const level = LEVELS[alert.level]
                    return (
                      <li key={alert.batch_id}>
                        <a href="#/alerts" className="flex items-center justify-between gap-3 py-2.5 hover:bg-zinc-50">
                          <div className="min-w-0">
                            <p className="truncate text-sm font-medium">
                              {alert.item_name} <span className="font-normal text-zinc-500">{packLabel(alert.pack_size)}</span>
                            </p>
                            <p className="text-xs text-zinc-500">
                              {formatQty(stockLeft(alert), alert.pack_size)} left, {expiryText(alert.days_left)}
                            </p>
                          </div>
                          <Badge tone={level.tone}>{level.label}</Badge>
                        </a>
                      </li>
                    )
                  })}
                </ul>
                <a href="#/alerts" className="mt-3 inline-block text-sm font-medium text-zinc-900 underline underline-offset-4">
                  See all alerts
                </a>
              </>
            )}
          </Panel>

          <Panel title="Last 7 days" subtitle={report.data ? `${formatRupees(report.data.summary.sales_paise)} sold` : 'Sales per day'}>
            {report.error ? (
              <Notice>{report.error}</Notice>
            ) : !report.data ? (
              <ChartSkeleton />
            ) : report.data.summary.sale_count === 0 ? (
              <EmptyState title="No sales in the last 7 days" />
            ) : (
              <BarChart bars={weekBars} label={`Sales per day, ${formatDay(addDays(today, -6))} to ${formatDay(today)}`} />
            )}
          </Panel>
        </div>
      </div>
    </>
  )
}
