const TOKEN_KEY = 'docapp-token'

export type User = {
  id: number
  email: string
  name: string
  is_admin: boolean
  is_active: boolean
  auth_source: 'local' | 'ad'
  username: string
  sales_rep: string
  sales_scope: 'own' | 'all'
  remote_access: boolean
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
export type TemplateSet = {
  id: number
  name: string
  is_default: boolean
  has_design: boolean
  updated_by: string
  updated_at: string
  files: Template[]
}
export type Texts = Partial<Record<Language, string>>
export type Style = {
  bold?: boolean
  italic?: boolean
  underline?: boolean
  size?: number | null
  color?: string | null
  background?: string | null
  align?: 'left' | 'center' | 'right' | 'justify' | null
  font?: string | null
}
export type DesignRow = { label: Texts; value: Texts }
export type BlockType = 'text' | 'fields' | 'specs' | 'legal' | 'image' | 'pagebreak' | 'spacer' | 'supplier'
export type Block = {
  id: string
  type: BlockType
  text?: Texts
  style?: Style
  rows?: DesignRow[]
  header?: DesignRow | null
  label_width?: number
  borders?: boolean
  label_bold?: boolean
  label_background?: string | null
  value_mode?: 'lang' | 'all'
  image?: string | null
  width_mm?: number
  slot?: string
}
export type Design = {
  font: string
  size: number
  margin_mm: number
  header_image: string | null
  header_width_mm: number
  header_align: 'left' | 'center' | 'right'
  footer: Texts
  page_numbers: boolean
  blocks: Block[]
}
export type FieldDef = { key: string; label: Record<Language, string>; per_lang?: boolean }
export type FieldGroup = { name: string; source: 'erp' | 'supplier' | 'general'; fields: FieldDef[] }
export type Sample = { values: Record<string, string>; specs: { label: string; value: string; value_all: string }[] }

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

export const listTemplates = () => request<TemplateSet[]>('/api/templates')
export const createTemplate = (name: string, copy_from: number | null) =>
  request<TemplateSet>('/api/templates', json('POST', { name, copy_from }))
export const updateTemplate = (id: number, data: { name?: string; is_default?: boolean }) =>
  request<TemplateSet>(`/api/templates/${id}`, json('PATCH', data))
export const deleteTemplate = (id: number) => send(`/api/templates/${id}`, { method: 'DELETE' })
export function uploadTemplate(setId: number, language: Language, file: File) {
  const body = new FormData()
  body.append('language', language)
  body.append('file', file)
  return request<TemplateSet>(`/api/templates/${setId}/files`, { method: 'POST', body })
}
export const downloadTemplate = (t: Template) => download(`/api/templates/files/${t.id}/download`, t.filename)
export const getDesign = (id: number) => request<Design>(`/api/templates/${id}/design`)
export const saveDesign = (id: number, design: Design) => request<Design>(`/api/templates/${id}/design`, json('PUT', design))
export const publishDesign = (id: number) => request<TemplateSet>(`/api/templates/${id}/publish`, { method: 'POST' })
export const downloadDesign = (id: number, lang: Language, name: string) =>
  download(`/api/templates/${id}/design/docx?lang=${lang}`, `${name} - ${lang.toUpperCase()}.docx`)
export const fieldCatalog = () => request<FieldGroup[]>('/api/templates/fields')
export const sampleValues = (itemNum: string, lang: Language) =>
  request<Sample>(`/api/templates/sample?item_num=${encodeURIComponent(itemNum)}&lang=${lang}`)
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
export type Question = { id: number; topic: string; question: string; options: string[]; answer: string; answered_by: string; has_location: boolean }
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
export type SupplierBlock = {
  id: number
  file_id: number
  page: number
  x: number
  y: number
  w: number
  h: number
  slot: string
  key: string
  mode: 'text' | 'image'
  original: string
  text_nl: string
  text_fr: string
  text_en: string
  has_image: boolean
  doubt: string
  created_by: string
}
export type DocDetail = DocInfo & {
  dossier_id: number
  analysis: Analysis | null
  overrides: Record<string, Partial<Record<Language, string>>>
  questions: Question[]
  summary: Summary
  field_help: Record<string, string>
  requirements: Record<number, string>
  blocks: SupplierBlock[]
  previous_blocks: number
}
export type Dossier = {
  id: number
  supplier_name: string
  supplier_num: string
  name: string
  archived: boolean
  template_set_id: number | null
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
export const filePages = (docId: number, fileId: number) =>
  request<{ pages: number }>(`/api/documents/${docId}/files/${fileId}/pages`)
export async function pageUrl(docId: number, fileId: number, page: number): Promise<string> {
  const res = await send(`/api/documents/${docId}/files/${fileId}/pages/${page}`)
  return URL.createObjectURL(await res.blob())
}
export type BlockBox = { file_id: number; page: number; x: number; y: number; w: number; h: number }
export const createBlock = (docId: number, box: BlockBox, slot: string, mode: 'text' | 'image') =>
  request<DocDetail>(`/api/documents/${docId}/blocks`, json('POST', { ...box, slot, mode }))
export const updateBlock = (id: number, data: Partial<Pick<SupplierBlock, 'slot' | 'mode' | 'text_nl' | 'text_fr' | 'text_en'>>) =>
  request<DocDetail>(`/api/blocks/${id}`, json('PATCH', data))
export const deleteBlock = (id: number) => request<DocDetail>(`/api/blocks/${id}`, { method: 'DELETE' })
export async function blockImageUrl(id: number): Promise<string> {
  const res = await send(`/api/blocks/${id}/image`)
  return URL.createObjectURL(await res.blob())
}
export const translateBlock = (id: number) => request<DocDetail>(`/api/blocks/${id}/translate`, { method: 'POST' })
export const blockManualPrompt = (id: number) => request<{ prompt: string }>(`/api/blocks/${id}/manual-prompt`)
export const blockManualResult = (id: number, text: string) =>
  request<DocDetail>(`/api/blocks/${id}/manual-result`, json('POST', { text }))
export const copyPreviousBlocks = (docId: number) => request<DocDetail>(`/api/documents/${docId}/blocks/copy-previous`, { method: 'POST' })
export type Location = { file_id: number | null; page: number; boxes: { x: number; y: number; w: number; h: number }[] }
export const questionLocation = (id: number) => request<Location>(`/api/questions/${id}/location`)
export const blockSlots = () => request<string[]>('/api/block-slots')
export const downloadDoc = (itemNum: string, lang: Language, docId: number, templateId: number | null) =>
  download(
    `/api/articles/${encodeURIComponent(itemNum)}/productfiche?lang=${lang}&doc_id=${docId}` +
      (templateId ? `&template_id=${templateId}` : ''),
    `DoC ${itemNum} ${lang.toUpperCase()}.docx`,
  )

async function openInTab(path: string) {
  const res = await send(path)
  window.open(URL.createObjectURL(await res.blob()), '_blank')
}

// ---- Gebruikers ----
export const authConfig = () => request<{ ad: boolean; domain: string }>('/api/auth/config')
export const listUsers = () => request<User[]>('/api/users')
export type UserUpdate = { is_admin?: boolean; is_active?: boolean; sales_rep?: string; sales_scope?: 'own' | 'all'; remote_access?: boolean }
export const salesReps = () => request<{ rep_num: string; name: string; customers: number }[]>('/api/vertegenwoordigers/lijst')
export type FollowUp = {
  id: number
  title: string
  customer_num: string
  customer_name: string
  assignee_id: number
  assignee: string
  created_by_id: number
  created_by: string
  due_date: string | null
  status: 'open' | 'bezig' | 'klaar'
  seen: boolean
  late: boolean
  report_id: number | null
  done_at: string | null
}
export const followUps = (which: 'mij' | 'gegeven', done = false) => request<FollowUp[]>(`/api/acties?which=${which}&done=${done}`)
export const followUpCounter = () => request<{ open: number; new: number }>('/api/acties/teller')
export const markFollowUpsSeen = () => send('/api/acties/gezien', { method: 'POST' })
export const setFollowUpStatus = (id: number, status: FollowUp['status']) =>
  request<FollowUp>(`/api/acties/${id}`, { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ status }) })
