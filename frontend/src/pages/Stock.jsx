import { useCallback, useEffect, useMemo, useState } from 'react'
import CountSheet from '../components/CountSheet.jsx'
import { ChevronIcon } from '../components/icons.jsx'
import RecordWastageSheet from '../components/RecordWastageSheet.jsx'
import StockSheet from '../components/StockSheet.jsx'
import WastageSheet from '../components/WastageSheet.jsx'
import WastageTab from '../components/WastageTab.jsx'
import { Badge, EmptyState, Notice, PageHeader, SearchInput, Segmented, Spinner, Toast } from '../components/ui.jsx'
import { formatQty, packLabel } from '../lib/format.js'
import { stockLeft, useItems, useStock, useWastage, useExpiry } from '../lib/store.js'

/** `#/stock/<item_id>` opens that item's stock sheet. Alerts links use this. */
const readHashItemId = () => window.location.hash.match(/^#\/stock\/([^/]+)/)?.[1] ?? null

function SummaryChip({ label, value, tone }) {
  return (
    <div className="rounded-xl bg-white px-3 py-3 ring-1 ring-zinc-200">
      <p className="text-xs text-zinc-500">{label}</p>
      <p className={`mt-0.5 text-xl font-semibold tabular-nums ${tone}`}>{value}</p>
    </div>
  )
}

/** One active item: pack chips with packs left, expired packs shown apart, and a Low or Out badge when needed. */
function ItemCard({ row, packsOf }) {
  const { item, status, expired } = row
  return (
    <li>
      <a href={`#/stock/${item.id}`} className="flex items-center gap-3 px-4 py-3.5 hover:bg-zinc-50">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <p className="font-medium">{item.name}</p>
            {status === 'low' && <Badge tone="amber">Low</Badge>}
            {status === 'out' && <Badge tone="red">Out</Badge>}
            {expired > 0 && <Badge tone="red">{formatQty(expired, item.sold_loose ? 'loose' : 'pack')} expired</Badge>}
          </div>
          <p className="mt-0.5 text-xs text-zinc-500">{item.category}</p>
          <div className="mt-1.5 flex flex-wrap gap-1.5">
            {item.sold_loose ? (
              <span className={`rounded-md px-2 py-0.5 text-xs font-medium ${packsOf(item.id, 'loose') ? 'bg-zinc-100 text-zinc-800' : 'bg-zinc-50 text-zinc-400'}`}>
                By weight · {formatQty(packsOf(item.id, 'loose'), 'loose')} left
              </span>
            ) : (
              item.pack_sizes.map((pack) => {
                const left = packsOf(item.id, pack.size)
                return (
                  <span key={pack.size} className={`rounded-md px-2 py-0.5 text-xs font-medium ${left ? 'bg-zinc-100 text-zinc-800' : 'bg-zinc-50 text-zinc-400'}`}>
                    {packLabel(pack.size)} · {left} left
                  </span>
                )
              })
            )}
          </div>
        </div>
        <ChevronIcon className="size-4 shrink-0 text-zinc-300" />
      </a>
    </li>
  )
}

/** STOCK-1, STOCK-2, WASTE-1 to WASTE-5. Stock per item and pack size, with wastage and (owner) stock counts. */
export default function Stock({ me }) {
  const isOwner = me.role === 'owner'
  const items = useItems()
  const stock = useStock()
  const wastage = useWastage()
  const expiry = useExpiry()
  const [tab, setTab] = useState('stock')
  const [query, setQuery] = useState('')
  const [filter, setFilter] = useState('all')
  const [openId, setOpenId] = useState(readHashItemId)
  const [action, setAction] = useState(null) // { kind: 'waste' | 'count', batch, item, preset }
  const [openWasteId, setOpenWasteId] = useState(null)
  const [rev, setRev] = useState(0) // bumps after a stock change so the open stock sheet refetches its batches
  const [toast, setToast] = useState('')
  const clearToast = useCallback(() => setToast(''), [])

  useEffect(() => {
    const onHash = () => setOpenId(readHashItemId())
    window.addEventListener('hashchange', onHash)
    return () => window.removeEventListener('hashchange', onHash)
  }, [])

  // Buys and sales change stock on other pages, so the list is fetched fresh each time this page opens.
  useEffect(() => {
    stock.reload()
    wastage.reload()
  }, [])

  const packMap = useMemo(() => new Map((stock.data ?? []).map((s) => [`${s.item_id}|${s.pack_size}`, stockLeft(s)])), [stock.data])
  const packsOf = (itemId, packSize) => packMap.get(`${itemId}|${packSize}`) ?? 0

  const rows = useMemo(() => {
    const low = new Set(stock.totals.low ?? [])
    const totals = new Map()
    const expired = new Map()
    for (const s of stock.data ?? []) {
      totals.set(s.item_id, (totals.get(s.item_id) ?? 0) + stockLeft(s))
      expired.set(s.item_id, (expired.get(s.item_id) ?? 0) + (s.expired_packs ?? s.expired_grams ?? 0))
    }
    return (items.data ?? [])
      .filter((item) => item.active && !item.merged_into)
      .map((item) => {
        const total = totals.get(item.id) ?? 0
        const status = total === 0 ? 'out' : low.has(item.id) ? 'low' : 'ok'
        return { item, total, status, expired: expired.get(item.id) ?? 0 }
      })
  }, [items.data, stock.data, stock.totals])

  const loadError = items.error || stock.error
  if (loadError) return <Notice>{loadError}</Notice>
  if (!items.data || !stock.data) return <Spinner />

  const counts = {
    inStock: rows.filter((r) => r.total > 0).length,
    low: rows.filter((r) => r.status === 'low').length,
    out: rows.filter((r) => r.status === 'out').length,
  }
  const q = query.trim().toLowerCase()
  const visible = rows.filter(
    (r) => (filter === 'all' || r.status === filter) && (!q || r.item.name.toLowerCase().includes(q) || r.item.category.toLowerCase().includes(q)),
  )
  const openItem = openId && items.data.find((i) => i.id === openId)

  function closeStock() {
    window.location.hash = '#/stock'
  }

  /** A saved wastage or count changes stock, so the list and the open sheet refresh. */
  function changed() {
    stock.reload()
    wastage.reload()
    expiry.reload()
    setRev((n) => n + 1)
  }

  return (
    <>
      <PageHeader title="Stock" subtitle="Packs on the shelf, by batch" />
      <div className="mb-4">
        <Segmented
          options={[
            { value: 'stock', label: 'Stock' },
            { value: 'wastage', label: 'Wastage' },
          ]}
          value={tab}
          onChange={setTab}
        />
      </div>

      {tab === 'stock' ? (
        <>
          <div className="mb-4 grid grid-cols-3 gap-2">
            <SummaryChip label="In stock" value={counts.inStock} tone="text-zinc-900" />
            <SummaryChip label="Low" value={counts.low} tone={counts.low ? 'text-amber-700' : 'text-zinc-400'} />
            <SummaryChip label="Out" value={counts.out} tone={counts.out ? 'text-red-600' : 'text-zinc-400'} />
          </div>

          <div className="mb-4 flex flex-col gap-3 sm:flex-row sm:items-center">
            <div className="flex-1">
              <SearchInput value={query} onChange={setQuery} placeholder="Search items or categories" />
            </div>
            <Segmented
              options={[
                { value: 'all', label: 'All' },
                { value: 'low', label: 'Low' },
                { value: 'out', label: 'Out of stock' },
              ]}
              value={filter}
              onChange={setFilter}
            />
          </div>

          {visible.length === 0 ? (
            <EmptyState title={rows.length ? 'No items match' : 'No items yet'}>{rows.length ? 'Try another search or filter.' : 'Add items on the Items page.'}</EmptyState>
          ) : (
            <ul className="divide-y divide-zinc-100 overflow-hidden rounded-xl bg-white ring-1 ring-zinc-200">
              {visible.map((row) => (
                <ItemCard key={row.item.id} row={row} packsOf={packsOf} />
              ))}
            </ul>
          )}
        </>
      ) : (
        <WastageTab wastage={wastage} isOwner={isOwner} onOpen={setOpenWasteId} />
      )}

      {openItem && (
        <StockSheet
          key={openItem.id}
          item={openItem}
          isOwner={isOwner}
          rev={rev}
          onClose={closeStock}
          onRecord={(batch, preset) => setAction({ kind: 'waste', batch, item: openItem, preset })}
          onCount={(batch) => setAction({ kind: 'count', batch, item: openItem })}
        />
      )}
      {action?.kind === 'waste' && (
        <RecordWastageSheet
          key={action.batch.id}
          batch={action.batch}
          item={action.item}
          isOwner={isOwner}
          initialReason={action.preset?.reason ?? null}
          initialQuantity={action.preset?.quantity ?? 1}
          onClose={() => setAction(null)}
          onSaved={(message) => {
            setAction(null)
            setToast(message)
            changed()
          }}
        />
      )}
      {action?.kind === 'count' && (
        <CountSheet
          key={action.batch.id}
          batch={action.batch}
          item={action.item}
          onClose={() => setAction(null)}
          onSaved={(message) => {
            setAction(null)
            setToast(message)
            changed()
          }}
        />
      )}
      {openWasteId && <WastageSheet key={openWasteId} id={openWasteId} isOwner={isOwner} onClose={() => setOpenWasteId(null)} onChanged={changed} />}
      <Toast message={toast} onDone={clearToast} />
    </>
  )
}
