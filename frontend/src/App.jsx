import React, { useMemo, useState } from 'react';
import {
  CheckCircle2,
  Users,
  Accessibility,
  SlidersHorizontal,
  RefreshCw,
  Utensils,
  ShieldAlert,
  LayoutGrid,
  List,
  Search,
  Cloud,
  Sparkles,
} from 'lucide-react';
import { solveSeating } from './solver.js';

const CONSTRAINT_ITEMS = [
  {
    key: 'elders_warm_zone',
    title: 'Grandparents (Elders)',
    desc: 'Seat near warm area (away from draught)',
    icon: Users,
  },
  {
    key: 'wheelchair_access',
    title: 'Wheelchair Access',
    desc: 'Accessible tables with clear routes',
    icon: Accessibility,
  },
  {
    key: 'uncle_separation',
    title: 'Uncle Separation',
    desc: 'Keep Uncle A and Uncle B at different tables',
    icon: ShieldAlert,
  },
  {
    key: 'dietary_grouping',
    title: 'Dietary Grouping',
    desc: 'Seat food-preference groups together (Veg / Non-Veg / Jain)',
    icon: Utensils,
  },
  {
    key: 'family_grouping',
    title: 'Family Groups',
    desc: 'Keep close family members together (where possible)',
    icon: Users,
  },
];

