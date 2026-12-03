
import "./App.css";

const stats = [
  {
    label: "Active Crises",
    value: "04",
    note: "2 critical situations",
    icon: "⚠️",
    color: "red",
  },
  {
    label: "Materials at Risk",
    value: "12",
    note: "Across 5 production lines",
    icon: "📦",
    color: "orange",
  },
  {
    label: "Phantom Stock Value",
    value: "$24,500",
    note: "Inventory mismatch detected",
    icon: "🔍",
    color: "purple",
  },
  {
    label: "Revenue at Risk",
    value: "$182,000",
    note: "Potential financial impact",
    icon: "📉",
    color: "blue",
  },
];

const crises = [
  {
    id: "CRS-001",
    title: "Material Shortage",
    material: "MAT-104 · Steel Sheets",
    severity: "Critical",
    status: "Negotiating",
    time: "10 minutes ago",
  },
  {
    id: "CRS-002",
    title: "Supplier Delay",
    material: "SUP-021 · Global Parts",
    severity: "High",
    status: "Simulating",
    time: "25 minutes ago",
  },
  {
    id: "CRS-003",
    title: "Demand Spike",
    material: "MAT-208 · Copper Wire",
    severity: "Medium",
    status: "Plan Ready",
    time: "1 hour ago",
  },
];

const inventory = [
  {
    id: "MAT-104",
    name: "Steel Sheets",
    recorded: 1200,
    physical: 950,
    available: 720,
    flag: "Mismatch",
  },
  {
    id: "MAT-208",
    name: "Copper Wire",
    recorded: 850,
    physical: 820,
    available: 780,
    flag: "Under Inspection",
  },
  {
    id: "MAT-315",
    name: "Plastic Resin",
    recorded: 2000,
    physical: 2000,
    available: 1850,
    flag: "OK",
  },
];

const approvals = [
  {
    id: "PLAN-001",
    title: "Reallocate Steel Sheets",
    crisis: "CRS-001",
    cost: "$4,500",
  },
  {
    id: "PLAN-002",
    title: "Order from Alternative Supplier",
    crisis: "CRS-002",
    cost: "$8,200",
  },
];

function StatusBadge({ children, type = "default" }) {
  return <span className={`badge ${type}`}>{children}</span>;
}

function StatCard({ item }) {
  return (
    <div className="stat-card">
      <div className="stat-top">
        <span className={`stat-icon ${item.color}`}>{item.icon}</span>
        <span className="stat-dots">•••</span>
      </div>
      <p className="stat-label">{item.label}</p>
      <h2>{item.value}</h2>
      <p className="stat-note">{item.note}</p>
    </div>
  );
}

function Sidebar() {
  const menu = [
    ["▦", "Overview", true],
    ["⚠", "Crisis Management", false],
    ["◈", "Material DNA", false],
    ["⌕", "Phantom Stock", false],
    ["⟳", "Simulations", false],
    ["✓", "Recovery Plans", false],
  ];

  return (
    <aside className="sidebar">
      <div className="brand">
        <div className="brand-mark">P</div>
        <div>
          <h2>PARADOX X</h2>
          <span>Intelligent Operations</span>
        </div>
      </div>

      <p className="menu-heading">WORKSPACE</p>

      <nav className="nav-menu">
        {menu.map(([icon, label, active]) => (
          <a
            href="#"
            key={label}
            className={`nav-link ${active ? "active" : ""}`}
            onClick={(e) => e.preventDefault()}
          >
            <span className="nav-icon">{icon}</span>
            {label}
          </a>
        ))}
      </nav>

      <div className="sidebar-bottom">
        <div className="system-status">
          <span className="online-dot" />
          <div>
            <strong>System Operational</strong>
            <small>All services running</small>
          </div>
        </div>
        <div className="profile">
          <div className="avatar">PM</div>
          <div>
            <strong>Plant Manager</strong>
            <small>Administrator</small>
          </div>
          <span className="profile-menu">•••</span>
        </div>
      </div>
    </aside>
  );
}

function Header() {
  return (
    <header className="topbar">
      <div>
        <p className="breadcrumb">Workspace / Overview</p>
        <h1>Operations Dashboard</h1>
        <p className="header-subtitle">
          Monitor your supply chain and manage disruptions in real time.
        </p>
      </div>

      <div className="header-actions">
        <span className="live-indicator">
          <span className="online-dot" /> Live Monitoring
        </span>
        <button className="notification-btn" aria-label="Notifications">
          ♧
          <span />
        </button>
        <div className="header-date">November 28, 2026</div>
      </div>
    </header>
  );
}

