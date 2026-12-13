import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type FormEvent,
  type ReactNode,
} from "react";
import Icon, { type IconName } from "../Icon";
import { go, usePath } from "../nav";
import * as api from "./api";

const BASE = "/vertegenwoordiger";
const eur = new Intl.NumberFormat("nl-BE", {
  style: "currency",
  currency: "EUR",
  maximumFractionDigits: 0,
});
const eur2 = new Intl.NumberFormat("nl-BE", {
  style: "currency",
  currency: "EUR",
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});
const day = (d: string | null | undefined) =>
  d
    ? new Date(d + "T00:00:00").toLocaleDateString("nl-BE", {
        day: "2-digit",
        month: "2-digit",
        year: "2-digit",
      })
    : "";
const isoToday = () => new Date().toLocaleDateString("sv-SE");
const errText = (e: unknown, fallback: string) =>
  e instanceof Error && e.message ? e.message : fallback;

function link(path: string) {
  return {
    href: BASE + path,
    onClick: (e: React.MouseEvent) => {
      if (e.ctrlKey || e.metaKey || e.shiftKey || e.button !== 0) return;
      e.preventDefault();
      go(BASE + path);
    },
  };
}

/** Token of foutmelding die "Aanmelden met Microsoft" in het adres achterlaat (#token=… of #fout=…). */
function takeFragment(): string {
  const params = new URLSearchParams(window.location.hash.slice(1));
  if (!params.has("token") && !params.has("fout")) return "";
  window.history.replaceState(
    null,
    "",
    window.location.pathname + window.location.search,
  );
  const token = params.get("token");
  if (token) api.setToken(token);
  return params.get("fout") ?? "";
}

export default function Rep() {
  const [loginError] = useState(takeFragment);
  const [me, setMe] = useState<api.Me | null>(null);
  const [checking, setChecking] = useState(!!api.getToken());
  const [error, setError] = useState("");
  const [newActions, setNewActions] = useState(0);
  const path = usePath().slice(1);
  const tab = path[0] ?? "vandaag";
  const clearNew = useCallback(() => setNewActions(0), []);

  useEffect(() => {
    if (!api.getToken()) return;
    api
      .me()
      .then(setMe)
      .catch((e) => {
        if (e instanceof api.ApiError && e.status === 403) setError(e.message);
        api.clearToken();
      })
      .finally(() => setChecking(false));
  }, []);

  useEffect(() => {
    if (!me) return;
    const load = () => fetchCounter().then(setNewActions, () => undefined);
    load();
    const t = window.setInterval(load, 5 * 60 * 1000);
    return () => window.clearInterval(t);
  }, [me, tab]);

  if (checking) return null;
  if (!me) return <Login error={loginError || error} onLogin={setMe} />;

  const logout = () => {
    api.clearToken();
    setMe(null);
    go(BASE, true);
  };
  return (
    <div className="rep">
      {tab === "vandaag" && <TodayPage me={me} onLogout={logout} />}
      {tab === "klanten" && !path[1] && <CustomersPage />}
      {tab === "klanten" && path[1] && (
        <CustomerPage key={path[1]} num={path[1]} />
      )}
      {tab === "verslag" && <ReportPage key={window.location.search} me={me} />}
      {tab === "cijfers" && <FiguresPage />}
      {tab === "acties" && <ActionsPage me={me} onSeen={clearNew} />}
      <nav className="rep-tabs" aria-label="Menu">
        <TabLink to="" icon="vandaag" label="Vandaag" on={tab === "vandaag"} />
        <TabLink
          to="/klanten"
          icon="klanten"
          label="Klanten"
          on={tab === "klanten"}
        />
        <TabLink
          to="/verslag"
          icon="verslag"
          label="Verslag"
          on={tab === "verslag"}
        />
        <TabLink
          to="/acties"
          icon="acties"
          label="Acties"
          on={tab === "acties"}
          count={newActions}
        />
        <TabLink
          to="/cijfers"
          icon="cijfers"
          label="Cijfers"
          on={tab === "cijfers"}
        />
      </nav>
    </div>
  );
}

async function fetchCounter(): Promise<number> {
  const res = await fetch("/api/acties/teller", {
    headers: { Authorization: `Bearer ${api.getToken()}` },
  });
  if (!res.ok) return 0;
  return ((await res.json()) as { new: number }).new;
}

function TabLink({
  to,
  icon,
  label,
  on,
  count = 0,
}: {
  to: string;
  icon: IconName;
  label: string;
  on: boolean;
  count?: number;
}) {
  return (
    <a
      {...link(to)}
      className={on ? "on" : ""}
      aria-current={on ? "page" : undefined}
    >
      <Icon name={icon} size={22} />
      {label}
      {count > 0 && (
        <span className="dot" aria-label={`${count} nieuw`}>
          {count}
        </span>
      )}
    </a>
  );
}

