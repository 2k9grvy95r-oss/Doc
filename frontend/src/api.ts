const TOKEN_KEY = 'docapp-token'

export type User = { id: number; email: string; name: string; is_admin: boolean }
export type ArticleSummary = { item_num: string; description: string; description2: string; groups: string[] }
export type ArticleDetail = ArticleSummary & {
  stock_unit: string
  weight: number | null
  origin_country: string
  ean_codes: string[]
  specifications: { spec_id: string; name: string; value: string }[]
  packaging: { unit: string; quantity: number | null; gross_weight: number | null } | null
}
export type Language = 'nl' | 'fr' | 'en'
export const LANGUAGES: Language[] = ['nl', 'fr', 'en']
export type Template = {
  id: number
  language: Language
  filename: string
  uploaded_by: string
  created_at: string
  fields: string[]
  unknown: string[]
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

async function send(path: string, init: RequestInit = {}): Promise<Response> {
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
  return res
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  return (await send(path, init)).json() as Promise<T>
}

/** Haalt een bestand op (met aanmelding) en laat de browser het opslaan. */
async function download(path: string, fallbackName: string): Promise<void> {
  const res = await send(path)
  const header = res.headers.get('Content-Disposition') ?? ''
  const match = /filename\*=UTF-8''([^;]+)/.exec(header)
  const url = URL.createObjectURL(await res.blob())
  const a = document.createElement('a')
  a.href = url
  a.download = match ? decodeURIComponent(match[1]) : fallbackName
  a.click()
  URL.revokeObjectURL(url)
}

export async function login(email: string, password: string): Promise<void> {
  const body = new URLSearchParams({ username: email, password })
  const { access_token } = await request<{ access_token: string }>('/api/auth/login', { method: 'POST', body })
  sessionStorage.setItem(TOKEN_KEY, access_token)
}

export const me = () => request<User>('/api/auth/me')
export const searchArticles = (q: string) => request<ArticleSummary[]>(`/api/articles?q=${encodeURIComponent(q)}`)
export const getArticle = (itemNum: string) => request<ArticleDetail>(`/api/articles/${encodeURIComponent(itemNum)}`)

export const listTemplates = () => request<Template[]>('/api/templates')
export function uploadTemplate(language: Language, file: File) {
  const body = new FormData()
  body.append('language', language)
  body.append('file', file)
  return request<Template>('/api/templates', { method: 'POST', body })
}
export const downloadTemplate = (t: Template) => download(`/api/templates/${t.id}/download`, t.filename)
export const downloadProductfiche = (itemNum: string, lang: Language) =>
  download(`/api/articles/${encodeURIComponent(itemNum)}/productfiche?lang=${lang}`, `DoC ${itemNum} ${lang.toUpperCase()}.docx`)
