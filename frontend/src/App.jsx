import { useCallback, useEffect, useState } from 'react'
import { api } from './api.js'
import { getAccessToken, signOut } from './auth.js'
import { Button } from './components/ui.jsx'
import Login from './pages/Login.jsx'

export default function App() {
  const [me, setMe] = useState(undefined)

  const loadMe = useCallback(async () => {
    if (!(await getAccessToken())) return setMe(null)
    try {
      setMe(await api('/me'))
    } catch {
      signOut()
      setMe(null)
    }
  }, [])

  useEffect(() => {
    loadMe()
  }, [loadMe])

  if (me === undefined) return <p className="p-6 text-stone-600">Loading…</p>
  if (me === null) return <Login onSignedIn={loadMe} />

  return (
    <div className="min-h-screen bg-orange-50">
      <header className="flex items-center justify-between bg-orange-800 px-4 py-3 text-white">
        <h1 className="text-lg font-bold">Gujarati Sweets</h1>
        <div className="flex items-center gap-3 text-sm">
          <span>
            {me.username} · {me.role}
          </span>
          <Button
            variant="ghost"
            className="min-h-10 text-white hover:bg-orange-700"
            onClick={() => {
              signOut()
              setMe(null)
            }}
          >
            Sign out
          </Button>
        </div>
      </header>
      <main className="mx-auto max-w-3xl p-4">
        <p className="text-stone-700">Signed in as {me.username}.</p>
      </main>
    </div>
  )
}
