import { useState } from 'react'
import { setNewPassword, signIn } from '../auth.js'
import { Alert, Button, Card, Field, Input } from '../components/ui.jsx'

const MESSAGES = {
  NotAuthorizedException: 'Wrong username or password.',
  UserNotFoundException: 'Wrong username or password.',
  InvalidPasswordException: 'Password must be at least 8 characters, with a number and a lowercase letter.',
  PasswordResetRequiredException: 'Ask the owner to reset your password.',
}

export default function Login({ onSignedIn }) {
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [challenge, setChallenge] = useState(null)
  const [newPassword, setNewPasswordValue] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  async function run(action) {
    setError('')
    setBusy(true)
    try {
      const result = await action()
      if (result.challenge) setChallenge(result)
      else onSignedIn()
    } catch (err) {
      setError(MESSAGES[err.code] || err.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <main className="flex min-h-screen items-center justify-center bg-orange-50 p-4">
      <Card className="w-full max-w-sm space-y-4">
        <div className="text-center">
          <h1 className="text-2xl font-bold text-orange-900">Gujarati Sweets</h1>
          <p className="text-sm text-stone-600">{challenge ? 'Set your own password' : 'Sign in to the shop'}</p>
        </div>
        {error && <Alert>{error}</Alert>}
        {challenge ? (
          <form
            className="space-y-4"
            onSubmit={(e) => {
              e.preventDefault()
              run(() => setNewPassword(challenge.username, newPassword, challenge.session))
            }}
          >
            <Field label="New password" hint="At least 8 characters, with a number">
              <Input
                type="password"
                autoComplete="new-password"
                value={newPassword}
                onChange={(e) => setNewPasswordValue(e.target.value)}
                required
                minLength={8}
                autoFocus
              />
            </Field>
            <Button type="submit" className="w-full" disabled={busy}>
              {busy ? 'Saving…' : 'Save password'}
            </Button>
          </form>
        ) : (
          <form
            className="space-y-4"
            onSubmit={(e) => {
              e.preventDefault()
              run(() => signIn(username.trim(), password))
            }}
          >
            <Field label="Username">
              <Input
                autoComplete="username"
                autoCapitalize="none"
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                required
                autoFocus
              />
            </Field>
            <Field label="Password">
              <Input
                type="password"
                autoComplete="current-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                required
              />
            </Field>
            <Button type="submit" className="w-full" disabled={busy}>
              {busy ? 'Signing in…' : 'Sign in'}
            </Button>
          </form>
        )}
      </Card>
    </main>
  )
}
