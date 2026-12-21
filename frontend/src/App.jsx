import { useCallback, useEffect, useState } from 'react'
import { api, devRoleStore } from './api.js'
import { sessionStore, signOut } from './auth.js'
import ErrorBoundary from './components/ErrorBoundary.jsx'
import { BellIcon, BoxIcon, ChartIcon, ClockIcon, HomeIcon, InboxIcon, LayersIcon, MessageIcon, MoreIcon, ReceiptIcon, TruckIcon } from './components/icons.jsx'
import ExpiryBanner from './components/ExpiryBanner.jsx'
import { Button, Segmented, Sheet, Spinner } from './components/ui.jsx'
import { useStore } from './lib/state.js'
import { clearBills, useLeaveWarning } from './lib/bills.js'
import { clearCollections, useExpiry } from './lib/store.js'
import Activity from './pages/Activity.jsx'
import Alerts from './pages/Alerts.jsx'
import Buy from './pages/Buy.jsx'
import Complaints from './pages/Complaints.jsx'
import Home from './pages/Home.jsx'
import Items from './pages/Items.jsx'
import Login from './pages/Login.jsx'
import Reports from './pages/Reports.jsx'
import Sell from './pages/Sell.jsx'
import Stock from './pages/Stock.jsx'
import Vendors from './pages/Vendors.jsx'

// ownerOnly pages are hidden from staff in the nav and fall back to Sell if opened by URL.
const PAGES = [
  { id: 'home', label: 'Home', icon: HomeIcon, component: Home, ownerOnly: true },
  { id: 'sell', label: 'Sell', icon: ReceiptIcon, component: Sell },
  { id: 'buy', label: 'Buy', icon: InboxIcon, component: Buy },
  { id: 'stock', label: 'Stock', icon: LayersIcon, component: Stock },
  { id: 'complaints', label: 'Complaints', icon: MessageIcon, component: Complaints },
  { id: 'items', label: 'Items', icon: BoxIcon, component: Items },
  { id: 'vendors', label: 'Vendors', icon: TruckIcon, component: Vendors },
  { id: 'alerts', label: 'Alerts', icon: BellIcon, component: Alerts },
  { id: 'activity', label: 'Activity', icon: ClockIcon, component: Activity },
  { id: 'reports', label: 'Reports', icon: ChartIcon, component: Reports, ownerOnly: true },
]

// Phone bottom nav shows four tabs per role. The other pages open from the More tab.
const OWNER_PHONE_PRIMARY = ['home', 'sell', 'stock', 'alerts']
const STAFF_PHONE_PRIMARY = ['sell', 'buy', 'stock', 'alerts']

const tabClass = (active) =>
  `flex flex-1 flex-col items-center justify-center gap-0.5 text-[11px] font-medium ${active ? 'text-zinc-900' : 'text-zinc-400'}`

function useHashPage() {
  // Sub-routes (#/stock/<id>) and query strings (#/complaints?batch_id=) do not change the page.
  const read = () => window.location.hash.replace('#/', '').split(/[/?]/)[0]
  const [page, setPage] = useState(read)
  useEffect(() => {
    const onHash = () => setPage(read())
    window.addEventListener('hashchange', onHash)
    return () => window.removeEventListener('hashchange', onHash)
  }, [])
  return page
}

function NavLink({ page, active, compact, badge }) {
  const Icon = page.icon
  return (
    <a
      href={`#/${page.id}`}
      aria-current={active ? 'page' : undefined}
      className={
        compact
          ? tabClass(active)
          : `flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium ${active ? 'bg-zinc-100 text-zinc-900' : 'text-zinc-500 hover:bg-zinc-50 hover:text-zinc-900'}`
      }
    >
      <span className="relative flex">
        <Icon className={compact ? 'size-6' : 'size-5'} />
        {badge && <span className="absolute -top-0.5 -right-1 size-2.5 rounded-full bg-red-500 ring-2 ring-white" />}
      </span>
      {page.label}
      {badge && <span className="sr-only">, needs attention</span>}
    </a>
  )
}

export default function App() {
  const session = useStore(sessionStore)
  const signedOut = !import.meta.env.DEV && !session.signedIn
  // Cached lists and open bills belong to the signed-in user, so drop them when the session ends.
  useEffect(() => {
    if (signedOut) {
      clearCollections()
      clearBills()
    }
  }, [signedOut])
  return signedOut ? <Login /> : <SignedInApp />
}

