export class ApiError extends Error {
  constructor(message, status) {
    super(message)
    this.status = status
  }
}

export async function api(path, { token, json, ...options } = {}) {
  const headers = {}
  if (token) headers['X-Reviewer-Token'] = token
  if (json) {
    headers['Content-Type'] = 'application/json'
    options.body = JSON.stringify(json)
  }
  let response
  try {
    response = await fetch(path, { ...options, headers })
  } catch {
    throw new ApiError('Cannot reach the server. Is it running?', 0)
  }
  if (!response.ok) {
    const body = await response.json().catch(() => ({}))
    const detail = typeof body.detail === 'string' ? body.detail : `Request failed (${response.status}).`
    throw new ApiError(detail, response.status)
  }
  const type = response.headers.get('content-type') || ''
  return type.startsWith('image/') ? response.blob() : response.json()
}

// Indian digit grouping: 20000000 paise is Rs 2,00,000.
export const rupees = (paise) => `Rs ${Math.floor(paise / 100).toLocaleString('en-IN')}`