export const updateUser = (id: number, data: UserUpdate) =>
  request<User>(`/api/users/${id}`, json('PATCH', data))
export const createUser = (email: string, name: string, password: string) =>
  request<User>('/api/users', json('POST', { email, name, password }))

// ---- Functies en dashboard ----
export type FeatureKey = 'dashboard' | 'zonder_doc' | 'dossiers' | 'regelgeving' | 'sjablonen' | 'archief' | 'facturen' | `afd_${string}`
export type Features = Record<FeatureKey, boolean>
export const myFeatures = () => request<Features>('/api/features/me')
export type FeatureMatrix = {
  features: { key: FeatureKey; name: string; tile?: boolean }[]
  departments: { key: FeatureKey; name: string; department: string }[]
  groups: { group: string; label: string; values: Features }[]
  known_groups: string[]
  users: {
    id: number
    name: string
    is_admin: boolean
    active: boolean
    groups: string[]
    own: Partial<Features>
    inherited: Features
  }[]
}
export const featureMatrix = () => request<FeatureMatrix>('/api/features/matrix')
export const setGroupFeature = (group: string, feature: FeatureKey, enabled: boolean) =>
  request<{ ok: boolean }>('/api/features/group', json('PUT', { group, feature, enabled }))
export const removeFeatureGroup = (group: string) =>
  request<{ ok: boolean }>(`/api/features/group/${encodeURIComponent(group)}`, { method: 'DELETE' })