export default function App() {
  const [guests, setGuests] = useState([]);
  const [showGuestForm, setShowGuestForm] = useState(false);
  const [guestDraft, setGuestDraft] = useState({
    name: '',
    family: '',
    diet: 'Veg',
    elderly: false,
    wheelchair: false,
  });
  const [constraints, setConstraints] = useState({
    elders_warm_zone: true,
    wheelchair_access: true,
    uncle_separation: true,
    dietary_grouping: true,
    family_grouping: true,
  });
  const [prevAssignments, setPrevAssignments] = useState({});
  const [view, setView] = useState('plan'); // plan | tables | guests
  const [selectedTableId, setSelectedTableId] = useState('T1');
  const [search, setSearch] = useState('');
  const [lastBanner, setLastBanner] = useState('');

  const result = useMemo(
    () => solveSeating(guests, constraints, prevAssignments),
    [guests, constraints, prevAssignments]
  );

  const selectedTable = result.tables.find((t) => t.id === selectedTableId) || result.tables[0];

  const toggleConstraint = (key) => {
    setPrevAssignments(result.assignments);
    setConstraints((prev) => {
      const nextConstraints = { ...prev, [key]: !prev[key] };
      persistPlan(guests, nextConstraints);
      return nextConstraints;
    });
    setLastBanner(`Updated constraint: ${key.replace(/_/g, ' ')}`);
  };

  const persistPlan = async (nextGuests, nextConstraints = constraints) => {
    const apiUrl = import.meta.env.VITE_API_URL;
    if (!apiUrl) return;
    try {
      await fetch(apiUrl, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          event_id: 'live-shaadi',
          constraints: nextConstraints,
          guests: nextGuests,
          previous_assignments: prevAssignments,
        }),
      });
    } catch {
      setLastBanner('Live API unavailable. Changes are running in local realtime mode.');
    }
  };

  const handleAddGuest = async (event) => {
    event.preventDefault();
    if (!guestDraft.name.trim() || !guestDraft.family.trim()) return;

    setPrevAssignments(result.assignments);
    const id = `G${String(guests.length + 1).padStart(3, '0')}`;
    const newGuest = {
      id,
      name: guestDraft.name.trim(),
      family: guestDraft.family.trim(),
      elderly: guestDraft.elderly,
      wheelchair: guestDraft.wheelchair,
      diet: guestDraft.diet,
      conflict_with: [],
      rsvp: 'confirmed',
    };
    const nextGuests = [...guests, newGuest];
    setGuests(nextGuests);
    setGuestDraft({ name: '', family: '', diet: 'Veg', elderly: false, wheelchair: false });
    setShowGuestForm(false);
    setLastBanner(`Added ${newGuest.name} and re-solved live.`);
    await persistPlan(nextGuests);
  };

  const handleRemoveGuest = async (guestId) => {
    setPrevAssignments(result.assignments);
    const nextGuests = guests.filter((guest) => guest.id !== guestId);
    setGuests(nextGuests);
    setLastBanner('Guest removed and seating re-solved live.');
    await persistPlan(nextGuests);
  };

  const handleClearGuests = async () => {
    setPrevAssignments({});
    setGuests([]);
    setLastBanner('All live guest data cleared.');
    await persistPlan([]);
  };

  const filteredGuests = useMemo(() => {
    const q = search.trim().toLowerCase();
    return guests
      .filter((g) => !q || g.name.toLowerCase().includes(q) || g.family.toLowerCase().includes(q) || g.diet.toLowerCase().includes(q))
      .slice(0, 60);
  }, [guests, search]);

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand">
          <div className="brand-icon"><Sparkles size={18} /></div>
          <span className="brand-name">Shaadi Seating Solver</span>
          <span className="aws-badge">AWS Hackathon</span>
        </div>
        <nav className="topnav">
          <button className={view === 'plan' ? 'active' : ''} onClick={() => setView('plan')}>Planner</button>
          <button className={view === 'guests' ? 'active' : ''} onClick={() => setView('guests')}>Guests</button>
          <button className={view === 'tables' ? 'active' : ''} onClick={() => setView('tables')}>Tables</button>
        </nav>
        <div className="team-pill">Team Soutisha</div>
      </header>

      <section className="hero">
        <h1>Shaadi Seating Solver</h1>
        <p>A smart, constraint-aware seating planner for large winter weddings.</p>
        {lastBanner && <div className="toast">{lastBanner}</div>}
      </section>

      <main className="workspace-grid">
        {/* Left: Seating Constraints */}
        <aside className="card constraints-panel">
          <div className="card-title">
            <SlidersHorizontal size={18} color="#ea580c" />
            <h2>Seating Constraints</h2>
          </div>
          <div className="constraint-list">
            {CONSTRAINT_ITEMS.map((item) => {
              const Icon = item.icon;
              const checked = constraints[item.key];
              return (
                <label key={item.key} className={`constraint-item ${checked ? 'on' : ''}`}>
                  <div className="c-icon"><Icon size={18} /></div>
                  <div className="c-text">
                    <strong>{item.title}</strong>
                    <span>{item.desc}</span>
                  </div>
                  <input
                    type="checkbox"
                    checked={checked}
                    onChange={() => toggleConstraint(item.key)}
                  />
                </label>
              );
            })}
          </div>
        </aside>

        {/* Center: Floor Plan / Table Assignments / Guest View */}
        <section className="card center-panel">
          <div className="center-tabs">
            <button className={view === 'plan' ? 'tab active' : 'tab'} onClick={() => setView('plan')}>
              <LayoutGrid size={15} /> Seating Plan
            </button>
            <button className={view === 'tables' ? 'tab active' : 'tab'} onClick={() => setView('tables')}>
              <List size={15} /> Table Assignments
            </button>
            <button className={view === 'guests' ? 'tab active' : 'tab'} onClick={() => setView('guests')}>
              <Users size={15} /> Guest View
            </button>
            <span className="hall-pill">Main Hall – Winter Setup</span>
          </div>

          {view === 'plan' && (
            <>
              <div className="hall-map">
                <div className="zone-bg warm-zone">
                  <div className="zone-label warm">Warm Zone<small>(Elders Preferred)</small></div>
                </div>
                <div className="zone-bg draught-zone">
                  <div className="zone-label draught">Draught Zone<small>(Near Door / Windows)</small></div>
                </div>
                <div className="mandap">Mandap / Stage</div>
                <svg className="routes-svg" viewBox="0 0 100 100" preserveAspectRatio="none">
                  <path d="M50 96 L50 86 L16 86 L16 80" className="accessible-path" />
                  <path d="M50 96 L50 82 L40 82 L40 74" className="accessible-path" />
                  <path d="M50 96 L50 48 L82 48 L82 26" className="accessible-path" />
                </svg>

                {result.tables.map((t) => (
                  <button
                    key={t.id}
                    className={`table-node ${t.zone} ${selectedTableId === t.id ? 'selected' : ''}`}
                    style={{ left: `${t.x}%`, top: `${t.y}%` }}
                    onClick={() => setSelectedTableId(t.id)}
                  >
                    <strong>{t.label}</strong>
                    <span>{t.occupied}/{t.capacity}</span>
                    {t.wheelchair_accessible && <em className="wc-dot" title="Wheelchair Accessible">♿</em>}
                  </button>
                ))}
                <div className="entrance">Entrance</div>
              </div>

              <div className="legend">
                <span><i className="swatch warm" /> Warm Zone</span>
                <span><i className="swatch draught" /> Draught Zone</span>
                <span><i className="swatch route" /> Accessible Route</span>
                <span><i className="swatch wc" /> Accessible Table</span>
              </div>

              {selectedTable && (
                <div className="table-inspector">
                  <strong>{selectedTable.label}</strong> ({selectedTable.occupied}/{selectedTable.capacity} guests) ·{' '}
                  Zone: <b>{selectedTable.zone}</b> · Elders: <b>{selectedTable.elderly_count}</b> · Wheelchair: <b>{selectedTable.wheelchair_count}</b> ·{' '}
                  Diet: Veg {selectedTable.diet_counts.Veg} / Non-Veg {selectedTable.diet_counts['Non-Veg']} / Jain {selectedTable.diet_counts.Jain}
                </div>
              )}
            </>
          )}

          {view === 'tables' && (
            <div className="table-grid">
              {result.tables.map((t) => (
                <div key={t.id} className="table-card">
                  <div className="tc-head">
                    <strong>{t.label}</strong>
                    <span className={`badge ${t.zone}`}>{t.zone}</span>
                  </div>
                  <p>{t.occupied} / {t.capacity} seated {t.wheelchair_accessible ? '· ♿ Accessible' : ''}</p>
                  <small>Top families: {t.top_families.join(', ')}</small>
                  <small>Diet: Veg {t.diet_counts.Veg} · Non-Veg {t.diet_counts['Non-Veg']} · Jain {t.diet_counts.Jain}</small>
                </div>
              ))}
            </div>
          )}

          {view === 'guests' && (
            <div className="guest-view">
              <div className="search-box">
                <Search size={16} />
                <input
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  placeholder="Search guest name, family, or diet..."
                />
                <button type="button" className="small-btn" onClick={() => setShowGuestForm((shown) => !shown)}>
                  {showGuestForm ? 'Cancel' : 'Add Guest'}
                </button>
                {guests.length > 0 && (
                  <button type="button" className="small-btn danger" onClick={handleClearGuests}>Clear All</button>
                )}
              </div>
              {showGuestForm && (
                <form className="guest-form" onSubmit={handleAddGuest}>
                  <input
                    required
                    value={guestDraft.name}
                    onChange={(event) => setGuestDraft((draft) => ({ ...draft, name: event.target.value }))}
                    placeholder="Guest name"
                  />
                  <input
                    required
                    value={guestDraft.family}
                    onChange={(event) => setGuestDraft((draft) => ({ ...draft, family: event.target.value }))}
                    placeholder="Family"
                  />
                  <select
                    value={guestDraft.diet}
                    onChange={(event) => setGuestDraft((draft) => ({ ...draft, diet: event.target.value }))}
                  >
                    <option>Veg</option>
                    <option>Non-Veg</option>
                    <option>Jain</option>
                  </select>
                  <label><input type="checkbox" checked={guestDraft.elderly} onChange={(event) => setGuestDraft((draft) => ({ ...draft, elderly: event.target.checked }))} /> Elder</label>
                  <label><input type="checkbox" checked={guestDraft.wheelchair} onChange={(event) => setGuestDraft((draft) => ({ ...draft, wheelchair: event.target.checked }))} /> Wheelchair</label>
                  <button type="submit" className="small-btn">Save & Solve</button>
                </form>
              )}
              <div className="guest-table-wrap">
                <table>
                  <thead>
                    <tr><th>ID</th><th>Guest</th><th>Family</th><th>Diet</th><th>Needs</th><th>Table</th><th></th></tr>
                  </thead>
                  <tbody>
                    {filteredGuests.map((g) => (
                      <tr key={g.id}>
                        <td>{g.id}</td>
                        <td>{g.name}</td>
                        <td>{g.family}</td>
                        <td>{g.diet}</td>
                        <td>{g.elderly ? 'Elder ' : ''}{g.wheelchair ? '♿ ' : ''}{g.conflict_with?.length ? 'Conflict' : ''}</td>
                        <td><strong>{result.assignments[g.id]}</strong></td>
                        <td><button type="button" className="row-remove" onClick={() => handleRemoveGuest(g.id)}>Remove</button></td>
                      </tr>
                    ))}
                    {filteredGuests.length === 0 && (
                      <tr><td colSpan="7" className="empty-row">No live guests yet. Add a guest to begin seating.</td></tr>
                    )}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </section>

        {/* Right: Solver Results */}
        <aside className="card results-panel">
          <div className="card-title">
            <CheckCircle2 size={18} color="#ea580c" />
            <h2>Solver Results</h2>
          </div>

          <div className="kpi-row">
            <div className="kpi">
              <strong>{result.total_guests}</strong>
              <span>Guests</span>
            </div>
            <div className="kpi">
              <strong>{result.total_tables}</strong>
              <span>Tables</span>
            </div>
          </div>

          <div className={`status-box ${result.all_hard_constraints_satisfied ? 'ok' : 'warn'}`}>
            <CheckCircle2 size={16} />
            <div>
              <strong>{result.all_hard_constraints_satisfied ? 'All hard constraints satisfied' : 'Some constraints relaxed'}</strong>
              <span>Elders, wheelchair access, uncle separation</span>
            </div>
          </div>

          <div className="status-box ok">
            <CheckCircle2 size={16} />
            <div>
              <strong>Soft preferences optimised</strong>
              <span>Family grouping, dietary proximity, balanced fill</span>
            </div>
          </div>

          <button className="resolve-btn" onClick={() => { setView('guests'); setShowGuestForm(true); }}>
            <RefreshCw size={16} /> Add live RSVP
          </button>

          <div className="insights">
            <h3>Plan Insights</h3>
            <ul>
              <li>Elderly guests: <b>{result.insights.elderly_in_warm}/{result.insights.elderly_total}</b> in warm zone</li>
              <li>Wheelchair tables: <b>{result.insights.wheelchair_tables}</b> ({result.insights.wheelchair_ok}/{result.insights.wheelchair_total} seated OK)</li>
              <li>Uncle A: <b>{result.insights.uncle_a_table}</b> | Uncle B: <b>{result.insights.uncle_b_table}</b></li>
              <li>Average table fill: <b>{result.insights.avg_fill}</b> guests</li>
              <li>Guests moved on last re-solve: <b>{result.moved_count}</b></li>
            </ul>
          </div>
        </aside>
      </main>

      <footer className="aws-bar">
        <div className="aws-label"><Cloud size={18} color="#ea580c" /> <strong>Built on AWS</strong></div>
        <div className="aws-flow">
          <div className="aws-node"><b>Amplify</b><span>Web App · Hosting</span></div>
          <span>→</span>
          <div className="aws-node"><b>Step Functions</b><span>Orchestrates workflow</span></div>
          <span>→</span>
          <div className="aws-node"><b>Lambda</b><span>Constraint Solver</span></div>
          <span>→</span>
          <div className="aws-node"><b>DynamoDB</b><span>Guests & Plans</span></div>
        </div>
      </footer>
    </div>
  );
}
