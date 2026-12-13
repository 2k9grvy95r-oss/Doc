// API van de gsm-app voor de vertegenwoordigers. Zelfde aanmelding (token) als het portaal.
import { clearToken, getToken } from "../api";

const TOKEN_KEY = "docapp-token";
export const setToken = (t: string) => sessionStorage.setItem(TOKEN_KEY, t);
export { clearToken, getToken };

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function send(path: string, init: RequestInit = {}): Promise<Response> {
  const headers = new Headers(init.headers);
  const token = getToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const res = await fetch(path, { ...init, headers });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      if (typeof body.detail === "string") detail = body.detail;
    } catch {
      /* geen JSON */
    }
    if (res.status === 401) clearToken();
    throw new ApiError(res.status, detail);
  }
  return res;
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const res = await send(path, init);
  return (res.status === 204 ? undefined : await res.json()) as T;
}

const json = (method: string, body: unknown): RequestInit => ({
  method,
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

/** Een bestand (foto, document) ophalen met aanmelding en als blob-adres teruggeven. */
export async function blobUrl(path: string): Promise<string> {
  return URL.createObjectURL(await (await send(path)).blob());
}

export type Me = {
  id: number;
  name: string;
  is_admin: boolean;
  sales_rep: string;
  rep_name: string;
  sees_all: boolean;
  linked: boolean;
};
export type Customer = {
  customer_num: string;
  name: string;
  sales_rep: string;
  city: string;
  last_order_date: string | null;
  blocked: boolean;
  quiet?: boolean;
  days_since_order?: number | null;
  turnover_ytd?: number;
  turnover_last_ytd?: number;
};
export type Action = {
  id: number;
  title: string;
  customer_num: string;
  customer_name: string;
  assignee_id: number;
  assignee: string;
  created_by_id: number;
  created_by: string;
  due_date: string | null;
  status: "open" | "bezig" | "klaar";
  seen: boolean;
  late: boolean;
  report_id: number | null;
};
export type Today = {
  today: string;
  linked: boolean;
  tiles: {
    turnover_ytd: number;
    turnover_last_ytd: number;
    turnover_change: number | null;
    open_quotes: number;
    old_quotes: number;
    open_actions: number;
    late_actions: number;
    quiet_customers: number;
    customers: number;
  };
  actions: Action[];
  customers: Customer[];
};
export type Contact = {
  name: string;
  function: string;
  phone: string;
  mobile: string;
  email: string;
};
export type Report = {
  id: number;
  customer_num: string;
  customer_name: string;
  visit_date: string;
  contact: string;
  note: string;
  author: string;
  author_id: number;
  photos: { id: number; filename: string; size: number }[];
  actions: Action[];
};
export type Card = {
  customer: Customer & {
    street?: string;
    zip_code?: string;
    country?: string;
    phone?: string;
    email?: string;
    vat_num?: string;
    contacts?: Contact[];
  };
  turnover: { ytd: number; last_ytd: number; last_year: number };
  top_items: {
    item_num: string;
    description: string;
    amount: number;
    amount_last_year: number;
    quantity: number;
    unit: string;
    last_price: number | null;
    price_unit: string;
    last_date: string | null;
    share: number | null;
  }[];
  prices: {
    item_num: string;
    description: string;
    price: number | null;
    percent: number | null;
    unit: string;
    currency: string;
    from_qty: number | null;
    valid_till: string | null;
  }[];
  orders: {
    order_num: string;
    order_date: string | null;
    delivery_date: string | null;
    status: string;
    is_open: boolean;
    amount: number | null;
    reference: string;
    lines: number;
  }[];
  quotes: {
    quote_num: string;
    version: number | null;
    quote_date: string | null;
    expire_date: string | null;
    amount: number | null;
    reference: string;
    is_open: boolean;
    description: string;
    order_num: string;
  }[];
  visits: Report[];
  documents: {
    id: number;
    title: string;
    doc_type: string;
    filename: string;
    media_type: string;
    items: string[];
  }[];
};
export type Figures = {
  year: number;
  months: { month: number; this_year: number; last_year: number }[];
  turnover_ytd: number;
  turnover_last_ytd: number;
  customers: {
    customer_num: string;
    name: string;
    city: string;
    ytd: number;
    last_ytd: number;
  }[];
};
export type ActionIn = {
  title: string;
  assignee_id: number;
  due_date: string | null;
};

export const msConfig = () =>
  request<{ enabled: boolean }>("/api/auth/microsoft/config");
export const windowsConfig = () =>
  request<{ ad: boolean; domain: string }>("/api/auth/config");
export async function windowsLogin(username: string, password: string) {
  const body = new URLSearchParams({ username, password });
  const { access_token } = await request<{ access_token: string }>(
    "/api/auth/login",
    { method: "POST", body },
  );
  setToken(access_token);
}
const BASE = "/api/vertegenwoordigers";
export const me = () => request<Me>(`${BASE}/ik`);
export const today = () => request<Today>(`${BASE}/vandaag`);
export const customers = (q = "") =>
  request<Customer[]>(`${BASE}/klanten?q=${encodeURIComponent(q)}`);
export const card = (num: string) =>
  request<Card>(`${BASE}/klanten/${encodeURIComponent(num)}`);
export const figures = () => request<Figures>(`${BASE}/cijfers`);
export const colleagues = () =>
  request<{ id: number; name: string }[]>(`${BASE}/collegas`);
export const createReport = (data: {
  customer_num: string;
  visit_date: string;
  contact: string;
  note: string;
  actions: ActionIn[];
}) => request<Report>(`${BASE}/verslagen`, json("POST", data));
export function uploadPhotos(reportId: number, files: File[]) {
  const body = new FormData();
  files.forEach((f) => body.append("files", f));
  return request<Report>(`${BASE}/verslagen/${reportId}/fotos`, {
    method: "POST",
    body,
  });
}
export const photoUrl = (id: number) => blobUrl(`${BASE}/fotos/${id}`);
export const documentUrl = (num: string, docId: number) =>
  blobUrl(`${BASE}/klanten/${encodeURIComponent(num)}/documenten/${docId}`);
export const actions = (which: "mij" | "gegeven") =>
  request<Action[]>(`/api/acties?which=${which}`);
export const markSeen = () =>
  request<void>("/api/acties/gezien", { method: "POST" });
export const setActionStatus = (id: number, status: Action["status"]) =>
  request<Action>(`/api/acties/${id}`, json("PATCH", { status }));
