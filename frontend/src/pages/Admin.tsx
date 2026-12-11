import { useSegment } from '../nav'
import type * as api from '../api'
import Features from './Features'
import Users from './Users'
import SupplierLogins from './SupplierLogins'

export default function Admin({ me }: { me: api.User }) {
  const [segment, go] = useSegment(1)
  const tab = segment === 'functies' ? 'features' : segment === 'leveranciers' ? 'suppliers' : 'users'
  const setTab = (t: 'users' | 'features' | 'suppliers') => go(t === 'users' ? null : t === 'features' ? 'functies' : 'leveranciers')
  return (
    <div className="stack">
      <div className="subtabs">
        <button className={tab === 'users' ? 'active' : ''} onClick={() => setTab('users')}>
          Gebruikers
        </button>
        <button className={tab === 'features' ? 'active' : ''} onClick={() => setTab('features')}>
          Functies
        </button>
        <button className={tab === 'suppliers' ? 'active' : ''} onClick={() => setTab('suppliers')}>
          Leveranciers
        </button>
      </div>
      {tab === 'users' && <Users me={me} />}
      {tab === 'features' && <Features />}
      {tab === 'suppliers' && <SupplierLogins />}
    </div>
  )
}
