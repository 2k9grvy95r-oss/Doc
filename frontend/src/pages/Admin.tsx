import { useState } from 'react'
import type * as api from '../api'
import Features from './Features'
import Users from './Users'

export default function Admin({ me }: { me: api.User }) {
  const [tab, setTab] = useState<'users' | 'features'>('users')
  return (
    <div className="stack">
      <div className="subtabs">
        <button className={tab === 'users' ? 'active' : ''} onClick={() => setTab('users')}>
          Gebruikers
        </button>
        <button className={tab === 'features' ? 'active' : ''} onClick={() => setTab('features')}>
          Functies
        </button>
      </div>
      {tab === 'users' ? <Users me={me} /> : <Features />}
    </div>
  )
}
