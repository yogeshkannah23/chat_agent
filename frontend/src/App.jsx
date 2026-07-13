import { useState } from 'react'
import { useAuth } from './AuthContext'
import Login from './components/Login'
import Chat from './components/Chat'
import TableDescriptions from './components/TableDescriptions'

export default function App() {
  const { auth } = useAuth()
  const [view, setView] = useState('chat')

  if (!auth) return <Login />

  if (view === 'table-descriptions' && auth.isAdmin) {
    return <TableDescriptions onBack={() => setView('chat')} />
  }

  return <Chat onManageTables={auth.isAdmin ? () => setView('table-descriptions') : null} />
}
