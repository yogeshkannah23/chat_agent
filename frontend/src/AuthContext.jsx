import { createContext, useContext, useState, useCallback } from 'react'
import { getStoredAuth, storeAuth, clearAuth, login as apiLogin } from './api'

const AuthContext = createContext(null)

export function AuthProvider({ children }) {
  const [auth, setAuth] = useState(() => getStoredAuth())

  const login = useCallback(async (username, password) => {
    const result = await apiLogin(username, password)
    const roles = result.roles || []
    const authData = {
      sid: result.sid,
      username: result.username,
      fullName: result.full_name,
      roles,
      isAdmin: roles.includes('System Manager') || result.username === 'Administrator',
    }
    storeAuth(authData)
    setAuth(authData)
    return authData
  }, [])

  const logout = useCallback(() => {
    clearAuth()
    setAuth(null)
  }, [])

  return (
    <AuthContext.Provider value={{ auth, login, logout }}>
      {children}
    </AuthContext.Provider>
  )
}

export function useAuth() {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth must be used within AuthProvider')
  return ctx
}