function Top({
  title,
  sub,
  back,
  children,
}: {
  title: string;
  sub?: string;
  back?: string;
  children?: ReactNode;
}) {
  return (
    <header className="rep-top">
      <span className="rep-mark" aria-hidden="true" />
      {back !== undefined && (
        <button
          className="icon"
          aria-label="Terug"
          onClick={() =>
            window.history.length > 1 ? window.history.back() : go(BASE + back)
          }
        >
          <Icon name="links" size={22} />
        </button>
      )}
      <div className="title">
        <h1>{title}</h1>
        {sub && <div className="sub">{sub}</div>}
      </div>
      {children}
    </header>
  );
}

function Login({
  error,
  onLogin,
}: {
  error: string;
  onLogin: (m: api.Me) => void;
}) {
  const [ms, setMs] = useState<boolean | null>(null);
  const [windows, setWindows] = useState<{
    ad: boolean;
    domain: string;
  } | null>(null);
  const [user, setUser] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [formError, setFormError] = useState("");
  useEffect(() => {
    api.msConfig().then(
      (c) => setMs(c.enabled),
      () => setMs(false),
    );
    api.windowsConfig().then(setWindows, () => setWindows(null)); // bestaat niet op het adres voor buiten
  }, []);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setFormError("");
    try {
      await api.windowsLogin(user, password);
      onLogin(await api.me());
    } catch (err) {
      setFormError(errText(err, "Aanmelden mislukt"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="rep">
      <div className="rep-login">
        <div className="brand">
          <span className="rep-mark" aria-hidden="true" />
          <div>
            <div style={{ fontSize: 22, fontWeight: 700 }}>ACE Portaal</div>
            <div className="muted">Vertegenwoordigers</div>
          </div>
        </div>
        <h1>Aanmelden</h1>
        {error && <p className="error">{error}</p>}
        {ms && (
          <>
            <p
              className="muted"
              style={{ margin: 0, fontSize: 15, lineHeight: 1.5 }}
            >
              Meld je aan met je ACE Office 365-account. Microsoft vraagt daarna
              de bevestiging in de Authenticator-app.
            </p>
            <a
              className="button"
              href="/api/auth/microsoft/start?app=rep"
              style={{
                minHeight: 52,
                background: "var(--acc)",
                color: "var(--surface)",
                borderColor: "var(--acc)",
                fontSize: 16,
              }}
            >
              Aanmelden met Microsoft
            </a>
          </>
        )}
        {windows && (
          <form className="stack" onSubmit={submit}>
            <p className="muted small" style={{ margin: 0 }}>
              {ms
                ? "Of, op het bedrijfsnetwerk, met je Windows-account:"
                : "Aanmelden met je Windows-account:"}
            </p>
            <label>
              Windows-gebruikersnaam of e-mailadres
              <input
                value={user}
                onChange={(e) => setUser(e.target.value)}
                autoComplete="username"
                required
              />
            </label>
            <label>
              Wachtwoord
              <input
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                autoComplete="current-password"
                required
              />
            </label>
            {formError && <p className="error">{formError}</p>}
            <button disabled={busy}>{busy ? "Bezig…" : "Aanmelden"}</button>
          </form>
        )}
        {ms === false && !windows && (
          <p className="muted">
            Aanmelden is nog niet ingesteld op de server. Vraag het aan de
            beheerder.
          </p>
        )}
        <div className="rep-note">
          Je ziet alleen de klanten waarvoor je in Adequat als vertegenwoordiger
          staat. Wat je ziet, stelt de beheerder in.
        </div>
      </div>
    </div>
  );
}

function Loading({ error }: { error: string }) {
  return error ? (
    <p className="error">{error}</p>
  ) : (
    <p className="muted">Laden…</p>
  );
}

function Tile({
  label,
  value,
  hint,
  tone,
}: {
  label: string;
  value: ReactNode;
  hint?: ReactNode;
  tone?: "warn" | "err";
}) {
  return (
    <div className="rep-tile">
      <span className="label">{label}</span>
      <span className={`value ${tone ?? ""}`}>{value}</span>
      {hint && <span className="hint">{hint}</span>}
    </div>
  );
}

function Change({ now, before }: { now: number; before: number }) {
  if (!before) return <>vorig jaar nog niets</>;
  const pct = Math.round(((now - before) / before) * 100);
  return (
    <span className={pct >= 0 ? "up" : "down"}>
      {pct >= 0 ? "+" : ""}
      {pct}% t.o.v. vorig jaar
    </span>
  );
}

function ActionRow({
  a,
  me,
  onChange,
}: {
  a: api.Action;
  me: api.Me;
  onChange: (a: api.Action) => void;
}) {
  const [busy, setBusy] = useState(false);
  const mine = a.assignee_id === me.id;
  async function toggle() {
    setBusy(true);
    try {
      onChange(
        await api.setActionStatus(
          a.id,
          a.status === "klaar" ? "open" : "klaar",
        ),
      );
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="rep-row">
      <input
        type="checkbox"
        aria-label={`${a.title} afgewerkt`}
        checked={a.status === "klaar"}
        disabled={busy}
        onChange={toggle}
        style={{ width: 22, height: 22, flex: "none" }}
      />
      <span className="main">
        {a.title}
        <div className="sub">
          {[
            a.customer_name,
            mine
              ? a.created_by_id === me.id
                ? "voor mezelf"
                : `van ${a.created_by}`
              : `voor ${a.assignee}`,
            a.due_date && `tegen ${day(a.due_date)}`,
          ]
            .filter(Boolean)
            .join(" · ")}
        </div>
      </span>
      <span className="end">
        {a.status === "klaar" ? (
          <span className="badge voldaan">klaar</span>
        ) : a.late ? (
          <span className="badge kritiek">te laat</span>
        ) : a.status === "bezig" ? (
          <span className="badge hoog">bezig</span>
        ) : (
          <span className="badge vraag">open</span>
        )}
      </span>
    </div>
  );
}

function CustomerRow({ c }: { c: api.Customer }) {
  return (
    <a className="rep-row" {...link(`/klanten/${c.customer_num}`)}>
      <span className="main">
        {c.name}
        <div className="sub">
          {[
            c.city,
            c.days_since_order != null
              ? `laatste order ${c.days_since_order === 0 ? "vandaag" : `${c.days_since_order} dagen geleden`}`
              : "nog geen order",
          ]
            .filter(Boolean)
            .join(" · ")}
        </div>
      </span>
      <span className="end">
        {c.quiet ? (
          <span className="badge kritiek">60+ dagen</span>
        ) : c.turnover_ytd != null ? (
          <span className="sub">{eur.format(c.turnover_ytd)}</span>
        ) : null}
        <Icon name="rechts" />
      </span>
    </a>
  );
}

function NotLinked() {
  return (
    <div className="rep-note">
      Je bent nog niet gekoppeld aan een vertegenwoordiger in Adequat. Vraag de
      beheerder om dat in Beheer &gt; Gebruikers in te stellen.
    </div>
  );
}

function TodayPage({ me, onLogout }: { me: api.Me; onLogout: () => void }) {
  const [data, setData] = useState<api.Today | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    api.today().then(setData, (e) => setError(errText(e, "Laden mislukt")));
  }, []);
  const first = me.name.split(/\s+/)[0];
  const t = data?.tiles;
  return (
    <>
      <Top
        title={`Dag ${first}`}
        sub={new Date().toLocaleDateString("nl-BE", {
          weekday: "long",
          day: "numeric",
          month: "long",
        })}
      >
        <button
          className="icon"
          aria-label="Afmelden"
          title="Afmelden"
          onClick={onLogout}
        >
          <Icon name="afmelden" size={22} />
        </button>
      </Top>
      <main className="rep-main">
        <CustomerSearchBox />
        {!data ? (
          <Loading error={error} />
        ) : (
          <>
            {!data.linked && <NotLinked />}
            {t && (
              <div className="rep-tiles">
                <Tile
                  label="Omzet dit jaar"
                  value={eur.format(t.turnover_ytd)}
                  hint={
                    <Change now={t.turnover_ytd} before={t.turnover_last_ytd} />
                  }
                />
                <Tile
                  label="Open offertes"
                  value={t.open_quotes}
                  hint={
                    t.old_quotes
                      ? `${t.old_quotes} ouder dan 30 dagen`
                      : "geen oude"
                  }
                  tone={t.old_quotes ? "warn" : undefined}
                />
                <Tile
                  label="Mijn open acties"
                  value={t.open_actions}
                  hint={
                    t.late_actions
                      ? `${t.late_actions} te laat`
                      : "niets te laat"
                  }
                  tone={t.late_actions ? "err" : undefined}
                />
                <Tile
                  label="Klanten zonder order"
                  value={t.quiet_customers}
                  hint={`al 60 dagen, van ${t.customers}`}
                  tone={t.quiet_customers ? "err" : undefined}
                />
              </div>
            )}
            <section className="card">
              <div className="row spread">
                <h2>Mijn acties</h2>
                <a {...link("/acties")}>Alle</a>
              </div>
              {data.actions.length === 0 && (
                <p className="muted small">Geen open acties.</p>
              )}
              {data.actions.map((a) => (
                <ActionRow
                  key={a.id}
                  a={a}
                  me={me}
                  onChange={(n) =>
                    setData({
                      ...data,
                      actions: data.actions.map((x) => (x.id === n.id ? n : x)),
                    })
                  }
                />
              ))}
            </section>
            <section className="card">
              <h2>Mijn klanten</h2>
              {data.customers.map((c) => (
                <CustomerRow key={c.customer_num} c={c} />
              ))}
              <a
                {...link("/klanten")}
                style={{ fontWeight: 600, paddingTop: 6 }}
              >
                Alle {data.tiles.customers} klanten
              </a>
            </section>
          </>
        )}
      </main>
    </>
  );
}

function CustomerSearchBox({
  value = "",
  onChange,
}: {
  value?: string;
  onChange?: (q: string) => void;
}) {
  return (
    <label className="rep-search">
      <Icon name="zoeken" />
      <input
        placeholder="Zoek klant (naam, nummer, gemeente)"
        aria-label="Zoek klant"
        value={onChange ? value : undefined}
        onFocus={onChange ? undefined : () => go(BASE + "/klanten")}
        onChange={(e) => onChange?.(e.target.value)}
        autoFocus={!!onChange}
      />
    </label>
  );
}

function CustomersPage() {
  const [all, setAll] = useState<api.Customer[] | null>(null);
  const [q, setQ] = useState("");
  const [error, setError] = useState("");
  useEffect(() => {
    api.customers().then(setAll, (e) => setError(errText(e, "Laden mislukt")));
  }, []);
  const words = q.toUpperCase().split(/\s+/).filter(Boolean);
  const shown = (all ?? []).filter((c) =>
    words.every((w) =>
      `${c.customer_num} ${c.name} ${c.city}`.toUpperCase().includes(w),
    ),
  );
  return (
    <>
      <Top title="Klanten" sub={all ? `${all.length} klanten` : undefined} />
      <main className="rep-main">
        <CustomerSearchBox value={q} onChange={setQ} />
        {!all ? (
          <Loading error={error} />
        ) : (
          <section className="card">
            {all.length === 0 && <NotLinked />}
            {shown.slice(0, 200).map((c) => (
              <CustomerRow key={c.customer_num} c={c} />
            ))}
            {all.length > 0 && shown.length === 0 && (
              <p className="muted">Geen klant gevonden.</p>
            )}
          </section>
        )}
      </main>
    </>
  );
}

function Photo({ id }: { id: number }) {
  const [src, setSrc] = useState("");
  useEffect(() => {
    let url = "";
    api.photoUrl(id).then(
      (u) => setSrc((url = u)),
      () => undefined,
    );
    return () => URL.revokeObjectURL(url);
  }, [id]);
  return src ? (
    <a href={src} target="_blank" rel="noreferrer">
      <img src={src} alt="Foto bij het bezoek" />
    </a>
  ) : (
    <span className="add" aria-hidden="true" />
  );
}

function CustomerPage({ num }: { num: string }) {
  const [data, setData] = useState<api.Card | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    api.card(num).then(setData, (e) => setError(errText(e, "Laden mislukt")));
  }, [num]);
  const c = data?.customer;
  const address = c
    ? [c.street, [c.zip_code, c.city].filter(Boolean).join(" ")]
        .filter(Boolean)
        .join(", ")
    : "";
  const phone =
    c?.phone ||
    c?.contacts?.find((x) => x.mobile || x.phone)?.mobile ||
    c?.contacts?.find((x) => x.phone)?.phone ||
    "";

  async function openDoc(id: number) {
    const w = window.open("", "_blank");
    try {
      const url = await api.documentUrl(num, id);
      if (w) w.location.href = url;
      else window.location.href = url;
    } catch (e) {
      w?.close();
      setError(errText(e, "Openen mislukt"));
    }
  }

  return (
    <>
      <Top
        title={c?.name ?? "Klant"}
        sub={
          c
            ? `Klant ${c.customer_num}${c.city ? " · " + c.city : ""}`
            : undefined
        }
        back="/klanten"
      />
      <main className="rep-main">
        {!data || !c ? (
          <Loading error={error} />
        ) : (
          <>
            {error && <p className="error">{error}</p>}
            <div className="rep-two">
              <a
                className="button"
                href={phone ? `tel:${phone.replace(/[^\d+]/g, "")}` : undefined}
                aria-disabled={!phone}
              >
                <Icon name="telefoon" /> Bellen
              </a>
              <a
                className="button"
                href={`https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(`${address} ${c.country ?? ""}`)}`}
                target="_blank"
                rel="noreferrer"
              >
                <Icon name="route" /> Route
              </a>
            </div>
            <button
              className="big"
              onClick={() =>
                go(
                  `${BASE}/verslag?klant=${encodeURIComponent(c.customer_num)}`,
                )
              }
            >
              <Icon name="verslag" /> Nieuw bezoekverslag
            </button>
            {c.blocked && (
              <div className="rep-note">
                Orders voor deze klant zijn geblokkeerd in Adequat.
              </div>
            )}
            <section className="card">
              <h2>Contact</h2>
              <div className="small">
                {address}
                {c.phone && <> · {c.phone}</>}
                {c.email && (
                  <>
                    {" "}
                    · <a href={`mailto:${c.email}`}>{c.email}</a>
                  </>
                )}
              </div>
              {(c.contacts ?? []).map((p) => (
                <div className="rep-row" key={p.name + p.email}>
                  <span className="main">
                    {p.name}
                    <div className="sub">
                      {[p.function, p.email].filter(Boolean).join(" · ")}
                    </div>
                  </span>
                  {(p.mobile || p.phone) && (
                    <a
                      className="button"
                      href={`tel:${(p.mobile || p.phone).replace(/[^\d+]/g, "")}`}
                      aria-label={`${p.name} bellen`}
                      style={{ width: 44 }}
                    >
                      <Icon name="telefoon" />
                    </a>
                  )}
                </div>
              ))}
            </section>
            <section className="card">
              <h2>Omzet</h2>
              <div className="rep-two">
                <div>
                  <div className="muted small">Dit jaar</div>
                  <div style={{ fontSize: 20, fontWeight: 700 }}>
                    {eur.format(data.turnover.ytd)}
                  </div>
                </div>
                <div>
                  <div className="muted small">Vorig jaar, zelfde periode</div>
                  <div
                    style={{
                      fontSize: 20,
                      fontWeight: 700,
                      color: "var(--muted)",
                    }}
                  >
                    {eur.format(data.turnover.last_ytd)}
                  </div>
                </div>
              </div>
              <div className="muted small">
                Heel vorig jaar: {eur.format(data.turnover.last_year)}
              </div>
              {data.top_items.length > 0 && (
                <h2 style={{ marginTop: 6 }}>Top artikels</h2>
              )}
              {data.top_items.slice(0, 6).map((x) => (
                <div className="rep-row" key={x.item_num}>
                  <span className="main">
                    {x.description || x.item_num}
                    <div className="sub">
                      {x.item_num}
                      {x.last_price != null &&
                        ` · laatst ${eur2.format(x.last_price)}${x.price_unit ? " / " + x.price_unit : ""}`}
                    </div>
                  </span>
                  <span className="end">
                    {eur.format(x.amount)}
                    {x.share != null && <div className="sub">{x.share}%</div>}
                  </span>
                </div>
              ))}
            </section>
            <section className="card">
              <h2>Klantprijzen</h2>
              {data.prices.length === 0 && (
                <p className="muted small">
                  Geen prijsafspraken in Adequat. Hierboven staat de laatst
                  gefactureerde prijs per artikel.
                </p>
              )}
              {data.prices.map((p, i) => (
                <div className="rep-row" key={i}>
                  <span className="main">
                    {p.description || p.item_num || "Alle artikels"}
                    <div className="sub">
                      {[
                        p.item_num,
                        p.unit && `per ${p.unit}`,
                        p.from_qty && `vanaf ${p.from_qty}`,
                      ]
                        .filter(Boolean)
                        .join(" · ")}
                    </div>
                  </span>
                  <span className="end">
                    {p.price != null
                      ? eur2.format(p.price)
                      : p.percent != null
                        ? `${p.percent}%`
                        : ""}
                    {p.valid_till && (
                      <div className="sub">tot {day(p.valid_till)}</div>
                    )}
                  </span>
                </div>
              ))}
            </section>
            <section className="card">
              <h2>Orders</h2>
              {data.orders.length === 0 && (
                <p className="muted small">Geen recente orders.</p>
              )}
              {data.orders.map((o) => (
                <div className="rep-row" key={o.order_num}>
                  <span className="main">
                    {o.order_num}
                    {o.lines ? ` · ${o.lines} lijnen` : ""}
                    <div className="sub">
                      {[
                        o.order_date && `besteld ${day(o.order_date)}`,
                        o.delivery_date && `levering ${day(o.delivery_date)}`,
                        o.reference,
                      ]
                        .filter(Boolean)
                        .join(" · ")}
                    </div>
                  </span>
                  <span className="end">
                    {o.is_open ? (
                      <span className="badge hoog">open</span>
                    ) : (
                      <span className="badge voldaan">afgewerkt</span>
                    )}
                    {o.amount != null && (
                      <div className="sub">{eur.format(o.amount)}</div>
                    )}
                  </span>
                </div>
              ))}
            </section>
            <section className="card">
              <h2>Offertes</h2>
              {data.quotes.length === 0 && (
                <p className="muted small">Geen offertes het voorbije jaar.</p>
              )}
              {data.quotes.map((q) => (
                <div className="rep-row" key={q.quote_num}>
                  <span className="main">
                    {q.quote_num}
                    {q.description && ` · ${q.description}`}
                    <div className="sub">
                      {[
                        q.quote_date && `van ${day(q.quote_date)}`,
                        q.expire_date && `geldig tot ${day(q.expire_date)}`,
                        q.order_num && `order ${q.order_num}`,
                      ]
                        .filter(Boolean)
                        .join(" · ")}
                    </div>
                  </span>
                  <span className="end">
                    {q.is_open ? (
                      <span className="badge hoog">open</span>
                    ) : (
                      <span className="badge">
                        {q.order_num ? "besteld" : "afgesloten"}
                      </span>
                    )}
                    {q.amount != null && (
                      <div className="sub">{eur.format(q.amount)}</div>
                    )}
                  </span>
                </div>
              ))}
            </section>
            <section className="card">
              <h2>Vorige bezoeken</h2>
              {data.visits.length === 0 && (
                <p className="muted small">Nog geen bezoekverslagen.</p>
              )}
              {data.visits.map((v) => (
                <div className="rep-box" key={v.id}>
                  <div className="row spread">
                    <strong>{day(v.visit_date)}</strong>
                    <span className="muted small">
                      {v.author}
                      {v.contact && ` · met ${v.contact}`}
                    </span>
                  </div>
                  {v.note && (
                    <div style={{ whiteSpace: "pre-wrap" }}>{v.note}</div>
                  )}
                  {v.photos.length > 0 && (
                    <div className="rep-photos">
                      {v.photos.map((p) => (
                        <Photo key={p.id} id={p.id} />
                      ))}
                    </div>
                  )}
                  {v.actions.map((a) => (
                    <div className="small muted" key={a.id}>
                      {a.status === "klaar" ? "✓" : "○"} {a.title} ·{" "}
                      {a.assignee}
                      {a.due_date && ` · tegen ${day(a.due_date)}`}
                    </div>
                  ))}
                </div>
              ))}
            </section>
            <section className="card">
              <h2>Documenten</h2>
              {data.documents.length === 0 && (
                <p className="muted small">
                  Geen documenten in het archief voor deze klant of zijn
                  artikels.
                </p>
              )}
              {data.documents.map((d) => (
                <button
                  className="rep-row"
                  key={d.id}
                  onClick={() => openDoc(d.id)}
                >
                  <Icon name="document" />
                  <span className="main">
                    {d.title}
                    <div className="sub">
                      {[d.items.join(", "), d.filename]
                        .filter(Boolean)
                        .join(" · ")}
                    </div>
                  </span>
                  <span className="end sub">
                    {d.doc_type === "doc"
                      ? "DoC"
                      : d.doc_type.replace("_", " ")}
                  </span>
                </button>
              ))}
            </section>
          </>
        )}
      </main>
    </>
  );
}

