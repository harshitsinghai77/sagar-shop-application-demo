import { useEffect } from 'react'
import { Badge, EmptyState, Notice, PageHeader, Spinner } from '../components/ui.jsx'
import { packWord } from '../lib/format.js'
import { useItems, useStock } from '../lib/store.js'

function Section({ title, subtitle, children }) {
  return (
    <section className="mb-8">
      <h2 className="text-base font-semibold">{title}</h2>
      {subtitle && <p className="mb-3 text-sm text-zinc-500">{subtitle}</p>}
      {children}
    </section>
  )
}

/** The alert rules of one item, as short display text. */
function rulesOf(item) {
  const firstDay = Math.max(1, Math.round((item.shelf_life_days * item.first_alert_pct) / 100))
  return {
    shelfLife: `${item.shelf_life_days} d`,
    firstAlert: `day ${firstDay}`,
    finalAlert: item.second_alert_days === 0 ? 'on expiry day' : `${item.second_alert_days} d before`,
    lowStock: item.low_stock_threshold ? `${item.low_stock_threshold} packs` : 'off',
  }
}

/** EXP-1, EXP-2, EXP-3, STOCK-2. Live alerts need batches (M2) and stock levels (M4); rules come from the item master. */
export default function Alerts() {
  const { data, error } = useItems()
  const stock = useStock()
  useEffect(() => {
    stock.reload()
  }, [])
  const items = data && data.filter((i) => i.active)
  const lowIds = new Set(stock.totals.low ?? [])
  const lowItems = (data ?? []).filter((i) => i.active && lowIds.has(i.id))
  const packsOf = (itemId) => (stock.data ?? []).filter((s) => s.item_id === itemId).reduce((sum, s) => sum + s.packs_left, 0)

  return (
    <>
      <PageHeader title="Alerts" subtitle="Expiry and low-stock warnings for the shop" />

      <Section title="Expiring soon" subtitle="Batches past their first alert or close to expiry, most urgent first.">
        <EmptyState title="Nothing expiring">Alerts appear here once stock arrives through buy entries.</EmptyState>
      </Section>

      <Section title="Low stock" subtitle="Items at or below the level the owner set, and items out of stock.">
        {stock.error ? (
          <Notice>{stock.error}</Notice>
        ) : !data || !stock.data ? (
          <Spinner />
        ) : lowItems.length === 0 ? (
          <EmptyState title="No low stock">Items show here when their packs drop to the level the owner set.</EmptyState>
        ) : (
          <ul className="divide-y divide-zinc-100 overflow-hidden rounded-xl bg-white ring-1 ring-zinc-200">
            {lowItems.map((item) => {
              const packs = packsOf(item.id)
              return (
                <li key={item.id}>
                  <a href={`#/stock/${item.id}`} className="flex items-center justify-between gap-3 px-4 py-3 hover:bg-zinc-50">
                    <div className="min-w-0">
                      <p className="font-medium">{item.name}</p>
                      <p className="mt-0.5 text-sm text-zinc-600">{packs ? `${packs} ${packWord(packs)} left · low at ${item.low_stock_threshold}` : 'No packs left'}</p>
                    </div>
                    {packs === 0 ? <Badge tone="red">Out</Badge> : <Badge tone="amber">Low</Badge>}
                  </a>
                </li>
              )
            })}
          </ul>
        )}
      </Section>

      <Section title="Alert rules" subtitle="When each item raises an alert. The owner changes these on the item.">
        {error ? (
          <Notice>{error}</Notice>
        ) : !items ? (
          <Spinner />
        ) : items.length === 0 ? (
          <EmptyState title="No items yet" />
        ) : (
          <>
            <ul className="divide-y divide-zinc-100 overflow-hidden rounded-xl bg-white ring-1 ring-zinc-200 sm:hidden">
              {items.map((item) => {
                const rules = rulesOf(item)
                return (
                  <li key={item.id}>
                    <a href={`#/items/${item.id}`} className="block px-4 py-3 hover:bg-zinc-50">
                      <p className="font-medium">{item.name}</p>
                      <p className="mt-0.5 text-sm text-zinc-600">
                        Shelf life {rules.shelfLife} · First alert {rules.firstAlert} · Final {rules.finalAlert} · Low stock {rules.lowStock}
                      </p>
                    </a>
                  </li>
                )
              })}
            </ul>
            <div className="hidden overflow-x-auto rounded-xl bg-white ring-1 ring-zinc-200 sm:block">
              <table className="w-full text-sm">
                <thead className="border-b border-zinc-100 text-left text-xs font-medium text-zinc-500">
                  <tr>
                    <th className="px-4 py-2.5">Item</th>
                    <th className="px-4 py-2.5">Shelf life</th>
                    <th className="px-4 py-2.5">First alert</th>
                    <th className="px-4 py-2.5">Final alert</th>
                    <th className="px-4 py-2.5">Low stock at</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-zinc-100">
                  {items.map((item) => {
                    const rules = rulesOf(item)
                    return (
                      <tr key={item.id}>
                        <td className="px-4 py-2.5 font-medium">
                          <a href={`#/items/${item.id}`} className="hover:underline">
                            {item.name}
                          </a>
                        </td>
                        <td className="px-4 py-2.5 text-zinc-600">{rules.shelfLife}</td>
                        <td className="px-4 py-2.5 text-zinc-600">{rules.firstAlert}</td>
                        <td className="px-4 py-2.5 text-zinc-600">{rules.finalAlert}</td>
                        <td className="px-4 py-2.5 text-zinc-600">{rules.lowStock}</td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          </>
        )}
      </Section>
    </>
  )
}
