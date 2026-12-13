import { useCallback, useEffect, useState, type FormEvent } from "react";
import * as api from "./api";
import Dossiers from "./pages/Dossiers";
import Regulations from "./pages/Regulations";
import Templates from "./pages/Templates";
import Admin from "./pages/Admin";
import Archive from "./pages/Archive";
import Planning from "./pages/Planning";
import Dashboard, { DeptDashboard } from "./pages/Dashboard";
import Deliveries from "./pages/Deliveries";
import Invoices from "./pages/Invoices";
import Actions from "./pages/Actions";
import Icon, { type IconName } from "./Icon";
import { go, usePath } from "./nav";
import QuickSearch from "./QuickSearch";
import { DEPARTMENTS, forgetLayout, widgetsFor, type DeptKey } from "./widgets";

function Login({ onLogin }: { onLogin: (u: api.User) => void }) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [ad, setAd] = useState<{ ad: boolean; domain: string } | null>(null);
  useEffect(() => {
    api.authConfig().then(setAd, () => setAd(null));
  }, []);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      await api.login(email, password);
      onLogin(await api.me());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Aanmelden mislukt");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="card login" onSubmit={submit}>
      <h1>
        <span className="app-logo-mark">ACE</span> Portaal
      </h1>
      <label>
        {ad?.ad ? "Windows-gebruikersnaam of e-mailadres" : "E-mailadres"}
        <input
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          autoComplete="username"
          autoFocus
          required
        />
      </label>
      <label>
        Wachtwoord
        <input
          type="password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          required
        />
      </label>
      {error && <p className="error">{error}</p>}
      <button disabled={busy}>{busy ? "Bezig…" : "Aanmelden"}</button>
    </form>
  );
}

export type Page =
  | "dashboard"
  | "acties"
  | "vertegenwoordiger"
  | "facturen"
  | "planning"
  | "leveringen"
  | "archief"
  | "dossiers"
  | "regelgeving"
  | "sjablonen"
  | "beheer";
// external: een aparte pagina (eigen app), die met een gewone link opent.
type PageDef = {
  key: Page;
  label: string;
  icon: IconName;
  group: string;
  feature?: api.FeatureKey[];
  all?: boolean;
  external?: boolean;
};

// Het menu, gegroepeerd per afdeling. Je ziet enkel de pagina's waarvoor een functie aan staat.
const PAGES: PageDef[] = [
  {
    key: "dashboard",
    icon: "dashboard",
    label: "Dashboard",
    group: "Algemeen",
    feature: ["dashboard"],
  },
  {
    key: "acties",
    icon: "acties",
    label: "Mijn acties",
    group: "Algemeen",
    all: true,
  },
  {
    key: "archief",
    icon: "archief",
    label: "Archief",
    group: "Algemeen",
    feature: ["archief"],
  },
  {
    key: "vertegenwoordiger",
    icon: "klanten",
    label: "Vertegenwoordigers",
    group: "Verkoop",
    feature: ["afd_vertegenwoordigers"],
    external: true,
  },
  {
    key: "facturen",
    icon: "facturen",
    label: "Facturen",
    group: "Boekhouding",
    feature: ["facturen", "afd_boekhouding"],
  },
  {
    key: "planning",
    icon: "planning",
    label: "Productieplanning",
    group: "Productie",
    feature: ["afd_productieplanning"],
  },
  {
    key: "leveringen",
    icon: "leveringen",
    label: "Leveringen",
    group: "Magazijn",
    feature: ["afd_magazijn"],
  },
  {
    key: "dossiers",
    icon: "dossiers",
    label: "Dossiers",
    group: "Kwaliteit",
    feature: ["dossiers"],
  },
  {
    key: "regelgeving",
    icon: "regelgeving",
    label: "Regelgeving",
    group: "Kwaliteit",
    feature: ["regelgeving"],
  },
  {
    key: "sjablonen",
    icon: "sjablonen",
    label: "Sjablonen",
    group: "Kwaliteit",
    feature: ["sjablonen"],
  },
  { key: "beheer", icon: "beheer", label: "Beheer", group: "Beheer" },
];

// Oude adressen van voor de vernieuwing blijven werken.
// Een klik op het kopje van een afdeling opent haar dashboard.
const GROUP_DEPT: Record<string, DeptKey> = {
  Boekhouding: "boekhouding",
  Productie: "productie",
  Magazijn: "magazijn",
  Kwaliteit: "kwaliteit",
};

const ALIASES: Record<string, Page> = {
  archive: "archief",
  regulations: "regelgeving",
  templates: "sjablonen",
  admin: "beheer",
};

