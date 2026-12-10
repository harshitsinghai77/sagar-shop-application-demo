import { useCallback, useEffect, useState } from 'react'
import { api, devRoleStore } from './api.js'
import ErrorBoundary from './components/ErrorBoundary.jsx'
import { BellIcon, BoxIcon, ClockIcon, InboxIcon, LayersIcon, MessageIcon, ReceiptIcon, TruckIcon } from './components/icons.jsx'
import ExpiryBanner from './components/ExpiryBanner.jsx'
import { Segmented, Spinner } from './components/ui.jsx'
import { useStore } from './lib/state.js'
import { clearCollections, useExpiry } from './lib/store.js'
import Activity from './pages/Activity.jsx'
import Alerts from './pages/Alerts.jsx'
import Buy from './pages/Buy.jsx'
import Complaints from './pages/Complaints.jsx'
import Items from './pages/Items.jsx'
import Sell from './pages/Sell.jsx'
import Stock from './pages/Stock.jsx'
import Vendors from './pages/Vendors.jsx'

const PAGES = [
  { id: 'sell', label: 'Sell', icon: ReceiptIcon, component: Sell },
  { id: 'buy', label: 'Buy', icon: InboxIcon, component: Buy },
  { id: 'stock', label: 'Stock', icon: LayersIcon, component: Stock },
  { id: 'complaints', label: 'Complaints', icon: MessageIcon, component: Complaints },
  { id: 'items', label: 'Items', icon: BoxIcon, component: Items },
  { id: 'vendors', label: 'Vendors', icon: TruckIcon, component: Vendors },
  { id: 'alerts', label: 'Alerts', icon: BellIcon, component: Alerts },
  { id: 'activity', label: 'Activity', icon: ClockIcon, component: Activity },
]

function useHashPage() {
  // Sub-routes (#/stock/<id>) and query strings (#/complaints?batch_id=) do not change the page.
  const read = () => window.location.hash.replace('#/', '').split(/[/?]/)[0] || PAGES[0].id
  const [page, setPage] = useState(read)
  useEffect(() => {
    const onHash = () => setPage(read())
    window.addEventListener('hashchange', onHash)
    return () => window.removeEventListener('hashchange', onHash)
  }, [])
  return page
}

function NavLink({ page, active, compact }) {
  const Icon = page.icon
  return (
    <a
      href={`#/${page.id}`}
      aria-current={active ? 'page' : undefined}
      className={
        compact
          ? `flex flex-1 flex-col items-center gap-0.5 py-2 text-[11px] font-medium ${active ? 'text-zinc-900' : 'text-zinc-400'}`
          : `flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium ${active ? 'bg-zinc-100 text-zinc-900' : 'text-zinc-500 hover:bg-zinc-50 hover:text-zinc-900'}`
      }
    >
      <Icon className={compact ? 'size-6' : 'size-5'} />
      {page.label}
    </a>
  )
}

export default function App() {
  const pageId = useHashPage()
  const [me, setMe] = useState(null)
  const [error, setError] = useState('')

  const devRole = useStore(devRoleStore)
  const loadMe = useCallback(() => {
    setError('')
    api('/me')
      .then(setMe)
      .catch((err) => setError(err.message))
  }, [])
  useEffect(loadMe, [loadMe, devRole])

  const current = PAGES.find((p) => p.id === pageId) || PAGES[0]
  const Page = current.component

  // Stock changes on every page (buys, sales, wastage), so the banner refreshes on each page change.
  const expiry = useExpiry()
  const reloadExpiry = expiry.reload
  useEffect(() => {
    reloadExpiry()
  }, [pageId, reloadExpiry])

  return (
    <div className="min-h-dvh md:flex">
      <aside className="sticky top-0 hidden h-dvh w-60 shrink-0 flex-col border-r border-zinc-200 bg-white p-4 md:flex">
        <div className="mb-6 px-3">
          <p className="text-base font-semibold tracking-tight">Gujarati Sweets</p>
          <p className="text-xs text-zinc-500">Shop manager</p>
        </div>
        <nav className="space-y-1">
          {PAGES.map((page) => (
            <NavLink key={page.id} page={page} active={page.id === current.id} />
          ))}
        </nav>
        {me && <p className="mt-auto px-3 text-xs text-zinc-500">{me.username} · {me.role}</p>}
      </aside>

      <div className="min-w-0 flex-1 pb-24 md:pb-0">
        <header className="sticky top-0 z-10 flex items-center justify-between border-b border-zinc-200 bg-white/80 px-4 py-3 backdrop-blur md:hidden">
          <p className="font-semibold tracking-tight">Gujarati Sweets</p>
          {me && <p className="text-xs text-zinc-500">{me.role}</p>}
        </header>
        {import.meta.env.DEV && (
          <div className="flex items-center justify-end gap-2 px-4 pt-3 text-xs text-zinc-500 md:px-8">
            Dev view as
            <Segmented
              options={[{ value: 'owner', label: 'Owner' }, { value: 'staff', label: 'Staff' }]}
              value={devRole}
              onChange={(role) => {
                devRoleStore.set(role)
                clearCollections()
              }}
            />
          </div>
        )}
        <main className="mx-auto max-w-4xl px-4 py-5 md:px-8 md:py-8">
          <ExpiryBanner />
          {error ? (
            <p className="text-sm text-red-600">
              Could not reach the server: {error}{' '}
              <button className="underline" onClick={loadMe}>
                Retry
              </button>
            </p>
          ) : me ? (
            <ErrorBoundary key={current.id}>
              <Page me={me} />
            </ErrorBoundary>
          ) : (
            <Spinner />
          )}
        </main>
      </div>

      <nav className="fixed inset-x-0 bottom-0 z-10 flex border-t border-zinc-200 bg-white/95 pb-[env(safe-area-inset-bottom)] backdrop-blur md:hidden">
        {PAGES.map((page) => (
          <NavLink key={page.id} page={page} active={page.id === current.id} compact />
        ))}
      </nav>
    </div>
  )
}
