import { AWS_REGION, COGNITO_CLIENT_ID } from './config.js'

const COGNITO_URL = `https://cognito-idp.${AWS_REGION}.amazonaws.com/`
const STORAGE_KEY = 'gs.session'

async function cognito(action, body) {
  const response = await fetch(COGNITO_URL, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/x-amz-json-1.1',
      'X-Amz-Target': `AWSCognitoIdentityProviderService.${action}`,
    },
    body: JSON.stringify(body),
  })
  const data = await response.json()
  if (!response.ok) {
    const error = new Error(data.message || 'Sign-in failed')
    error.code = (data.__type || '').split('#').pop()
    throw error
  }
  return data
}

function saveTokens(result, previousRefreshToken) {
  const session = {
    accessToken: result.AccessToken,
    refreshToken: result.RefreshToken || previousRefreshToken,
    expiresAt: Date.now() + (result.ExpiresIn - 60) * 1000,
  }
  localStorage.setItem(STORAGE_KEY, JSON.stringify(session))
  return session
}

export async function signIn(username, password) {
  const data = await cognito('InitiateAuth', {
    AuthFlow: 'USER_PASSWORD_AUTH',
    ClientId: COGNITO_CLIENT_ID,
    AuthParameters: { USERNAME: username, PASSWORD: password },
  })
  if (data.ChallengeName === 'NEW_PASSWORD_REQUIRED') {
    return { challenge: 'NEW_PASSWORD_REQUIRED', session: data.Session, username }
  }
  return { tokens: saveTokens(data.AuthenticationResult) }
}

export async function setNewPassword(username, newPassword, session) {
  const data = await cognito('RespondToAuthChallenge', {
    ChallengeName: 'NEW_PASSWORD_REQUIRED',
    ClientId: COGNITO_CLIENT_ID,
    Session: session,
    ChallengeResponses: { USERNAME: username, NEW_PASSWORD: newPassword },
  })
  return { tokens: saveTokens(data.AuthenticationResult) }
}

export function signOut() {
  localStorage.removeItem(STORAGE_KEY)
}

export async function getAccessToken() {
  const saved = JSON.parse(localStorage.getItem(STORAGE_KEY) || 'null')
  if (!saved) return null
  if (Date.now() < saved.expiresAt) return saved.accessToken
  try {
    const data = await cognito('InitiateAuth', {
      AuthFlow: 'REFRESH_TOKEN_AUTH',
      ClientId: COGNITO_CLIENT_ID,
      AuthParameters: { REFRESH_TOKEN: saved.refreshToken },
    })
    return saveTokens(data.AuthenticationResult, saved.refreshToken).accessToken
  } catch {
    signOut()
    return null
  }
}