const isMac = /Mac|iPhone|iPad/.test(navigator.platform);

export default function App() {
  const [user, setUser] = useState<api.User | null>(null);
  const [checking, setChecking] = useState(!!api.getToken());
  const [features, setFeatures] = useState<api.Features | null>(null);
  const [toApprove, setToApprove] = useState(0);
  const [newActions, setNewActions] = useState(0);
  const clearNewActions = useCallback(() => setNewActions(0), []);
  const [searching, setSearching] = useState(false);
  const path = usePath();
  const section = path[0] ?? "";

  useEffect(() => {
    if (!user) return;
    api.myFeatures().then(setFeatures, () => setFeatures(null));
  }, [user]);

  useEffect(() => {
    if (!api.getToken()) return;
    api
      .me()
      .then(setUser)
      .catch(() => api.clearToken())
      .finally(() => setChecking(false));
  }, []);

  // Teller naast Facturen: hoeveel facturen wachten op mijn goedkeuring. Elke 5 minuten vernieuwd.
  useEffect(() => {
    if (!features?.facturen) return;
    const load = () =>
      api.invoiceCounter().then(
        (c) => setToApprove(c.to_approve),
        () => undefined,
      );
    load();
    const t = window.setInterval(load, 5 * 60 * 1000);
    return () => window.clearInterval(t);
  }, [features?.facturen, section]);

  // Teller naast Mijn acties: nieuwe opvolgacties die ik kreeg (bv. uit een bezoekverslag).
  useEffect(() => {
    if (!user) return;
    const load = () =>
      api.followUpCounter().then(
        (c) => setNewActions(c.new),
        () => undefined,
      );
    load();
    const t = window.setInterval(load, 5 * 60 * 1000);
    return () => window.clearInterval(t);
  }, [user, section]);

  // Ctrl+K (of Cmd+K, of / buiten een invoerveld) opent snelzoeken.
  useEffect(() => {
    if (!user) return;
    function onKey(e: KeyboardEvent) {
      const typing =
        e.target instanceof HTMLElement &&
        (e.target.isContentEditable ||
          ["INPUT", "TEXTAREA", "SELECT"].includes(e.target.tagName));
      if (
        ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") ||
        (e.key === "/" && !typing)
      ) {
        e.preventDefault();
        setSearching(true);
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [user]);

  const allowed = (p: PageDef) =>
    p.all
      ? !!user
      : p.feature
        ? p.feature.some((k) => features?.[k])
        : !!user?.is_admin;
  const visible = PAGES.filter(allowed);
  const inApp = visible.filter((p) => !p.external);
  const wanted = ALIASES[path[0] ?? ""] ?? (path[0] as Page | undefined);
  const current = inApp.find((p) => p.key === wanted);
  const page = current?.key;
  const ctx = features && user ? { features, user } : null;
  const deptsWithTiles = new Set(
    ctx
      ? DEPARTMENTS.filter((d) => widgetsFor(ctx, d.key).length).map(
          (d) => d.key,
        )
      : [],
  );
  const dept =
    path[0] === "afdeling" && deptsWithTiles.has(path[1] as DeptKey)
      ? (path[1] as DeptKey)
      : null;
  const deptLabel = DEPARTMENTS.find((d) => d.key === dept)?.label;

  // Een onbekend of niet toegelaten adres: naar de eerste pagina die voor jou aan staat.
  useEffect(() => {
    if (!features || !user) return;
    if (wanted && ALIASES[path[0] ?? ""] && current)
      go("/" + current.key, true);
    else if (!current && !dept && inApp[0]) go("/" + inApp[0].key, true);
  });

  if (checking) return null;
  if (!user) return <Login onLogin={setUser} />;

  const initials = user.name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((w) => w[0]?.toUpperCase())
    .join("");
  const groups = visible.reduce<{ name: string; pages: PageDef[] }[]>(
    (acc, p) => {
      const last = acc[acc.length - 1];
      if (last && last.name === p.group) last.pages.push(p);
      else acc.push({ name: p.group, pages: [p] });
      return acc;
    },
    [],
  );
  const href = (p: PageDef) => "/" + p.key;

  return (
    <div className="app">
      <aside className="app-side">
        <div className="app-logo">
          <span className="app-logo-mark">ACE</span> Portaal
        </div>
        <nav className="app-nav" aria-label="Hoofdmenu">
          {groups.map((g) => (
            <div key={g.name} className="app-nav-group">
              {groups.length > 1 &&
                (GROUP_DEPT[g.name] &&
                deptsWithTiles.has(GROUP_DEPT[g.name]) ? (
                  <a
                    href={`/afdeling/${GROUP_DEPT[g.name]}`}
                    className={`app-nav-head link ${dept === GROUP_DEPT[g.name] ? "active" : ""}`}
                    aria-current={
                      dept === GROUP_DEPT[g.name] ? "page" : undefined
                    }
                    title={`Dashboard ${g.name}`}
                    onClick={(e) => {
                      if (
                        e.ctrlKey ||
                        e.metaKey ||
                        e.shiftKey ||
                        e.button !== 0
                      )
                        return;
                      e.preventDefault();
                      go(`/afdeling/${GROUP_DEPT[g.name]}`);
                    }}
                  >
                    {g.name}
                  </a>
                ) : (
                  <div className="app-nav-head">{g.name}</div>
                ))}
              {g.pages.map((p) => (
                <a
                  key={p.key}
                  href={href(p)}
                  className={page === p.key ? "active" : ""}
                  aria-current={page === p.key ? "page" : undefined}
                  onClick={(e) => {
                    if (
                      p.external ||
                      e.ctrlKey ||
                      e.metaKey ||
                      e.shiftKey ||
                      e.button !== 0
                    )
                      return;
                    e.preventDefault();
                    go(href(p));
                  }}
                >
                  <Icon name={p.icon} /> <span className="grow">{p.label}</span>
                  {p.key === "acties" && newActions > 0 && (
                    <span
                      className="count"
                      title={`${newActions} nieuwe acties voor jou`}
                    >
                      {newActions}
                    </span>
                  )}
                  {p.key === "facturen" && toApprove > 0 && (
                    <span
                      className="count"
                      title={`${toApprove} facturen wachten op jouw goedkeuring`}
                    >
                      {toApprove}
                    </span>
                  )}
                </a>
              ))}
            </div>
          ))}
        </nav>
        <div className="app-user">
          <span className="avatar" aria-hidden="true">
            {initials}
          </span>
          <span className="who">{user.name}</span>
          <button
            className="link"
            aria-label="Afmelden"
            title="Afmelden"
            onClick={() => {
              api.clearToken();
              forgetLayout();
              setUser(null);
              go("/", true);
            }}
          >
            <Icon name="afmelden" />
          </button>
        </div>
      </aside>
      <div className="app-body">
        <div className="app-top">
          <span className="crumbs">
            {current ? (
              <>
                {current.group} / <strong>{current.label}</strong>
              </>
            ) : deptLabel ? (
              <>
                {deptLabel} / <strong>Dashboard</strong>
              </>
            ) : (
              "Portaal"
            )}
          </span>
          <button
            className="qs-open"
            onClick={() => setSearching(true)}
            aria-label="Snelzoeken"
          >
            <Icon name="zoeken" />
            <span className="grow">Zoeken…</span>
            <kbd>{isMac ? "⌘" : "Ctrl"} K</kbd>
          </button>
        </div>
        <main>
          {!features && <p className="muted">Laden…</p>}
          {page === "dashboard" && ctx && <Dashboard {...ctx} />}
          {page === "acties" && <Actions me={user} onSeen={clearNewActions} />}
          {dept && ctx && <DeptDashboard key={dept} dept={dept} {...ctx} />}
          {page === "facturen" && features && (
            <Invoices me={user} features={features} />
          )}
          {page === "planning" && <Planning />}
          {page === "leveringen" && <Deliveries />}
          {page === "archief" && features && (
            <Archive features={features} isAdmin={user.is_admin} />
          )}
          {page === "dossiers" && <Dossiers />}
          {page === "regelgeving" && <Regulations />}
          {page === "sjablonen" && <Templates />}
          {page === "beheer" && <Admin me={user} />}
          {features && visible.length === 0 && (
            <p className="muted">
              Er staat nog geen enkele functie aan voor jou. Vraag het aan de
              beheerder.
            </p>
          )}
        </main>
      </div>
      {searching && features && (
        <QuickSearch
          features={features}
          pages={[
            ...inApp.map((p) => ({
              label: p.label,
              group: p.group,
              icon: p.icon,
              path: href(p),
            })),
            ...DEPARTMENTS.filter((d) => deptsWithTiles.has(d.key)).map(
              (d) => ({
                label: `Dashboard ${d.label}`,
                group: d.label,
                icon: "dashboard" as const,
                path: `/afdeling/${d.key}`,
              }),
            ),
          ]}
          onClose={() => setSearching(false)}
        />
      )}
    </div>
  );
}