export const setUserFeature = (user_id: number, feature: FeatureKey, enabled: boolean | null) =>
  request<{ ok: boolean }>('/api/features/user', json('PUT', { user_id, feature, enabled }))

export type GroupCount = { code: string; name: string; total: number; without: number }
export type DashboardTiles = {
  zonder_doc?: { total: number; without: number; groups: GroupCount[]; loaded_at: string } | { error: string }
  vragen?: { open: number; dossiers: number }
  regelgeving?: { in_overgang: number; namen: string[] }
}
export const getDashboard = (refresh = false) => request<DashboardTiles>(`/api/dashboard?refresh=${refresh}`)
export const itemsWithoutDoc = (group: string) =>
  request<{ group: string; name: string; total: number; items: { item_num: string; description: string }[] }>(
    `/api/dashboard/zonder-doc?group=${encodeURIComponent(group)}&limit=5000`,
  )

// ---- Documentenarchief ----
export type ArchiveMeta = { doc_types: Record<string, string>; departments: Record<string, string>; link_kinds: Record<string, string> }
export type ArchiveLink = { kind: string; key: string; label: string }
export type ArchiveVersion = {
  id: number
  version: number
  filename: string
  media_type: string
  size: number
  uploaded_by: string
  created_at: string
  has_text: boolean
}
export type ArchiveDoc = {
  id: number
  title: string
  doc_type: string
  department: string
  note: string
  source_path: string
  retention_until: string | null
  created_by: string
  created_at: string
  updated_at: string
  links: ArchiveLink[]
  latest: ArchiveVersion
}
export type ArchiveDetail = ArchiveDoc & {
  versions: ArchiveVersion[]
  log: { user: string; action: string; detail: string; at: string }[]
}
export type ArchiveFilter = { q?: string; doc_type?: string; department?: string; kind?: string; key?: string; offset?: number }
export const archiveMeta = () => request<ArchiveMeta>('/api/archive/meta')
export function searchArchive(f: ArchiveFilter) {
  const params = new URLSearchParams()
  Object.entries(f).forEach(([k, v]) => v !== undefined && v !== '' && params.set(k, String(v)))
  return request<{ total: number; items: ArchiveDoc[] }>(`/api/archive/docs?${params}`)
}
export function uploadArchive(files: File[], doc_type: string, department: string, links: ArchiveLink[], linkFromName = '', nameKeys: Record<string, string> = {}) {
  const body = new FormData()
  files.forEach((f) => body.append('files', f))
  body.append('doc_type', doc_type)
  body.append('department', department)
  body.append('links', JSON.stringify(links))
  body.append('link_from_name', linkFromName)
  body.append('name_keys', JSON.stringify(nameKeys))
  return request<ArchiveDoc[]>('/api/archive/docs', { method: 'POST', body })
}
export const getArchiveDoc = (id: number) => request<ArchiveDetail>(`/api/archive/docs/${id}`)
export const updateArchiveDoc = (id: number, data: Partial<Pick<ArchiveDoc, 'title' | 'doc_type' | 'department' | 'note' | 'retention_until'>>) =>
  request<ArchiveDetail>(`/api/archive/docs/${id}`, json('PATCH', data))
export const setArchiveLinks = (id: number, links: ArchiveLink[]) =>
  request<ArchiveDetail>(`/api/archive/docs/${id}/links`, json('PUT', links))
export function newArchiveVersion(id: number, file: File) {
  const body = new FormData()
  body.append('file', file)
  return request<ArchiveDetail>(`/api/archive/docs/${id}/versions`, { method: 'POST', body })
}
export const deleteArchiveDoc = (id: number) => send(`/api/archive/docs/${id}`, { method: 'DELETE' })
export async function archiveFileUrl(docId: number, versionId: number): Promise<string> {
  const res = await send(`/api/archive/docs/${docId}/versions/${versionId}/file?inline=true`)
  return URL.createObjectURL(await res.blob())
}
export const downloadArchiveFile = (docId: number, v: ArchiveVersion) =>
  download(`/api/archive/docs/${docId}/versions/${v.id}/file`, v.filename)