function CrisisSection() {
  return (
    <section className="panel">
      <div className="section-heading">
        <div>
          <h3>Active Crises</h3>
          <p>Current supply chain disruptions</p>
        </div>
        <button className="text-button">View all →</button>
      </div>

      <div className="crisis-list">
        {crises.map((crisis) => (
          <div className="crisis-row" key={crisis.id}>
            <div className="crisis-symbol">!</div>
            <div className="crisis-info">
              <strong>{crisis.title}</strong>
              <span>{crisis.material}</span>
              <small>{crisis.id} · {crisis.time}</small>
            </div>
            <div className="crisis-status">
              <StatusBadge
                type={crisis.severity.toLowerCase()}
              >
                {crisis.severity}
              </StatusBadge>
              <span className="status-text">{crisis.status}</span>
            </div>
          </div>
        ))}
      </div>
    </section>
  );
}

function InventorySection() {
  return (
    <section className="panel">
      <div className="section-heading">
        <div>
          <h3>Phantom Stock Detection</h3>
          <p>Recorded stock vs. actual availability</p>
        </div>
        <button className="text-button">Full inventory →</button>
      </div>

      <div className="table-wrapper">
        <table>
          <thead>
            <tr>
              <th>Material</th>
              <th>Recorded</th>
              <th>Physical</th>
              <th>Available</th>
              <th>Flag</th>
            </tr>
          </thead>
          <tbody>
            {inventory.map((item) => (
              <tr key={item.id}>
                <td>
                  <strong>{item.name}</strong>
                  <small className="table-id">{item.id}</small>
                </td>
                <td>{item.recorded.toLocaleString()}</td>
                <td>{item.physical.toLocaleString()}</td>
                <td>{item.available.toLocaleString()}</td>
                <td>
                  <StatusBadge
                    type={
                      item.flag === "OK"
                        ? "resolved"
                        : item.flag === "Mismatch"
                        ? "critical"
                        : "warning"
                    }
                  >
                    {item.flag}
                  </StatusBadge>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function ApprovalsSection() {
  return (
    <section className="panel approvals-panel">
      <div className="section-heading">
        <div>
          <h3>Pending Approvals</h3>
          <p>Recovery plans waiting for your decision</p>
        </div>
        <span className="approval-count">{approvals.length}</span>
      </div>

      {approvals.map((plan) => (
        <div className="approval-item" key={plan.id}>
          <div className="approval-icon">✓</div>
          <div className="approval-info">
            <strong>{plan.title}</strong>
            <span>{plan.id} · {plan.crisis}</span>
            <small>Estimated cost: {plan.cost}</small>
          </div>
          <button className="review-button">Review</button>
        </div>
      ))}

      <button className="all-approvals">View all recovery plans →</button>
    </section>
  );
}

function ImpactSection() {
  const impacts = [
    { label: "Production", value: 82 },
    { label: "Inventory", value: 65 },
    { label: "Suppliers", value: 48 },
    { label: "Delivery", value: 35 },
  ];

  return (
    <section className="panel impact-panel">
      <div className="section-heading">
        <div>
          <h3>Supply Chain Impact</h3>
          <p>Current operational risk overview</p>
        </div>
        <span className="impact-label">Risk Analysis</span>
      </div>

      {impacts.map((item) => (
        <div className="impact-item" key={item.label}>
          <div className="impact-label-row">
            <span>{item.label}</span>
            <strong>{item.value}%</strong>
          </div>
          <div className="progress-track">
            <div
              className="progress-fill"
              style={{ width: `${item.value}%` }}
            />
          </div>
        </div>
      ))}

      <div className="impact-footer">
        <span className="online-dot" />
        Risk indicators based on demo data
      </div>
    </section>
  );
}

export default function App() {
  return (
    <div className="app-layout">
      <Sidebar />

      <main className="main-content">
        <Header />

        <div className="dashboard-content">
          <div className="welcome-row">
            <div>
              <h2>Good morning, Manager 👋</h2>
              <p>Here is what's happening across your operations today.</p>
            </div>
            <button className="primary-button">
              <span>＋</span> Simulate New Crisis
            </button>
          </div>

          <div className="stats-grid">
            {stats.map((item) => (
              <StatCard item={item} key={item.label} />
            ))}
          </div>

          <div className="main-grid">
            <div className="left-column">
              <CrisisSection />
              <InventorySection />
            </div>

            <div className="right-column">
              <ApprovalsSection />
              <ImpactSection />
            </div>
          </div>

          <footer className="footer">
            <span>PARADOX X © 2026</span>
            <span>Intelligent Supply Chain Resilience</span>
          </footer>
        </div>
      </main>
    </div>
  );
}