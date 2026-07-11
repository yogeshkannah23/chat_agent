import { useState } from 'react'
import { useAuth } from '../AuthContext'
import { IconAlert, IconDatabase, IconSparkle, IconMessage, IconGauge } from './Icons'

export default function Login() {
  const { login } = useAuth()
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState(null)
  const [loading, setLoading] = useState(false)

  async function handleSubmit(e) {
    e.preventDefault()
    setError(null)
    setLoading(true)
    try {
      await login(username, password)
    } catch (err) {
      setError(err.message || 'Login failed')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="login-screen">
      <div className="login-shell">
        <div className="login-hero">
          <div className="brand-mark">
            <IconDatabase width={22} height={22} />
          </div>
          <h1 className="hero-title">Ask your ERPNext data anything</h1>
          <p className="hero-subtitle">
            Natural-language reporting over your live ERPNext database — plans its own
            queries, explains every step, and shows its work.
          </p>
          <ul className="hero-points">
            <li><IconSparkle width={16} height={16} /> Understands your custom doctypes and fields</li>
            <li><IconMessage width={16} height={16} /> Streams a live trace of every reasoning step</li>
            <li><IconGauge width={16} height={16} /> Validates and cost-checks SQL before it runs</li>
          </ul>
        </div>

        <form className="login-card" onSubmit={handleSubmit}>
          <div className="login-card-head">
            <h2>Sign in</h2>
            <p className="login-subtitle">Use your ERPNext account credentials</p>
          </div>

          <label className="field">
            <span>Username or email</span>
            <input
              type="text"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              autoFocus
              required
              placeholder="you@company.com"
            />
          </label>

          <label className="field">
            <span>Password</span>
            <input
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
              placeholder="••••••••"
            />
          </label>

          {error && (
            <div className="login-error">
              <IconAlert width={15} height={15} />
              <span>{error}</span>
            </div>
          )}

          <button type="submit" disabled={loading} className="btn-primary">
            {loading ? <span className="btn-spinner" /> : 'Sign in'}
          </button>
        </form>
      </div>
    </div>
  )
}