export type ProductionOrder = {
  order_num: string
  item_num: string
  description: string
  status: string
  order_date: string | null
  plan_date: string | null
  plan_week: number | null
  shift: string
  finish_date: string | null
  plan_qty: number | null
  done_qty: number | null
  unit: string
  customer_order: string
  group: string
  done: boolean
  late: boolean
}
export type ProductionDashboard = {
  today: string
  tiles: { late: number; today: number; this_week: number; finished_today: number }
  statuses: Record<string, number>
  orders: ProductionOrder[]
  machines: { machine: string; weeks: Record<string, { available: number; planned: number }> }[]
}
export const getProductionPlanning = (days = 14) =>
  request<ProductionDashboard>(`/api/departments/productieplanning?days=${days}`)

// ---------- Aankoop ----------

export type OpenPoLine = {
  po_num: string
  line: number | null
  po_date: string | null
  supplier_num: string
  supplier_name: string
  supplier_ref: string
  item_num: string
  description: string
  ordered: number | null
  delivered: number | null
  unit: string
  requested_date: string | null
  confirmed_date: string | null
  expected: string | null
  open_qty: number | null
  late: boolean
  slots: { day: string; start: string; status: string }[]
}
export type PurchasingDashboard = {
  today: string
  week_end: string
  tiles: { orders: number; lines: number; suppliers: number; late: number; this_week: number; next_week: number; unconfirmed: number; no_date: number }
  lines: OpenPoLine[]
}
export const getPurchasing = () => request<PurchasingDashboard>('/api/departments/aankoop')

export type ReportItem = {
  item_num: string
  description: string
  unit: string
  type: string
  stop: boolean
  qty_a: number
  qty_b: number
  change: number | null
  price_a: number | null
  price_b: number | null
  sold_a: number
  sold_b: number
  revenue_a: number
  revenue_b: number
  margin_a: number | null
  margin_b: number | null
  margin_diff: number | null
}
export type SupplierReport = {
  supplier: string
  types: string[]
  items: ReportItem[]
  totals: { qty_a: number; qty_b: number; margin_a: number | null; margin_b: number | null }
}
export const getSupplierReport = (p: { supplier: string; a_from: string; a_to: string; b_from: string; b_to: string }) =>
  request<SupplierReport>(`/api/departments/aankoop/rapport?${new URLSearchParams(p)}`)

// ---------- Planning Tunis ----------

export type PlanEntry = {
  in_production: number | null
  at_girls: number | null
  ready: number | null
  urgent: boolean
  remark: string
  latest_departure: string | null
  machine: string
  sequence: number | null
  updated_by: string
  updated_at: string | null
}
export type PlanOrder = Omit<ProductionOrder, 'description' | 'done' | 'late'> & {
  description: string
  mnf_type: string
  customer_num: string
  customer_name: string
  received_date: string | null
  delivery_date: string | null
  delivery_qty: number | null
  components: { item_num: string; quantity: number | null; unit: string }[]
  entry: PlanEntry
  machine: string
  trucks: { truck_id: number; number: string; status: string; pieces: number; departure: string | null }[]
  travelling: number
  to_make: number
  pieces_per_shift: number | null
  shifts_needed: number | null
  pieces_per_pallet: number | null
}
export type PlanOrders = {
  loaded_at: string
  tiles: { open: number; urgent: number; at_girls: number; ready: number; travelling: number }
  orders: PlanOrder[]
  trucks: { id: number; number: string; status: string }[]
}
export type PlanChange = { order_num: string; truck_id: number | null; field: string; old: string; new: string; user: string; at: string }
export const getPlanOrders = (refresh = false) => request<PlanOrders>(`/api/planning/orders${refresh ? '?refresh=true' : ''}`)
export const savePlanEntry = (orderNum: string, patch: Partial<PlanEntry>) =>
  request<PlanEntry>(`/api/planning/orders/${encodeURIComponent(orderNum)}`, json('PUT', patch))
export const getPlanHistory = (q: { order_num?: string; truck_id?: number }) =>
  request<PlanChange[]>(`/api/planning/history?${new URLSearchParams(Object.entries(q).map(([k, v]) => [k, String(v)]))}`)

