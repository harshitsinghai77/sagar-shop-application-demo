import { useEffect, useState } from 'react'
import NewBuySheet from '../components/NewBuySheet.jsx'
import { PlusIcon } from '../components/icons.jsx'
import PurchaseRow from '../components/PurchaseRow.jsx'
import PurchaseSheet from '../components/PurchaseSheet.jsx'
import { Button, EmptyState, Notice, PageHeader, Segmented, Spinner } from '../components/ui.jsx'
import { formatRupees } from '../lib/format.js'
import { useItems, usePurchases, useVendors } from '../lib/store.js'

/** `#/buy/<id>` opens that buy's sheet. Vendor pages and deep links use this. */
const readHashBuyId = () => window.location.hash.match(/^#\/buy\/([^/]+)/)?.[1] ?? null

/** BUY-1 to BUY-3: recent buys, newest first. Owner sees the unpaid total. */
export default function Buy({ me }) {
  const isOwner = me.role === 'owner'
  const purchases = usePurchases()
  const vendors = useVendors()
  const items = useItems()
  const [filter, setFilter] = useState('all')
  const [creating, setCreating] = useState(false)
  const [openId, setOpenId] = useState(readHashBuyId)

  useEffect(() => {
    const onHash = () => setOpenId(readHashBuyId())
    window.addEventListener('hashchange', onHash)
    return () => window.removeEventListener('hashchange', onHash)
  }, [])

  const loadError = purchases.error || vendors.error || items.error
  if (loadError) return <Notice>{loadError}</Notice>
  if (!purchases.data || !vendors.data || !items.data) return <Spinner />

  const rows = purchases.data
  const visible = filter === 'unpaid' ? rows.filter((p) => p.payment_status === 'unpaid') : rows
  const unpaid = purchases.totals.unpaid_total_paise

  return (
    <>
      <PageHeader
        title="Buy"
        subtitle="Stock coming in from vendors"
        action={
          <Button onClick={() => setCreating(true)}>
            <PlusIcon className="size-4" /> New buy
          </Button>
        }
      />

      {isOwner && unpaid !== undefined && (
        <div className="mb-4 flex items-center justify-between rounded-xl bg-amber-50 px-4 py-3 ring-1 ring-inset ring-amber-200">
          <span className="text-sm font-medium text-amber-900">Unpaid to vendors</span>
          <span className="text-lg font-semibold tabular-nums text-amber-900">{formatRupees(unpaid)}</span>
        </div>
      )}

      <div className="mb-4">
        <Segmented
          options={[
            { value: 'all', label: 'All' },
            { value: 'unpaid', label: 'Unpaid' },
          ]}
          value={filter}
          onChange={setFilter}
        />
      </div>

      {visible.length === 0 ? (
        <EmptyState
          title={rows.length ? 'No unpaid buys' : 'No buys yet'}
          action={!rows.length && <Button onClick={() => setCreating(true)}>New buy</Button>}
        >
          {rows.length ? 'Every buy in the last 30 days is paid.' : 'Record the first delivery from a vendor.'}
        </EmptyState>
      ) : (
        <ul className="divide-y divide-zinc-100 overflow-hidden rounded-xl bg-white ring-1 ring-zinc-200">
          {visible.map((purchase) => (
            <li key={purchase.id}>
              <PurchaseRow purchase={purchase} />
            </li>
          ))}
        </ul>
      )}

      {creating && (
        <NewBuySheet
          vendors={vendors.data}
          items={items.data}
          onClose={() => setCreating(false)}
          onSaved={(saved) => {
            setCreating(false)
            purchases.upsert(saved)
          }}
        />
      )}
      {openId && <PurchaseSheet key={openId} id={openId} onClose={() => (window.location.hash = '#/buy')} onChanged={purchases.upsert} />}
    </>
  )
}