function SignedInApp() {
  const pageId = useHashPage()
  useLeaveWarning()
  const [me, setMe] = useState(null)
  const [error, setError] = useState('')
  const [moreOpen, setMoreOpen] = useState(false)

  const devRole = useStore(devRoleStore)
  const loadMe = useCallback(() => {
    setError('')
    api('/me')
      .then(setMe)
      .catch((err) => setError(err.message))
  }, [])
  useEffect(loadMe, [loadMe, devRole])

  const isOwner = me?.role === 'owner'
  const pages = PAGES.filter((p) => isOwner || !p.ownerOnly)
  const primaryIds = isOwner ? OWNER_PHONE_PRIMARY : STAFF_PHONE_PRIMARY
  const phonePrimary = pages.filter((p) => primaryIds.includes(p.id))
  const phoneMore = pages.filter((p) => !primaryIds.includes(p.id))

  const current = pages.find((p) => p.id === pageId) || pages.find((p) => p.id === (isOwner ? 'home' : 'sell'))
  const Page = current.component

  // Stock changes on every page (buys, sales, wastage), so the banner refreshes on each page change.
  const expiry = useExpiry()
  const reloadExpiry = expiry.reload
  useEffect(() => {
    reloadExpiry()
  }, [pageId, reloadExpiry])
  const alertsNeedAttention = (expiry.totals.counts?.expired ?? 0) + (expiry.totals.counts?.final ?? 0) > 0
  const moreActive = phoneMore.some((p) => p.id === current.id)

  return (
    <div className="min-h-dvh md:flex">
      <aside className="sticky top-0 hidden h-dvh w-60 shrink-0 flex-col border-r border-zinc-200 bg-white p-4 md:flex">
        <div className="mb-6 px-3">
          <p className="text-base font-semibold tracking-tight">Gujarati Sweets</p>
          <p className="text-xs text-zinc-500">Shop manager</p>
        </div>
        <nav className="space-y-1">
          {pages.map((page) => (
            <NavLink key={page.id} page={page} active={page.id === current.id} />
          ))}
        </nav>
        <div className="mt-auto space-y-2">
          {me && <p className="px-3 text-xs text-zinc-500">{me.username} · {me.role}</p>}
          {!import.meta.env.DEV && (
            <Button variant="secondary" className="w-full" onClick={() => signOut()}>
              Sign out
            </Button>
          )}
        </div>
      </aside>

      <div className="min-w-0 flex-1 pb-[calc(4rem+env(safe-area-inset-bottom))] md:pb-0">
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
        <footer className="px-4 pb-5 text-center text-xs text-zinc-400 md:px-8">Created with love by Harshit Singhai 2027</footer>
      </div>

      <nav className="fixed inset-x-0 bottom-0 z-10 flex h-[calc(4rem+env(safe-area-inset-bottom))] border-t border-zinc-200 bg-white/95 pb-[env(safe-area-inset-bottom)] backdrop-blur md:hidden">
        {phonePrimary.map((page) => (
          <NavLink key={page.id} page={page} active={page.id === current.id} compact badge={page.id === 'alerts' && alertsNeedAttention} />
        ))}
        <button type="button" onClick={() => setMoreOpen(true)} aria-current={moreActive ? 'page' : undefined} className={tabClass(moreActive)}>
          <MoreIcon className="size-6" />
          More
        </button>
      </nav>
      <Sheet open={moreOpen} onClose={() => setMoreOpen(false)} title="More">
        <nav className="space-y-1">
          {phoneMore.map((page) => {
            const Icon = page.icon
            const active = page.id === current.id
            return (
              <a
                key={page.id}
                href={`#/${page.id}`}
                onClick={() => setMoreOpen(false)}
                aria-current={active ? 'page' : undefined}
                className={`flex min-h-11 items-center gap-3 rounded-lg px-3 py-3 text-base font-medium ${active ? 'bg-zinc-100 text-zinc-900' : 'text-zinc-700 hover:bg-zinc-50'}`}
              >
                <Icon className="size-5" />
                {page.label}
              </a>
            )
          })}
        </nav>
        {!import.meta.env.DEV && (
          <Button variant="secondary" className="mt-4 w-full" onClick={() => signOut()}>
            Sign out
          </Button>
        )}
      </Sheet>
    </div>
  )
}