type SpeechResultEvent = {
  resultIndex: number;
  results: ArrayLike<{ isFinal: boolean; 0: { transcript: string } }>;
};
type Recognizer = {
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  onresult: (e: SpeechResultEvent) => void;
  onend: () => void;
  onerror: () => void;
  start: () => void;
  stop: () => void;
};
const SpeechRecognition =
  (
    window as unknown as {
      SpeechRecognition?: new () => Recognizer;
      webkitSpeechRecognition?: new () => Recognizer;
    }
  ).SpeechRecognition ??
  (window as unknown as { webkitSpeechRecognition?: new () => Recognizer })
    .webkitSpeechRecognition;

/** Foto verkleinen tot max. 1600 px (JPEG), zodat opladen over 4G snel gaat. */
async function shrink(file: File): Promise<File> {
  try {
    const bitmap = await createImageBitmap(file);
    const scale = Math.min(1, 1600 / Math.max(bitmap.width, bitmap.height));
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(bitmap.width * scale);
    canvas.height = Math.round(bitmap.height * scale);
    canvas
      .getContext("2d")!
      .drawImage(bitmap, 0, 0, canvas.width, canvas.height);
    const blob = await new Promise<Blob | null>((ok) =>
      canvas.toBlob(ok, "image/jpeg", 0.85),
    );
    if (!blob || blob.size >= file.size) return file;
    return new File([blob], file.name.replace(/\.\w+$/, "") + ".jpg", {
      type: "image/jpeg",
    });
  } catch {
    return file; // bv. HEIC in een browser die het niet kan lezen: origineel opladen
  }
}

