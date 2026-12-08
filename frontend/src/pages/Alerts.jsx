import { useEffect, useState } from 'react'
import { api } from '../api.js'
import { EmptyState, Notice, PageHeader, Spinner } from '../components/ui.jsx'

function Section({ title, subtitle, children }) {
  return (
    <section className="mb-8">
      <h2 className="text-base font-semibold">{title}</h2>
      {subtitle && <p className="mb-3 text-sm text-zinc-500">{subtitle}</p>}
      {children}
    </section>
  )
}

/** EXP-1, EXP-2, EXP-3, STOCK-2. Live alerts need batches (M2) and stock levels (M4); rules come from the item master. */
export default function Alerts() {
  const [items, setItems] = useState(null)
  const [error, setError] = useState('')
  useEffect(() => {
    api('/items')
      .then((data) => setItems(data.items.filter((i) => i.active)))
      .catch((err) => setError(err.message))
  }, [])

  return (
    <>
      <PageHeader title="Alerts" subtitle="Expiry and low-stock warnings for the shop" />

      <Section title="Expiring soon" subtitle="Batches past their first alert or close to expiry, most urgent first.">
        <EmptyState title="Nothing expiring">Alerts appear here once stock arrives through buy entries.</EmptyState>
      </Section>

      <Section title="Low stock" subtitle="Items below the level the owner set.">
        <EmptyState title="No low stock">Stock levels appear here once buys and sales are recorded.</EmptyState>
      </Section>

      <Section title="Alert rules" subtitle="When each item raises an alert. The owner changes these on the item.">
        {error ? (
          <Notice>{error}</Notice>
        ) : !items ? (
          <Spinner />
        ) : items.length === 0 ? (
          <EmptyState title="No items yet" />
        ) : (
          <div className="overflow-x-auto rounded-xl bg-white ring-1 ring-zinc-200">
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
                  const firstDay = Math.max(1, Math.round((item.shelf_life_days * item.first_alert_pct) / 100))
                  return (
                    <tr key={item.id}>
                      <td className="px-4 py-2.5 font-medium">
                        <a href="#/items" className="hover:underline">
                          {item.name}
                        </a>
                      </td>
                      <td className="px-4 py-2.5 text-zinc-600">{item.shelf_life_days} d</td>
                      <td className="px-4 py-2.5 text-zinc-600">Day {firstDay}</td>
                      <td className="px-4 py-2.5 text-zinc-600">{item.second_alert_days === 0 ? 'On expiry day' : `${item.second_alert_days} d before`}</td>
                      <td className="px-4 py-2.5 text-zinc-600">{item.low_stock_threshold ? `${item.low_stock_threshold} packs` : 'Off'}</td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
      </Section>
    </>
  )
}