export type TruckLine = {
  id?: number
  order_num: string
  item_num: string
  description: string
  pallets: number | null
  boxes_per_pallet: number | null
  box_format: string
  layers: number | null
  pieces_per_box: number | null
  weight_per_box: number | null
  pallet_ids: string
  remark: string
  boxes?: number
  pieces?: number
  weight?: number
}
export type TruckTotals = { pallets: number; boxes: number; pieces: number; weight: number }
export type Truck = {
  id: number
  number: string
  plate: string
  departure: string | null
  status: string
  remark: string
  created_by: string
  totals: TruckTotals
  lines?: TruckLine[]
}
export const listTrucks = () => request<{ statuses: string[]; trucks: Truck[] }>('/api/planning/trucks')
export const getTruck = (id: number) => request<Truck>(`/api/planning/trucks/${id}`)
export const createTruck = (t: Partial<Truck>) => request<Truck>('/api/planning/trucks', json('POST', t))
export const updateTruck = (id: number, t: Partial<Truck>) => request<Truck>(`/api/planning/trucks/${id}`, json('PATCH', t))
export const deleteTruck = (id: number) => send(`/api/planning/trucks/${id}`, { method: 'DELETE' })
export const saveTruckLines = (id: number, lines: TruckLine[]) => request<Truck>(`/api/planning/trucks/${id}/lines`, json('PUT', lines))
export const downloadTruckXlsx = (t: Truck) => download(`/api/planning/trucks/${t.id}/xlsx`, `Paklijst camion ${t.number}.xlsx`)

export type PaperRow = {
  item_num: string
  description: string
  need: number
  stock_kg: number | null
  rolls: number | null
  width_cm: number | null
  grammage: number | null
  remark: string
  updated_by: string
  updated_at: string | null
  en_route: number
  ordered: number
  to_send: number
  short: number
  orders: string[]
}
export type PaperShipment = {
  id: number
  item_num: string
  description: string
  kg: number
  carrier: string
  sent: string | null
  eta: string | null
  arrived: boolean
  created_by: string
}
export type PurchaseLine = {
  po_num: string
  line: number | null
  supplier_name: string
  item_num: string
  quantity: number | null
  delivered: number | null
  unit: string
  po_date: string | null
  delivery_date: string | null
}
export const getPaper = (refresh = false) =>
  request<{ rows: PaperRow[]; shipments: PaperShipment[]; purchases: PurchaseLine[] }>(`/api/planning/paper${refresh ? '?refresh=true' : ''}`)
export const savePaperStock = (item: string, patch: Partial<PaperRow>) =>
  request(`/api/planning/paper/${encodeURIComponent(item)}`, json('PUT', patch))
export const addShipment = (s: Partial<PaperShipment>) => request<PaperShipment>('/api/planning/paper/shipments', json('POST', s))
export const updateShipment = (id: number, s: Partial<PaperShipment>) =>
  request<PaperShipment>(`/api/planning/paper/shipments/${id}`, json('PATCH', s))
export const deleteShipment = (id: number) => send(`/api/planning/paper/shipments/${id}`, { method: 'DELETE' })

export type QueueItem = {
  order_num: string
  item_num: string
  description: string
  customer_name: string
  delivery_date: string | null
  to_make: number
  pieces_per_shift: number | null
  shifts_needed: number | null
  sequence: number | null
  urgent: boolean
  latest_departure: string | null
  machine?: string
}
export type MachineQueue = { code: string; name: string; active: boolean; queue: QueueItem[]; shifts: number }
export const getMachines = () => request<{ machines: MachineQueue[]; unassigned: QueueItem[] }>('/api/planning/machines')
export const addMachine = (code: string, name: string) => request('/api/planning/machines', json('POST', { code, name }))
export const updateMachine = (code: string, patch: { name?: string; active?: boolean }) =>
  request(`/api/planning/machines/${encodeURIComponent(code)}`, json('PATCH', patch))

export type ArticleProduction = {
  item_num: string
  machine: string
  glue1: string
  glue2: string
  bottom_glue: string
  pieces_per_shift: number | null
  pieces_per_pallet: number | null
  remark: string
  updated_by: string
  updated_at: string | null
  avg_per_shift: number | null
}
export const listArticleProduction = () => request<ArticleProduction[]>('/api/planning/articles')
export const saveArticleProduction = (item: string, patch: Partial<ArticleProduction>) =>
  request<ArticleProduction>(`/api/planning/articles/${encodeURIComponent(item)}`, json('PUT', patch))

export type ProductionRun = {
  id: number
  machine: string
  item_num: string
  order_num: string
  day: string
  quantity: number
  hours: number | null
  waste_kg: number | null
  hot_glue: string
  soft_glue: string
  bottom_glue: string
  paraffin: string
  film: string
  paper: string
  remark: string
  created_by: string
  per_shift: number | null
}
export const listRuns = (q: { machine?: string; item_num?: string } = {}) =>
  request<ProductionRun[]>(`/api/planning/runs?${new URLSearchParams(q as Record<string, string>)}`)
export const addRun = (r: Partial<ProductionRun>) => request<ProductionRun>('/api/planning/runs', json('POST', r))
export const deleteRun = (id: number) => send(`/api/planning/runs/${id}`, { method: 'DELETE' })