type Draft = {
  key: number;
  title: string;
  assignee_id: number;
  due_date: string;
};

function ReportPage({ me }: { me: api.Me }) {
  const preset = new URLSearchParams(window.location.search).get("klant") ?? "";
  const [customers, setCustomers] = useState<api.Customer[]>([]);
  const [contacts, setContacts] = useState<api.Contact[]>([]);
  const [colleagues, setColleagues] = useState<{ id: number; name: string }[]>(
    [],
  );
  const [customer, setCustomer] = useState(preset);
  const [visitDate, setVisitDate] = useState(isoToday());
  const [contact, setContact] = useState("");
  const [note, setNote] = useState("");
  const [photos, setPhotos] = useState<{ file: File; url: string }[]>([]);
  const [drafts, setDrafts] = useState<Draft[]>([]);
  const [listening, setListening] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const recognizer = useRef<Recognizer | null>(null);

  useEffect(() => {
    api
      .customers()
      .then(setCustomers, (e) => setError(errText(e, "Klanten laden mislukt")));
    api.colleagues().then(setColleagues, () => undefined);
    return () => recognizer.current?.stop();
  }, []);
  useEffect(() => {
    setContacts([]);
    if (customer)
      api.card(customer).then(
        (c) => setContacts(c.customer.contacts ?? []),
        () => undefined,
      );
  }, [customer]);
  useEffect(
    () => () => photos.forEach((p) => URL.revokeObjectURL(p.url)),
    [photos],
  );

  function dictate() {
    if (!SpeechRecognition) return;
    if (listening) {
      recognizer.current?.stop();
      return;
    }
    const r = new SpeechRecognition();
    r.lang = "nl-BE";
    r.continuous = true;
    r.interimResults = false;
    r.onresult = (e) => {
      let text = "";
      for (let i = e.resultIndex; i < e.results.length; i++)
        if (e.results[i].isFinal) text += e.results[i][0].transcript;
      if (text) setNote((n) => (n ? n.trimEnd() + " " : "") + text.trim());
    };
    r.onend = () => setListening(false);
    r.onerror = () => setListening(false);
    recognizer.current = r;
    r.start();
    setListening(true);
  }

  async function addPhotos(files: FileList | null) {
    if (!files) return;
    const shrunk = await Promise.all([...files].map(shrink));
    setPhotos((p) =>
      [
        ...p,
        ...shrunk.map((file) => ({ file, url: URL.createObjectURL(file) })),
      ].slice(0, 20),
    );
  }

  async function save(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const report = await api.createReport({
        customer_num: customer,
        visit_date: visitDate,
        contact,
        note,
        actions: drafts
          .filter((d) => d.title.trim())
          .map((d) => ({
            title: d.title,
            assignee_id: d.assignee_id,
            due_date: d.due_date || null,
          })),
      });
      if (photos.length)
        await api.uploadPhotos(
          report.id,
          photos.map((p) => p.file),
        );
      go(`${BASE}/klanten/${encodeURIComponent(customer)}`, true);
    } catch (err) {
      setError(errText(err, "Opslaan mislukt"));
      setBusy(false);
    }
  }

  const name = customers.find((c) => c.customer_num === customer)?.name;
  return (
    <>
      <Top
        title="Bezoekverslag"
        sub={name}
        back={preset ? `/klanten/${preset}` : ""}
      />
      <main className="rep-main">
        <form className="stack" onSubmit={save} style={{ gap: 14 }}>
          <section className="card" style={{ gap: 12 }}>
            <label>
              Klant
              <select
                value={customer}
                onChange={(e) => setCustomer(e.target.value)}
                required
              >
                <option value="">Kies een klant…</option>
                {customers.map((c) => (
                  <option key={c.customer_num} value={c.customer_num}>
                    {c.name} ({c.customer_num})
                  </option>
                ))}
              </select>
            </label>
            <div className="rep-two">
              <label>
                Datum
                <input
                  type="date"
                  value={visitDate}
                  max={isoToday()}
                  onChange={(e) => setVisitDate(e.target.value)}
                  required
                />
              </label>
              <label>
                Contactpersoon
                <input
                  list="rep-contacts"
                  value={contact}
                  onChange={(e) => setContact(e.target.value)}
                />
                <datalist id="rep-contacts">
                  {contacts.map((c) => (
                    <option key={c.name} value={c.name} />
                  ))}
                </datalist>
              </label>
            </div>
            <label>
              Verslag
              <textarea
                rows={6}
                value={note}
                onChange={(e) => setNote(e.target.value)}
                placeholder="Wat is er besproken?"
              />
            </label>
            {SpeechRecognition ? (
              <button
                type="button"
                className="secondary"
                onClick={dictate}
                aria-pressed={listening}
              >
                <Icon name="microfoon" />{" "}
                {listening ? "Stoppen met inspreken" : "Inspreken"}
              </button>
            ) : (
              <p className="muted small" style={{ margin: 0 }}>
                Inspreken: tik op de microfoon van je toetsenbord.
              </p>
            )}
          </section>
          <section className="card">
            <h2>Foto's</h2>
            <div className="rep-photos">
              {photos.map((p, i) => (
                <button
                  type="button"
                  key={p.url}
                  className="icon"
                  style={{ width: "100%", height: "auto", padding: 0 }}
                  aria-label="Foto weghalen"
                  onClick={() => setPhotos(photos.filter((_, j) => j !== i))}
                >
                  <img src={p.url} alt="" />
                </button>
              ))}
              <label className="add">
                <Icon name="camera" size={22} />
                Foto toevoegen
                <input
                  type="file"
                  accept="image/*"
                  capture="environment"
                  multiple
                  onChange={(e) => addPhotos(e.target.files)}
                />
              </label>
            </div>
            {photos.length > 0 && (
              <p className="muted small" style={{ margin: 0 }}>
                Tik op een foto om ze weg te halen.
              </p>
            )}
          </section>
          <section className="card" style={{ gap: 10 }}>
            <h2>Opvolgacties</h2>
            {drafts.map((d) => (
              <div className="rep-box" key={d.key}>
                <label>
                  Wat
                  <input
                    value={d.title}
                    onChange={(e) =>
                      setDrafts(
                        drafts.map((x) =>
                          x.key === d.key ? { ...x, title: e.target.value } : x,
                        ),
                      )
                    }
                    placeholder="bv. staal sturen, offerte maken"
                    required
                  />
                </label>
                <div className="rep-two">
                  <label>
                    Voor wie
                    <select
                      value={d.assignee_id}
                      onChange={(e) =>
                        setDrafts(
                          drafts.map((x) =>
                            x.key === d.key
                              ? { ...x, assignee_id: Number(e.target.value) }
                              : x,
                          ),
                        )
                      }
                    >
                      {colleagues.map((c) => (
                        <option key={c.id} value={c.id}>
                          {c.id === me.id ? `${c.name} (ikzelf)` : c.name}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label>
                    Tegen
                    <input
                      type="date"
                      value={d.due_date}
                      onChange={(e) =>
                        setDrafts(
                          drafts.map((x) =>
                            x.key === d.key
                              ? { ...x, due_date: e.target.value }
                              : x,
                          ),
                        )
                      }
                    />
                  </label>
                </div>
                <button
                  type="button"
                  className="link"
                  style={{ alignSelf: "flex-start" }}
                  onClick={() =>
                    setDrafts(drafts.filter((x) => x.key !== d.key))
                  }
                >
                  Actie weghalen
                </button>
              </div>
            ))}
            <button
              type="button"
              className="secondary"
              onClick={() =>
                setDrafts([
                  ...drafts,
                  {
                    key: Date.now(),
                    title: "",
                    assignee_id: me.id,
                    due_date: "",
                  },
                ])
              }
            >
              + Actie toevoegen
            </button>
            <span className="muted small">
              Wie een actie krijgt, ziet ze in het portaal bij "Mijn acties" en
              krijgt een melding.
            </span>
          </section>
          {error && <p className="error">{error}</p>}
          <button className="big" disabled={busy || !customer}>
            {busy ? "Bezig met opslaan…" : "Verslag opslaan"}
          </button>
        </form>
      </main>
    </>
  );
}

function FiguresPage() {
  const [data, setData] = useState<api.Figures | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    api.figures().then(setData, (e) => setError(errText(e, "Laden mislukt")));
  }, []);
  const max = data
    ? Math.max(1, ...data.months.flatMap((m) => [m.this_year, m.last_year]))
    : 1;
  const month = new Date().getMonth() + 1;
  const names = [
    "jan",
    "feb",
    "mrt",
    "apr",
    "mei",
    "jun",
    "jul",
    "aug",
    "sep",
    "okt",
    "nov",
    "dec",
  ];
  return (
    <>
      <Top title="Cijfers" sub={data ? `Omzet ${data.year}` : undefined} />
      <main className="rep-main">
        {!data ? (
          <Loading error={error} />
        ) : (
          <>
            <div className="rep-tiles">
              <Tile
                label="Omzet dit jaar"
                value={eur.format(data.turnover_ytd)}
                hint={
                  <Change
                    now={data.turnover_ytd}
                    before={data.turnover_last_ytd}
                  />
                }
              />
              <Tile
                label="Vorig jaar, zelfde periode"
                value={eur.format(data.turnover_last_ytd)}
              />
            </div>
            <section className="card">
              <h2>Per maand</h2>
              <div className="rep-legend">
                <span>{data.year}</span>
                <span className="before">{data.year - 1}</span>
              </div>
              <div className="rep-bars">
                {data.months.map((m) => (
                  <div className="rep-bar" key={m.month}>
                    <span className="muted">{names[m.month - 1]}</span>
                    <span className="track" aria-hidden="true">
                      <span
                        className="now"
                        style={{
                          width: `${(m.month <= month ? m.this_year / max : 0) * 100}%`,
                        }}
                      />
                      <span
                        className="before"
                        style={{ width: `${(m.last_year / max) * 100}%` }}
                      />
                    </span>
                    <span style={{ textAlign: "right" }}>
                      {m.month <= month ? eur.format(m.this_year) : "–"}
                      <div className="muted">{eur.format(m.last_year)}</div>
                    </span>
                  </div>
                ))}
              </div>
            </section>
            <section className="card">
              <h2>Per klant</h2>
              {data.customers.map((c) => (
                <a
                  className="rep-row"
                  key={c.customer_num}
                  {...link(`/klanten/${c.customer_num}`)}
                >
                  <span className="main">
                    {c.name}
                    <div className="sub">
                      vorig jaar {eur.format(c.last_ytd)}
                    </div>
                  </span>
                  <span className="end">
                    {eur.format(c.ytd)}
                    <div
                      className={`sub ${c.ytd >= c.last_ytd ? "up" : "down"}`}
                    >
                      {c.last_ytd
                        ? `${c.ytd >= c.last_ytd ? "+" : ""}${Math.round(((c.ytd - c.last_ytd) / c.last_ytd) * 100)}%`
                        : "nieuw"}
                    </div>
                  </span>
                </a>
              ))}
              {data.customers.length === 0 && (
                <p className="muted small">Nog geen omzet.</p>
              )}
            </section>
          </>
        )}
      </main>
    </>
  );
}

