import { useEffect, useState } from "react";
import * as api from "../api";
import { useSegment } from "../nav";
import { errorText } from "./util";

const day = (d: string | null) =>
  d ? new Date(d + "T00:00:00").toLocaleDateString("nl-BE") : "";

/** Opvolgacties uit bezoekverslagen (en later uit andere modules): wat ik moet doen en wat ik gaf. */
export default function Actions({
  me,
  onSeen,
}: {
  me: api.User;
  onSeen: () => void;
}) {
  const [segment, go] = useSegment(1);
  const tab =
    segment === "gegeven" ? "gegeven" : segment === "klaar" ? "klaar" : "mij";
  const [rows, setRows] = useState<api.FollowUp[] | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api
      .followUps(tab === "gegeven" ? "gegeven" : "mij", tab === "klaar")
      .then(setRows, (e) => setError(errorText(e, "Laden mislukt")));
    if (tab === "mij") api.markFollowUpsSeen().then(onSeen, () => undefined);
  }, [tab, onSeen]);

  async function setStatus(a: api.FollowUp, status: api.FollowUp["status"]) {
    try {
      const saved = await api.setFollowUpStatus(a.id, status);
      setRows((all) => (all ?? []).map((x) => (x.id === saved.id ? saved : x)));
    } catch (e) {
      setError(errorText(e, "Opslaan mislukt"));
    }
  }

  return (
    <div className="stack">
      <div className="subtabs">
        <button
          className={tab === "mij" ? "active" : ""}
          onClick={() => go(null)}
        >
          Voor mij
        </button>
        <button
          className={tab === "gegeven" ? "active" : ""}
          onClick={() => go("gegeven")}
        >
          Gegeven aan anderen
        </button>
        <button
          className={tab === "klaar" ? "active" : ""}
          onClick={() => go("klaar")}
        >
          Afgewerkt
        </button>
      </div>
      <section className="card">
        {error && <p className="error">{error}</p>}
        {!rows ? (
          <p className="muted">Laden…</p>
        ) : rows.length === 0 ? (
          <p className="muted">Geen acties.</p>
        ) : (
          <table>
            <thead>
              <tr>
                <th>Actie</th>
                <th>Klant</th>
                <th>{tab === "gegeven" ? "Voor" : "Van"}</th>
                <th>Tegen</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((a) => (
                <tr key={a.id} className="static">
                  <td>
                    {a.title}
                    {!a.seen && a.assignee_id === me.id && (
                      <span className="badge vraag" style={{ marginLeft: 8 }}>
                        nieuw
                      </span>
                    )}
                  </td>
                  <td>
                    {a.customer_name}
                    {a.customer_num && (
                      <div className="muted small">{a.customer_num}</div>
                    )}
                  </td>
                  <td>
                    {tab === "gegeven"
                      ? a.assignee
                      : a.created_by_id === me.id
                        ? "ikzelf"
                        : a.created_by}
                  </td>
                  <td>
                    {a.late ? (
                      <span className="badge kritiek">{day(a.due_date)}</span>
                    ) : (
                      day(a.due_date)
                    )}
                  </td>
                  <td>
                    <select
                      aria-label={`Status van ${a.title}`}
                      value={a.status}
                      onChange={(e) =>
                        setStatus(a, e.target.value as api.FollowUp["status"])
                      }
                    >
                      <option value="open">Open</option>
                      <option value="bezig">Bezig</option>
                      <option value="klaar">Klaar</option>
                    </select>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
    </div>
  );
}