// ---------- Leveringsslots ----------
export type SupplierLogin = {
  id: number
  supplier_num: string
  supplier_name: string
  email: string
  name: string
  is_active: boolean
  must_change_password: boolean
  created_by: string
  created_at: string
  last_login: string | null
  password: string | null
}
export const searchErpSuppliers = (q: string) =>
  request<SupplierSummary[]>(`/api/leveringen/leveranciers?q=${encodeURIComponent(q)}`)
export const listSupplierLogins = () => request<SupplierLogin[]>('/api/leveringen/logins')
export const createSupplierLogin = (supplier_num: string, supplier_name: string, email: string, name: string) =>
  request<SupplierLogin>('/api/leveringen/logins', json('POST', { supplier_num, supplier_name, email, name }))
export const updateSupplierLogin = (id: number, data: { is_active?: boolean; name?: string; reset_password?: boolean }) =>
  request<SupplierLogin>(`/api/leveringen/logins/${id}`, json('PUT', data))

export type GateKind = 'vrachtwagen' | 'container' | 'gemengd'
export type Gate = {
  id: number
  name: string
  kind: GateKind
  max_pallets: number
  max_containers: number
  position: number
  is_active: boolean
}
export type DockConfig = {
  day_start: string
  day_end: string
  slot_minutes: number
  breaks: string
  weekdays: string
  days_ahead: number
  min_notice_hours: number
  closed_days: string
}
export type DeliveryStatus = 'gepland' | 'aangekomen' | 'gelost' | 'no_show' | 'geannuleerd'
export type Delivery = {
  id: number
  reference: string
  supplier_num: string
  supplier_name: string
  day: string
  start: string
  gate_id: number
  gate: string
  pallets: number
  containers: number
  carrier: string
  plate: string
  remark: string
  po_nums: string[]
  status: DeliveryStatus
  created_by: string
  created_at: string
  updated_by: string
  arrived_at: string | null
  unloaded_at: string | null
}
export type DayPlan = {
  day: string
  closed: string | null
  times: string[]
  gates: Gate[]
  deliveries: Delivery[]
  totals: {
    deliveries: number
    pallets: number
    containers: number
    pallet_capacity: number
    container_capacity: number
    arrived: number
    no_show: number
  }
}
export const listGates = () => request<Gate[]>('/api/leveringen/poorten')
export const createGate = (g: Omit<Gate, 'id'>) => request<Gate>('/api/leveringen/poorten', json('POST', g))
export const updateGate = (g: Gate) => request<Gate>(`/api/leveringen/poorten/${g.id}`, json('PUT', g))
export const getDockConfig = () => request<DockConfig>('/api/leveringen/instellingen')
export const saveDockConfig = (c: DockConfig) => request<DockConfig>('/api/leveringen/instellingen', json('PUT', c))
export const dayPlan = (day: string) => request<DayPlan>(`/api/leveringen/dag?day=${day}`)
export const updateDelivery = (
  id: number,
  data: Partial<Pick<Delivery, 'status' | 'day' | 'start' | 'gate_id' | 'pallets' | 'containers' | 'remark'>> & { force?: boolean },
) => request<Delivery>(`/api/leveringen/${id}`, json('PUT', data))

