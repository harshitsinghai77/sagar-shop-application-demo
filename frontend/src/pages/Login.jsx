import { useState } from 'react'
import { setNewPassword, sessionStore, signIn } from '../auth.js'
import { Button, Field, Input, Notice } from '../components/ui.jsx'
import { useStore } from '../lib/state.js'

// Other Cognito errors pass through their own message, which describes the password policy.
const MESSAGES = {
  NotAuthorizedException: 'Wrong username or password.',
  UserNotFoundException: 'Wrong username or password.',
  PasswordResetRequiredException: 'Ask the owner to reset your password.',
}

// Shown instead of the app when there is no session. Success updates sessionStore, and App swaps this screen out.
export default function Login() {
  const { notice } = useStore(sessionStore)
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [challenge, setChallenge] = useState(null)
  const [newPassword, setNewPasswordValue] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  async function run(action) {
    setError('')
    setBusy(true)
    try {
      const result = await action()
      if (result.challenge) setChallenge(result)
    } catch (err) {
      setError(MESSAGES[err.code] || err.message)
    } finally {
      setBusy(false)
    }
  }

  function submitSignIn(e) {
    e.preventDefault()
    run(() => signIn(username.trim(), password))
  }

  function submitNewPassword(e) {
    e.preventDefault()
    if (newPassword !== confirmPassword) {
      setError('The two passwords do not match.')
      return
    }
    run(() => setNewPassword(challenge.username, newPassword, challenge.session))
  }

  const message = error || notice

  return (
    <main className="flex min-h-dvh items-center justify-center bg-zinc-50 p-4">
      <div className="w-full max-w-sm space-y-6 rounded-2xl bg-white p-6 shadow-sm ring-1 ring-zinc-200">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Gujarati Sweets</h1>
          <p className="mt-0.5 text-sm text-zinc-500">{challenge ? 'Choose a new password to continue' : 'Shop manager. Sign in to continue.'}</p>
        </div>
        {message && <Notice>{message}</Notice>}
        {challenge ? (
          <form className="space-y-4" onSubmit={submitNewPassword}>
            <Field label="New password">
              <Input
                type="password"
                autoComplete="new-password"
                value={newPassword}
                onChange={(e) => setNewPasswordValue(e.target.value)}
                minLength={8}
                required
                autoFocus
              />
            </Field>
            <Field label="Confirm new password">
              <Input
                type="password"
                autoComplete="new-password"
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
                minLength={8}
                required
              />
            </Field>
            <Button type="submit" size="lg" className="w-full" disabled={busy}>
              {busy ? 'Saving…' : 'Save password'}
            </Button>
          </form>
        ) : (
          <form className="space-y-4" onSubmit={submitSignIn}>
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
              <Input type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required />
            </Field>
            <Button type="submit" size="lg" className="w-full" disabled={busy}>
              {busy ? 'Signing in…' : 'Sign in'}
            </Button>
          </form>
        )}
      </div>
    </main>
  )
}
