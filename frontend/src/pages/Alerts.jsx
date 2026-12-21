import { useCallback, useEffect, useState } from 'react'
import { api } from '../api.js'
import RecordWastageSheet from '../components/RecordWastageSheet.jsx'
import { Badge, Button, EmptyState, Notice, PageHeader, Spinner, Toast } from '../components/ui.jsx'
import { expiryText, formatDay, formatQty, packLabel, packWord } from '../lib/format.js'
import { useBatches, useExpiry, useItems, useStock, stockLeft } from '../lib/store.js'

const LEVELS = {
  expired: { label: 'Expired', tone: 'red' },
  final: { label: 'Final', tone: 'amber' },
  first: { label: 'Early', tone: 'neutral' },
}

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

/** One expiring batch with its level, expiry text, discount mark and the two quick actions (EXP-3, EXP-4). */
function ExpiringRow({ alert, busy, onToggleDiscount, onWaste }) {
  const level = LEVELS[alert.level]
  const expired = alert.level === 'expired'
  return (
    <li className="px-4 py-3.5">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="flex flex-wrap items-center gap-2 font-medium">
            {alert.item_name} <span className="font-normal text-zinc-500">{packLabel(alert.pack_size)}</span>
            {alert.discount_marked && <Badge tone="amber">Discount</Badge>}
          </p>
          <p className="mt-0.5 text-sm text-zinc-600">
            {alert.vendor_name} · {formatQty(stockLeft(alert), alert.pack_size)} left
          </p>
          <p className={`mt-0.5 text-sm ${expired ? 'font-medium text-red-600' : 'text-zinc-600'}`}>
            {formatDay(alert.expiry_date)} · {expiryText(alert.days_left)}
          </p>
        </div>
        <Badge tone={level.tone}>{level.label}</Badge>
      </div>
      <div className="mt-3 flex flex-wrap gap-2">
        <Button variant="secondary" disabled={busy} onClick={() => onToggleDiscount(alert)}>
          {alert.discount_marked ? 'Clear discount' : 'Mark for discount'}
        </Button>
        <Button variant="ghost" onClick={() => onWaste(alert)}>
          Move to wastage
        </Button>
      </div>
    </li>
  )
}

/** EXP-1 to EXP-4, STOCK-2. Expiring batches with quick actions; low-stock list and alert rules from the item master. */
export default function Alerts({ me }) {
  const isOwner = me.role === 'owner'
  const { data, error } = useItems()
  const stock = useStock()
  const expiry = useExpiry()
  const batches = useBatches()
  const [busyId, setBusyId] = useState(null)
  const [actionError, setActionError] = useState('')
  const [wasting, setWasting] = useState(null) // { alert, batch }
  const [toast, setToast] = useState('')
  const clearToast = useCallback(() => setToast(''), [])

  useEffect(() => {
    stock.reload()
    batches.reload()
  }, [])

  const items = data && data.filter((i) => i.active)
  const lowIds = new Set(stock.totals.low ?? [])
  const lowItems = (data ?? []).filter((i) => i.active && lowIds.has(i.id))
  const packsOf = (itemId) => (stock.data ?? []).filter((s) => s.item_id === itemId).reduce((sum, s) => sum + stockLeft(s), 0)

  async function toggleDiscount(alert) {
    setBusyId(alert.batch_id)
    setActionError('')
    try {
      const batch = await api(`/batches/${alert.batch_id}/discount`, { method: 'PUT', body: { discount_marked: !alert.discount_marked } })
      batches.upsert(batch)
      expiry.reload()
      setToast(alert.discount_marked ? `Discount cleared · ${alert.item_name}` : `Marked for discount · ${alert.item_name}`)
    } catch (err) {
      setActionError(err.message)
    } finally {
      setBusyId(null)
    }
  }

  function moveToWastage(alert) {
    const batch = batches.data?.find((b) => b.id === alert.batch_id)
    if (!batch) return setActionError('Could not load this batch. Reload the page and try again.')
    setActionError('')
    setWasting({ alert, batch })
  }

  return (
    <>
      <PageHeader title="Alerts" subtitle="Expiry and low-stock warnings for the shop" />
      {actionError && <Notice>{actionError}</Notice>}

      <Section title="Expiring soon" subtitle="Batches past their first alert or close to expiry, most urgent first.">
        {expiry.error ? (
          <Notice>{expiry.error}</Notice>
        ) : !expiry.data ? (
          <Spinner />
        ) : expiry.data.length === 0 ? (
          <EmptyState title="Nothing expiring">Alerts appear here once stock arrives through buy entries.</EmptyState>
        ) : (
          <ul className="divide-y divide-zinc-100 overflow-hidden rounded-xl bg-white ring-1 ring-zinc-200">
            {expiry.data.map((alert) => (
              <ExpiringRow key={alert.batch_id} alert={alert} busy={busyId === alert.batch_id} onToggleDiscount={toggleDiscount} onWaste={moveToWastage} />
            ))}
          </ul>
        )}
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

      {wasting && (
        <RecordWastageSheet
          key={wasting.batch.id}
          batch={wasting.batch}
          item={{ name: wasting.alert.item_name }}
          isOwner={isOwner}
          initialReason={wasting.alert.level === 'expired' ? 'expired' : 'spoiled'}
          initialQuantity={wasting.batch.quantity_left}
          onClose={() => setWasting(null)}
          onSaved={(message) => {
            setWasting(null)
            setToast(message)
            stock.reload()
            batches.reload()
            expiry.reload()
          }}
        />
      )}
      <Toast message={toast} onDone={clearToast} />
    </>
  )
}
