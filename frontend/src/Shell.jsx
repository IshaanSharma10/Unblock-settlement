export default function Shell({ role, actions, children }) {
  return (
    <>
      <header className="topbar">
        <div className="brand">
          <span className="logo" aria-hidden="true">✓</span>
          <span>Settlement Unblock</span>
          <span className="role">{role}</span>
        </div>
        <div className="top-actions">{actions}</div>
      </header>
      <div className="simulation" role="note">
        <strong>Simulation</strong> with synthetic data only. Not connected to Razorpay or any bank or
        payment system. No money moves.
      </div>
      {children}
    </>
  )
}