// ---- Aankoopfacturen goedkeuren (Boekhouding) ----
export type InvoiceStatus = 'niet_herkend' | 'te_keuren' | 'op_wacht' | 'goedgekeurd' | 'ingeboekt' | 'geweigerd'
export type InvoiceSummary = {
  id: number
  source: 'peppol' | 'pdf'
  doc_type: 'factuur' | 'creditnota'
  status: InvoiceStatus
  supplier_num: string
  supplier_name: string
  invoice_number: string
  invoice_date: string | null
  due_date: string | null
  currency: string
  total_excl: number | null
  total_incl: number | null
  po_num: string
  kind: 'goederen' | 'diensten'
  differences: number
  lines: number
  received_at: string
  remark: string
  approver: string | null
  on_behalf_of: string | null
  approved_by: string
  approved_at: string | null
  hold_by: string
  hold_at: string | null
  booking_number: string
  booked_by: string
  booked_at: string | null
  has_pdf: boolean
  pdf_name: string
  mail_from: string
  mail_subject: string
}
export type InvoiceLine = {
  id: number
  position: number
  description: string
  item_num: string
  supplier_item_num: string
  quantity: number | null
  unit: string
  unit_price: number | null
  amount: number | null
  po_num: string
  po_line: number | null
  ordered: number | null
  received: number | null
  po_price: number | null
  match: '' | 'ok' | 'verschil'
  match_note: string
  project: string
}
export type InvoiceDetail = InvoiceSummary & {
  supplier_vat: string
  total_vat: number | null
  payment_ref: string
  ai_status: '' | 'nieuw' | 'bezig' | 'handmatig' | 'klaar' | 'fout'
  ai_note: string
  archive_doc_id: number | null
  lines_detail: InvoiceLine[]
  events: { user: string; action: string; text: string; at: string }[]
  can_approve: boolean
  can_release: boolean
  can_book: boolean
  can_edit: boolean
  can_edit_project: boolean
}
export type MyInvoices = {
  tiles: { to_approve: number; with_difference: number; on_hold: number }
  replacing: string[]
  my_substitute: { name: string; date_to: string } | null
  invoices: InvoiceSummary[]
  is_booker: boolean
}
export type InvoiceOverview = {
  tiles: { to_book: number; to_book_amount: number; waiting: number; on_hold: number; unrecognised: number; no_approver: number }
  to_book: InvoiceSummary[]
  on_hold: InvoiceSummary[]
  unrecognised: InvoiceSummary[]
  waiting_per_approver: { approver: string; count: number }[]
  results: InvoiceSummary[] | null
  mailbox: { configured: boolean; last_run: string | null; last_error: string; last_result: string }
}
export type InvoiceKind = 'auto' | 'goederen' | 'diensten'
export type InvoiceSupplierSetting = {
  supplier_num: string
  supplier_name: string
  kind: InvoiceKind
  approver_id: number | null
  approver: string | null
  booker_id: number | null
  booker: string | null
}
export type Substitute = {
  id: number
  approver_id: number
  approver: string
  substitute_id: number
  substitute: string
  date_from: string
  date_to: string
  created_by: string
  active: boolean
  can_edit: boolean
}
export type InvoiceHeader = Partial<{
  supplier_num: string
  supplier_name: string
  invoice_number: string
  doc_type: 'factuur' | 'creditnota'
  invoice_date: string | null
  due_date: string | null
  total_excl: number | null
  total_vat: number | null
  total_incl: number | null
  po_num: string
}>
export type InvoiceLineIn = { description: string; item_num: string; quantity: number | null; unit_price: number | null; amount: number | null; po_line: number | null }

export const myInvoices = () => request<MyInvoices>('/api/facturen/mijn')
export const invoiceCounter = () => request<{ to_approve: number }>('/api/facturen/teller')
export const getInvoice = (id: number) => request<InvoiceDetail>(`/api/facturen/${id}`)
export const openInvoicePdf = (id: number) => openInTab(`/api/facturen/${id}/pdf`)
export const setInvoiceProject = (id: number, lineId: number, project: string) =>
  request<{ ok: boolean }>(`/api/facturen/${id}/lijnen/${lineId}`, json('PUT', { project }))
export const approveInvoice = (id: number, remark: string) => request<InvoiceDetail>(`/api/facturen/${id}/goedkeuren`, json('POST', { remark }))
export const holdInvoice = (id: number, remark: string) => request<InvoiceDetail>(`/api/facturen/${id}/op-wacht`, json('POST', { remark }))
export const releaseInvoice = (id: number) => request<InvoiceDetail>(`/api/facturen/${id}/vrijgeven`, json('POST', {}))
export const bookInvoice = (id: number, booking_number: string) =>
  request<InvoiceDetail>(`/api/facturen/${id}/inboeken`, json('POST', { booking_number }))
export const rejectInvoice = (id: number, remark: string) => request<InvoiceDetail>(`/api/facturen/${id}/weigeren`, json('POST', { remark }))
export const editInvoice = (id: number, data: InvoiceHeader) => request<InvoiceDetail>(`/api/facturen/${id}`, json('PUT', data))
export const setInvoiceLines = (id: number, lines: InvoiceLineIn[]) => request<InvoiceDetail>(`/api/facturen/${id}/lijnen`, json('PUT', lines))
export const invoiceOverview = (status = '', q = '') =>
  request<InvoiceOverview>(`/api/facturen?status=${encodeURIComponent(status)}&q=${encodeURIComponent(q)}`)
export async function uploadInvoice(file: File): Promise<InvoiceDetail> {
  const body = new FormData()
  body.append('file', file)
  return request<InvoiceDetail>('/api/facturen/opladen', { method: 'POST', body })
}
export const fetchInvoiceMailbox = () => request<{ result: string }>('/api/facturen/mailbox/ophalen', { method: 'POST' })
export const invoiceSupplierSettings = () =>
  request<{ suppliers: InvoiceSupplierSetting[]; without_setting: { supplier_num: string; supplier_name: string }[] }>(
    '/api/facturen/instellingen/leveranciers',
  )
