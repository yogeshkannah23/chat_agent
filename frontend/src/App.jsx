import { useAuth } from './AuthContext'
import Login from './components/Login'
import Chat from './components/Chat'

export default function App() {
  const { auth } = useAuth()
  return auth ? <Chat /> : <Login />
}
