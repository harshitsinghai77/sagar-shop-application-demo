import { useCallback, useEffect, useMemo, useState } from 'react'
import SaleCart from '../components/SaleCart.jsx'
import SaleSheet from '../components/SaleSheet.jsx'
import SalesPanel from '../components/SalesPanel.jsx'
import { Notice, PageHeader, Spinner, Toast } from '../components/ui.jsx'
import { formatRupees, todayIST } from '../lib/format.js'
import { useItems, useSales, useStock } from '../lib/store.js'

/** `#/sell/<id>` opens that sale's sheet. */
const readHashSaleId = () => window.location.hash.match(/^#\/sell\/([^/]+)/)?.[1] ?? null

/** SELL-1 to SELL-7, AUD-1 to AUD-3: the counter screen. The cart comes first, today's sales sit beside it on desktop. */
export default function Sell({ me }) {
  const isOwner = me.role === 'owner'
  const items = useItems()
  const stock = useStock()
  const [day, setDay] = useState(todayIST)
  const [discountedOnly, setDiscountedOnly] = useState(false)
  const discounted = isOwner && discountedOnly
  const sales = useSales(day, discounted)
  const [openId, setOpenId] = useState(readHashSaleId)
  const [toast, setToast] = useState('')
  const clearToast = useCallback(() => setToast(''), [])

  useEffect(() => {
    const onHash = () => setOpenId(readHashSaleId())
    window.addEventListener('hashchange', onHash)
    return () => window.removeEventListener('hashchange', onHash)
  }, [])

  // Buys add stock too, so the counter fetches stock fresh each time it opens.
  useEffect(() => {
    stock.reload()
  }, [])

  const stockMap = useMemo(() => new Map((stock.data ?? []).map((s) => [`${s.item_id}|${s.pack_size}`, s.packs_left])), [stock.data])
  const packsLeft = (itemId, packSize) => stockMap.get(`${itemId}|${packSize}`) ?? 0

  function refresh() {
    stock.reload()
    sales.reload()
  }

  function onSaved(sale) {
    setToast(`Sale saved · ${formatRupees(sale.total_paise)}`)
    refresh()
  }

  const loadError = items.error || stock.error
  if (loadError) return <Notice>{loadError}</Notice>
  if (!items.data || !stock.data) return <Spinner />

  return (
    <>
      <PageHeader title="Sell" subtitle="Counter sales" />
      <div className="md:grid md:grid-cols-[minmax(0,1fr)_22rem] md:items-start md:gap-6">
        <SaleCart items={items.data} packsLeft={packsLeft} onSaved={onSaved} refresh={refresh} />
        <SalesPanel sales={sales} day={day} onDayChange={setDay} isOwner={isOwner} discounted={discounted} onDiscountedChange={setDiscountedOnly} />
      </div>
      {openId && <SaleSheet key={openId} id={openId} isOwner={isOwner} onClose={() => (window.location.hash = '#/sell')} onChanged={refresh} />}
      <Toast message={toast} onDone={clearToast} />
    </>
  )
}
