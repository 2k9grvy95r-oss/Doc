const TOKEN_KEY = 'docapp-token'

export type User = {
  id: number
  email: string
  name: string
  is_admin: boolean
  is_active: boolean
  auth_source: 'local' | 'ad'
  username: string
}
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

// ---- Regelgevingen ----
export type Severity = 'kritiek' | 'hoog' | 'beperkt'
export type Requirement = {
  id: number
  code: string
  title: string
  text: string
  citation: string
  ai_severity: Severity
  severity: Severity
  severity_note: string
}
export type Regulation = {
  id: number
  name: string
  reference: string
  applies_from: string | null
  transition_end: string | null
  state: string
  filename: string
  status: string
  error: string
  archived: boolean
  uploaded_by: string
  created_at: string
  requirement_count: number
}
export type RegulationDetail = Regulation & { requirements: Requirement[] }

export const listRegulations = (archived = false) => request<Regulation[]>(`/api/regulations?archived=${archived}`)
export const getRegulation = (id: number) => request<RegulationDetail>(`/api/regulations/${id}`)
export function uploadRegulation(name: string, file: File, appliesFrom: string, transitionEnd: string) {
  const body = new FormData()
  body.append('name', name)
  body.append('file', file)
  if (appliesFrom) body.append('applies_from', appliesFrom)
  if (transitionEnd) body.append('transition_end', transitionEnd)
  return request<Regulation>('/api/regulations', { method: 'POST', body })
}
const json = (method: string, data: unknown): RequestInit => ({
  method,
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify(data),
})
export const updateRegulation = (id: number, data: Partial<Regulation>) =>
  request<RegulationDetail>(`/api/regulations/${id}`, json('PATCH', data))
export const reextractRegulation = (id: number) => request<Regulation>(`/api/regulations/${id}/extract`, { method: 'POST' })
export const updateRequirement = (id: number, severity: Severity, severity_note: string) =>
  request<Requirement>(`/api/requirements/${id}`, json('PATCH', { severity, severity_note }))
export const regulationManualPrompt = (id: number) => request<{ prompt: string }>(`/api/regulations/${id}/manual-prompt`)
export const regulationManualResult = (id: number, text: string) =>
  request<RegulationDetail>(`/api/regulations/${id}/manual-result`, json('POST', { text }))
export const documentManualPrompt = (id: number) => request<{ prompt: string }>(`/api/documents/${id}/manual-prompt`)
export const documentManualResult = (id: number, text: string) =>
  request<DocDetail>(`/api/documents/${id}/manual-result`, json('POST', { text }))
export const downloadDocFile = (docId: number, f: FileInfo) => download(`/api/documents/${docId}/files/${f.id}`, f.filename)
export const downloadRegulationFile = (r: Regulation) => download(`/api/regulations/${r.id}/download`, r.filename)
export const openRegulationFile = (r: Regulation) => openInTab(`/api/regulations/${r.id}/download`)

// ---- Dossiers en leveranciers-DoC's ----
export type FileInfo = { id: number; filename: string; media_type: string }
export type DocInfo = {
  id: number
  version: number
  current: boolean
  uploaded_by: string
  created_at: string
  status: string
  error: string
  analyzed_at: string | null
  files: FileInfo[]
}
export type Summary = {
  checks: Record<'voldaan' | 'voorwaardelijk' | 'niet_voldaan' | 'niet_van_toepassing', number>
  open_questions: number
  missing_fields: string[]
  ready: boolean
}
export type Question = { id: number; topic: string; question: string; options: string[]; answer: string; answered_by: string }
export type FieldValue = {
  key: string
  value_en: string
  value_nl: string
  value_fr: string
  source: string
  confidence: 'zeker' | 'twijfel' | 'niet_gevonden'
}
export type Analysis = {
  supplier_name: string
  document_title: string
  document_date: string
  products: string
  fields: FieldValue[]
  legal_references: { reference: string; description_nl: string; description_fr: string; description_en: string; source: string }[]
  checks: { requirement_id: number; status: string; explanation: string; source: string }[]
  questions: unknown[]
}
export type DocDetail = DocInfo & {
  dossier_id: number
  analysis: Analysis | null
  overrides: Record<string, Partial<Record<Language, string>>>
  questions: Question[]
  summary: Summary
  field_help: Record<string, string>
  requirements: Record<number, string>
}
export type Dossier = {
  id: number
  supplier_name: string
  supplier_num: string
  name: string
  archived: boolean
  created_at: string
  item_count: number
  latest: DocInfo | null
  summary: Summary | null
}
export type DossierDetail = Dossier & { items: { item_num: string; description: string }[]; documents: DocInfo[] }

