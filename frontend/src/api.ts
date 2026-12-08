const TOKEN_KEY = 'docapp-token'

export type User = { id: number; email: string; name: string; is_admin: boolean }
export type ArticleSummary = { item_num: string; description: string; description2: string; groups: string[] }
export type ArticleDetail = ArticleSummary & {
  stock_unit: string
  weight: number | null
  origin_country: string
  ean_codes: string[]
  specifications: { spec_id: string; name: string; value: string }[]
}

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

export const getToken = () => sessionStorage.getItem(TOKEN_KEY)
export const clearToken = () => sessionStorage.removeItem(TOKEN_KEY)

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers)
  const token = getToken()
  if (token) headers.set('Authorization', `Bearer ${token}`)
  const res = await fetch(path, { ...init, headers })
  if (!res.ok) {
    let detail = res.statusText
    try {
      const body = await res.json()
      if (typeof body.detail === 'string') detail = body.detail
    } catch {
      /* geen JSON */
    }
    if (res.status === 401) clearToken()
    throw new ApiError(res.status, detail)
  }
  return res.json() as Promise<T>
}

export async function login(email: string, password: string): Promise<void> {
  const body = new URLSearchParams({ username: email, password })
  const { access_token } = await request<{ access_token: string }>('/api/auth/login', { method: 'POST', body })
  sessionStorage.setItem(TOKEN_KEY, access_token)
}

export const me = () => request<User>('/api/auth/me')
export const searchArticles = (q: string) => request<ArticleSummary[]>(`/api/articles?q=${encodeURIComponent(q)}`)
export const getArticle = (itemNum: string) => request<ArticleDetail>(`/api/articles/${encodeURIComponent(itemNum)}`)
