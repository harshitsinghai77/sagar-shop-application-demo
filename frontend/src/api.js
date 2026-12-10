import { getAccessToken, SESSION_ENDED, signOut } from './auth.js'
import { createStore } from './lib/state.js'

export class ApiError extends Error {
  constructor(status, body) {
    super(body?.error || body?.message || `Request failed (${status})`)
    this.status = status
    this.body = body
  }
}

// Local dev: sign-in is parked, the local server acts as this role. In memory only.
export const devRoleStore = createStore('owner')

export async function api(path, { method = 'GET', body } = {}) {
  const token = import.meta.env.DEV ? null : await getAccessToken()
  const response = await fetch(`/api${path}`, {
    method,
    headers: {
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...(import.meta.env.DEV ? { 'X-Dev-Role': devRoleStore.get() } : {}),
      ...(body !== undefined ? { 'Content-Type': 'application/json' } : {}),
    },
    body: body !== undefined ? JSON.stringify(body) : undefined,
  })
  const data = await response.json().catch(() => null)
  // A rejected token means the session is gone: back to sign-in with a reason.
  if (response.status === 401 && !import.meta.env.DEV) signOut(SESSION_ENDED)
  if (!response.ok) throw new ApiError(response.status, data)
  return data
}
