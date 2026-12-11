import { useSegment } from '../nav'
import Machines from './planning/Machines'
import Orders from './planning/Orders'
import Paper from './planning/Paper'
import Runs from './planning/Runs'
import Trucks from './planning/Trucks'
import PlanningOverview from './PlanningOverview'

const TABS = [
  { key: 'orders', label: 'Orders (POT)' },
  { key: 'trucks', label: 'Camions' },
  { key: 'paper', label: 'Papier & film' },
  { key: 'machines', label: 'Machines' },
  { key: 'runs', label: 'Productieregistratie' },
  { key: 'overview', label: 'Overzicht Adequat' },
] as const
type Tab = (typeof TABS)[number]['key']

export default function Planning() {
  const [segment, setTab] = useSegment(1)
  const tab: Tab = TABS.find((t) => t.key === segment)?.key ?? 'orders'
  return (
    <div className="stack dash">
      <h2 className="dash-title">Productieplanning Tunis</h2>
      <div className="subtabs">
        {TABS.map((t) => (
          <button key={t.key} className={tab === t.key ? 'active' : ''} onClick={() => setTab(t.key)}>
            {t.label}
          </button>
        ))}
      </div>
      {tab === 'orders' && <Orders />}
      {tab === 'trucks' && <Trucks />}
      {tab === 'paper' && <Paper />}
      {tab === 'machines' && <Machines />}
      {tab === 'runs' && <Runs />}
      {tab === 'overview' && <PlanningOverview />}
    </div>
  )
}
