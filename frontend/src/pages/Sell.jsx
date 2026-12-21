import { useCallback, useEffect, useMemo, useState } from 'react'
import BillStrip from '../components/BillStrip.jsx'
import SaleCart from '../components/SaleCart.jsx'
import SaleSheet from '../components/SaleSheet.jsx'
import SalesPanel from '../components/SalesPanel.jsx'
import { Notice, PageHeader, Spinner, Toast } from '../components/ui.jsx'
import { addBill, closeBill, packsHeldElsewhere, selectBill, useBills } from '../lib/bills.js'
import { formatRupees, todayIST } from '../lib/format.js'
import { stockLeft, useExpiry, useItems, useSales, useStock, useBatches } from '../lib/store.js'

/** `#/sell/<id>` opens that sale's sheet. */
const readHashSaleId = () => window.location.hash.match(/^#\/sell\/([^/]+)/)?.[1] ?? null

/** SELL-1 to SELL-7, AUD-1 to AUD-3: the counter screen. The cart comes first, today's sales sit beside it on desktop. */
export default function Sell({ me }) {
  const isOwner = me.role === 'owner'
  const items = useItems()
  const stock = useStock()
  const batches = useBatches()
  const expiry = useExpiry()
  const [day, setDay] = useState(todayIST)
  const [discountedOnly, setDiscountedOnly] = useState(false)
  const discounted = isOwner && discountedOnly
  const sales = useSales(day, discounted)
  const [openId, setOpenId] = useState(readHashSaleId)
  const [toast, setToast] = useState('')
  const clearToast = useCallback(() => setToast(''), [])
  const { bills, activeId } = useBills()
  const held = useMemo(() => packsHeldElsewhere(bills, activeId), [bills, activeId])
  const active = bills.find((b) => b.id === activeId)

  useEffect(() => {
    const onHash = () => setOpenId(readHashSaleId())
    window.addEventListener('hashchange', onHash)
    return () => window.removeEventListener('hashchange', onHash)
  }, [])

  // Buys add stock too, so the counter fetches stock fresh each time it opens.
  useEffect(() => {
    stock.reload()
    batches.reload()
  }, [])

  const stockMap = useMemo(() => new Map((stock.data ?? []).map((s) => [`${s.item_id}|${s.pack_size}`, stockLeft(s)])), [stock.data])
  // Packs in other open bills on this device are not left for this one. The server check at save is still the final word.
  const packsLeft = (itemId, packSize) => Math.max(0, (stockMap.get(`${itemId}|${packSize}`) ?? 0) - (held.get(`${itemId}|${packSize}`) ?? 0))

  // EXP-4: a pack with a discount-marked batch that is still sellable shows a Discount tag.
  const markedMap = useMemo(
    () => new Set((batches.data ?? []).filter((b) => b.discount_marked && b.expiry_date >= todayIST()).map((b) => `${b.item_id}|${b.pack_size}`)),
    [batches.data],
  )
  const isMarked = (itemId, packSize) => markedMap.has(`${itemId}|${packSize}`)

  function refresh() {
    stock.reload()
    batches.reload()
    expiry.reload()
    sales.reload()
  }

  function onSaved(sale, billId) {
    closeBill(billId)
    setToast(`Sale saved · ${formatRupees(sale.total_paise)}`)
    refresh()
  }

  const loadError = items.error || stock.error
  if (loadError) return <Notice>{loadError}</Notice>
  if (!items.data || !stock.data) return <Spinner />

  return (
    <>
      <PageHeader title="Sell" subtitle="Counter sales" />
      <BillStrip bills={bills} activeId={activeId} onSelect={selectBill} onNew={addBill} />
      <div className="md:grid md:grid-cols-[minmax(0,1fr)_22rem] md:items-start md:gap-6">
        <SaleCart key={active.id} bill={active} items={items.data} packsLeft={packsLeft} isMarked={isMarked} onSaved={onSaved} refresh={refresh} />
        <SalesPanel sales={sales} day={day} onDayChange={setDay} isOwner={isOwner} discounted={discounted} onDiscountedChange={setDiscountedOnly} />
      </div>
      {openId && <SaleSheet key={openId} id={openId} isOwner={isOwner} onClose={() => (window.location.hash = '#/sell')} onChanged={refresh} />}
      <Toast message={toast} onDone={clearToast} />
    </>
  )
}
