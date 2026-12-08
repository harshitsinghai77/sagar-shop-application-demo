import { getAccessToken } from './auth.js'

export class ApiError extends Error {
  constructor(status, body) {
    super(body?.error || body?.message || `Request failed (${status})`)
    this.status = status
    this.body = body
  }
}

// Local dev: sign-in is parked, the local server acts as this role.
export const devRole = () => localStorage.getItem('gs.devRole') || 'owner'
export const setDevRole = (role) => localStorage.setItem('gs.devRole', role)

export async function api(path, { method = 'GET', body } = {}) {
  const token = import.meta.env.DEV ? null : await getAccessToken()
  const response = await fetch(`/api${path}`, {
    method,
    headers: {
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...(import.meta.env.DEV ? { 'X-Dev-Role': devRole() } : {}),
      ...(body !== undefined ? { 'Content-Type': 'application/json' } : {}),
    },
    body: body !== undefined ? JSON.stringify(body) : undefined,
  })
  const data = await response.json().catch(() => null)
  if (!response.ok) throw new ApiError(response.status, data)
  return data
}