export const saveInvoiceSupplier = (num: string, data: { supplier_name: string; kind: InvoiceKind; approver_id: number | null; booker_id: number | null }) =>
  request<{ ok: boolean }>(`/api/facturen/instellingen/leveranciers/${encodeURIComponent(num)}`, json('PUT', data))
export const deleteInvoiceSupplier = (num: string) =>
  request<{ ok: boolean }>(`/api/facturen/instellingen/leveranciers/${encodeURIComponent(num)}`, { method: 'DELETE' })
export const invoiceUsers = () => request<{ id: number; name: string }[]>('/api/facturen/instellingen/gebruikers')
export const substitutes = () => request<Substitute[]>('/api/facturen/instellingen/vervanging')
export const addSubstitute = (data: { approver_id: number; substitute_id: number; date_from: string; date_to: string }) =>
  request<{ id: number }>('/api/facturen/instellingen/vervanging', json('POST', data))
export const deleteSubstitute = (id: number) => request<{ ok: boolean }>(`/api/facturen/instellingen/vervanging/${id}`, { method: 'DELETE' })
export const invoiceErpSuppliers = (q: string) =>
  request<SupplierSummary[]>(`/api/facturen/instellingen/erp-leveranciers?q=${encodeURIComponent(q)}`)
export const downloadInvoicePdf = (inv: InvoiceSummary) => download(`/api/facturen/${inv.id}/pdf`, `${inv.invoice_number || 'factuur'}.pdf`)
export const readInvoiceWithAi = (id: number) => request<InvoiceDetail>(`/api/facturen/${id}/ai-lezen`, { method: 'POST' })
export const invoiceAiPrompt = (id: number) => request<{ prompt: string }>(`/api/facturen/${id}/ai-opdracht`)
export const invoiceAiAnswer = (id: number, text: string) => request<InvoiceDetail>(`/api/facturen/${id}/ai-antwoord`, json('POST', { text }))
export const confirmInvoice = (id: number) => request<InvoiceDetail>(`/api/facturen/${id}/bevestigen`, { method: 'POST' })
export type PoDetail = {
  po_num: string
  supplier_num: string
  supplier_name: string
  po_date: string | null
  status: string
  currency: string
  total: number | null
  supplier_ref: string
  lines: {
    line: number | null
    item_num: string
    description: string
    supplier_item_num: string
    ordered: number | null
    received: number | null
    invoiced: number | null
    unit: string
    price: number | null
    price_unit: string
  }[]
  receptions: {
    rcp_num: string
    rcp_date: string | null
    delivery_note: string
    status: string
    lines: { po_line: number | null; item_num: string; description: string; received: number | null; returned: number | null; unit: string }[]
  }[]
}
export const invoicePurchaseOrder = (id: number) => request<PoDetail>(`/api/facturen/${id}/bestelbon`)

export type FolderImport = {
  running: boolean
  folder: string
  dry_run: boolean
  started_by: string
  started_at: string | null
  finished_at: string | null
  progress: string
  new: number
  versions: number
  unchanged: number
  skipped: string[]
  unlinked: { file: string; suggestion: string | null }[]
  errors: string[]
  failed: string
}
export type SameName = { id: number; title: string; doc_type: string; version: number; links: string[] }
export const sameName = (names: string[]) => request<Record<string, SameName[]>>('/api/archive/same-name', json('POST', { names }))
export const matchNames = (kind: string, names: string[]) =>
  request<{ checked: boolean; keys: Record<string, string | null>; suggestions: Record<string, string | null> }>('/api/archive/match-names', json('POST', { kind, names }))
export const folderImportStatus = () => request<FolderImport>('/api/archive/import-folder')
export const startFolderImport = (data: { folder: string; doc_type: string; department: string; link_kind: string; link_from: string; name_keys: Record<string, string>; dry_run: boolean }) =>
  request<FolderImport>('/api/archive/import-folder', json('POST', data))

// ---------- snelzoeken ----------
export type SearchKind = 'artikel' | 'document' | 'factuur' | 'dossier'
export type SearchHit = { id: string | number; title: string; sub: string }
export type SearchResult = { groups: { kind: SearchKind; label: string; items: SearchHit[] }[]; warnings: string[] }
export const quickSearch = (q: string, signal?: AbortSignal) => request<SearchResult>(`/api/zoeken?q=${encodeURIComponent(q)}`, { signal })

// ---------- eigen dashboard ----------
export const getMyLayout = () => request<{ layout: string[] | null }>('/api/dashboard/mijn')
export const saveMyLayout = (layout: string[]) => request<{ layout: string[] }>('/api/dashboard/mijn', json('PUT', { layout }))