function ActionsPage({ me, onSeen }: { me: api.Me; onSeen: () => void }) {
  const [which, setWhich] = useState<"mij" | "gegeven">("mij");
  const [rows, setRows] = useState<api.Action[] | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    setRows(null);
    api
      .actions(which)
      .then(setRows, (e) => setError(errText(e, "Laden mislukt")));
    if (which === "mij") api.markSeen().then(onSeen, () => undefined);
  }, [which, onSeen]);
  return (
    <>
      <Top title="Acties" />
      <main className="rep-main">
        <div className="rep-seg" role="tablist">
          <button
            role="tab"
            aria-selected={which === "mij"}
            className={which === "mij" ? "on" : ""}
            onClick={() => setWhich("mij")}
          >
            Voor mij
          </button>
          <button
            role="tab"
            aria-selected={which === "gegeven"}
            className={which === "gegeven" ? "on" : ""}
            onClick={() => setWhich("gegeven")}
          >
            Gegeven aan anderen
          </button>
        </div>
        <section className="card">
          {!rows ? (
            <Loading error={error} />
          ) : rows.length === 0 ? (
            <p className="muted small">Geen open acties.</p>
          ) : null}
          {rows?.map((a) => (
            <ActionRow
              key={a.id}
              a={a}
              me={me}
              onChange={(n) =>
                setRows(rows.map((x) => (x.id === n.id ? n : x)))
              }
            />
          ))}
        </section>
      </main>
    </>
  );
}