export const listDossiers = (archived = false) => request<Dossier[]>(`/api/dossiers?archived=${archived}`)
export const getDossier = (id: number) => request<DossierDetail>(`/api/dossiers/${id}`)
export const createDossier = (supplier_name: string, supplier_num: string, name: string) =>
  request<DossierDetail>('/api/dossiers', json('POST', { supplier_name, supplier_num, name }))
export type SupplierSummary = { supplier_num: string; name: string; blocked: boolean }
export type SupplierItem = {
  item_num: string
  description: string
  supplier_item_num: string
  supplier_description: string
  groups: string[]
  dossiers: string[]
}
export const searchSuppliers = (q: string) => request<SupplierSummary[]>(`/api/suppliers?q=${encodeURIComponent(q)}`)
export const supplierItems = (dossierId: number) => request<SupplierItem[]>(`/api/dossiers/${dossierId}/supplier-items`)
export const setItems = (dossierId: number, item_nums: string[]) =>
  request<DossierDetail>(`/api/dossiers/${dossierId}/items`, json('PUT', { item_nums }))
export const updateDossier = (id: number, data: Partial<Dossier>) =>
  request<DossierDetail>(`/api/dossiers/${id}`, json('PATCH', data))
export const addItem = (id: number, item_num: string) =>
  request<DossierDetail>(`/api/dossiers/${id}/items`, json('POST', { item_num }))
export const removeItem = (id: number, itemNum: string) =>
  request<DossierDetail>(`/api/dossiers/${id}/items/${encodeURIComponent(itemNum)}`, { method: 'DELETE' })
export function uploadDocuments(id: number, files: File[]) {
  const body = new FormData()
  files.forEach((f) => body.append('files', f))
  return request<DocDetail>(`/api/dossiers/${id}/documents`, { method: 'POST', body })
}
export const getDocument = (id: number) => request<DocDetail>(`/api/documents/${id}`)
export const reanalyze = (id: number) => request<DocDetail>(`/api/documents/${id}/analyze`, { method: 'POST' })
export const answerQuestion = (id: number, answer: string) =>
  request<Question>(`/api/questions/${id}/answer`, json('POST', { answer }))
export const editField = (docId: number, key: string, lang: Language, value: string) =>
  request<DocDetail>(`/api/documents/${docId}/fields`, json('PATCH', { key, lang, value }))
export async function fileUrl(docId: number, fileId: number): Promise<string> {
  const res = await send(`/api/documents/${docId}/files/${fileId}`)
  return URL.createObjectURL(await res.blob())
}
export const downloadDoc = (itemNum: string, lang: Language, docId: number) =>
  download(
    `/api/articles/${encodeURIComponent(itemNum)}/productfiche?lang=${lang}&doc_id=${docId}`,
    `DoC ${itemNum} ${lang.toUpperCase()}.docx`,
  )

async function openInTab(path: string) {
  const res = await send(path)
  window.open(URL.createObjectURL(await res.blob()), '_blank')
}

// ---- Gebruikers ----
export const authConfig = () => request<{ ad: boolean; domain: string }>('/api/auth/config')
export const listUsers = () => request<User[]>('/api/users')
export const updateUser = (id: number, data: { is_admin?: boolean; is_active?: boolean }) =>
  request<User>(`/api/users/${id}`, json('PATCH', data))
export const createUser = (email: string, name: string, password: string) =>
  request<User>('/api/users', json('POST', { email, name, password }))
