/** API van het leveranciersportaal. Eigen aanmelding, los van het interne ACE Portaal. */
const TOKEN_KEY = 'ace-leverancier-token'

export type Me = { email: string; name: string; supplier_num: string; supplier_name: string; must_change_password: boolean }
export type OrderLine = {
  line: number | null
  item_num: string
  description: string
  quantity: number | null
  delivered: number | null
  unit: string
  delivery_date: string | null
}
export type Order = { po_num: string; po_date: string | null; delivery_date: string | null; lines: OrderLine[]; booked_in: string[] }
export type Day = { day: string; closed: string | null }
export type Slot = { start: string; available: boolean; too_soon: boolean; reason: string; gate: string; free_pallets: number; free_containers: number }
export type SlotOffer = { day: string; closed: string | null; slots: Slot[] }
export type Delivery = {
  id: number
  reference: string
  day: string
  start: string
  gate: string
  pallets: number
  containers: number
  carrier: string
  plate: string
  remark: string
  po_nums: string[]
  status: 'gepland' | 'aangekomen' | 'gelost' | 'no_show' | 'geannuleerd'
}
export type Booking = {
  day: string
  start: string
  pallets: number
  containers: number
  po_nums: string[]
  carrier: string
  plate: string
  remark: string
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

const json = (method: string, data: unknown): RequestInit => ({
  method,
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify(data),
})

export async function login(email: string, password: string): Promise<void> {
  const body = new URLSearchParams({ username: email, password })
  const { access_token } = await request<{ access_token: string }>('/api/leverancier/login', { method: 'POST', body })
  sessionStorage.setItem(TOKEN_KEY, access_token)
}
export const me = () => request<Me>('/api/leverancier/me')
export const changePassword = (current: string, next: string) =>
  request<Me>('/api/leverancier/wachtwoord', json('POST', { current, new: next }))
export const orders = () => request<Order[]>('/api/leverancier/bestelbonnen')
export const days = () => request<Day[]>('/api/leverancier/dagen')
export const slots = (day: string, pallets: number, containers: number) =>
  request<SlotOffer>(`/api/leverancier/slots?day=${day}&pallets=${pallets}&containers=${containers}`)
export const deliveries = () => request<Delivery[]>('/api/leverancier/leveringen')
export const book = (b: Booking) => request<Delivery>('/api/leverancier/leveringen', json('POST', b))
export const cancel = (id: number) => request<Delivery>(`/api/leverancier/leveringen/${id}/annuleren`, { method: 'POST' })
