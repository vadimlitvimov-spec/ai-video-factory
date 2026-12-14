// Same JSON API and cookies as the classic panel (/assets/api.js).
export class ApiError extends Error {
  status: number
  constructor(message: string, status: number) { super(message); this.status = status }
}

const csrf = () => decodeURIComponent(document.cookie.split('; ').find(x => x.startsWith('factory_csrf='))?.split('=')[1] || '')

export async function api<T = any>(path: string, options: RequestInit = {}): Promise<T> {
  let response: Response
  try {
    response = await fetch('/api' + path, {
      ...options, credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf(), ...(options.headers || {}) },
    })
  } catch (e: any) {
    if (e?.name === 'AbortError') throw e
    throw new ApiError('Связь с сервером потеряна. Заказы продолжают выполняться.', 0)
  }
  const data = await response.json().catch(() => ({}))
  if (!response.ok) throw new ApiError(data.detail || 'Не удалось выполнить запрос.', response.status)
  return data as T
}

// Persisted, idempotent write: a lost answer is picked up again by the same request key.
export async function send<T = any>(path: string, body: Record<string, unknown>, requests = '/own-broll/requests/'): Promise<T> {
  const stored = JSON.parse(localStorage.getItem('ceh.pending') || 'null')
  if (stored && (stored.path !== path || JSON.stringify(stored.body) !== JSON.stringify(body)))
    throw new ApiError('Сначала восстановите ответ предыдущего действия.', 409)
  localStorage.setItem('ceh.pending', JSON.stringify({ path, body, at: Date.now() }))
  let r: any
  try {
    r = await api(path, { method: 'POST', body: JSON.stringify(body) })
    localStorage.removeItem('ceh.pending')
  } catch (e: any) {
    if (e.status >= 400 && e.status < 500 && ![401, 403].includes(e.status)) localStorage.removeItem('ceh.pending')
    throw e
  }
  for (let i = 0; r.pending && i < 120; i++) {
    await new Promise(x => setTimeout(x, 1500))
    r = await api(requests + body.request_key)
  }
  if (r.pending) throw new ApiError('Сервер ещё не ответил на заявку. Обновите страницу через минуту — заявка не потеряется.', 0)
  return r
}

export const newKey = () => crypto.randomUUID()
