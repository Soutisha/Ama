import React, { useEffect, useMemo, useRef, useState } from 'react';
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
  LogIn,
  LogOut,
} from 'lucide-react';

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
    key: 'conflict_separation',
    title: 'Guest Conflict Separation',
    desc: 'Keep guests marked as conflicts at different tables',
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

const DEFAULT_CONSTRAINTS = {
  elders_warm_zone: true,
  wheelchair_access: true,
  conflict_separation: true,
  dietary_grouping: true,
  family_grouping: true,
};
const EVENT_ID = import.meta.env.VITE_EVENT_ID;
const API_ROOT = (import.meta.env.VITE_API_URL || '').replace(/\/(solve|state)\/?$/, '').replace(/\/$/, '');
const AUTH_DOMAIN = (import.meta.env.VITE_COGNITO_DOMAIN || '').replace(/\/$/, '');
const COGNITO_CLIENT_ID = import.meta.env.VITE_COGNITO_CLIENT_ID;
const AUTH_REDIRECT_URI = import.meta.env.VITE_AUTH_REDIRECT_URI || `${window.location.origin}/`;
const LOCAL_API = import.meta.env.VITE_LOCAL_API === 'true';
const AUTH_CONFIGURED = Boolean(EVENT_ID && API_ROOT && (LOCAL_API || (AUTH_DOMAIN && COGNITO_CLIENT_ID)));
const STATE_URL = `${API_ROOT}/state?event_id=${encodeURIComponent(EVENT_ID || '')}`;

const randomBase64Url = (byteLength) => {
  const bytes = crypto.getRandomValues(new Uint8Array(byteLength));
  return btoa(String.fromCharCode(...bytes)).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
};

const toBase64Url = (bytes) =>
  btoa(String.fromCharCode(...new Uint8Array(bytes)))
    .replace(/\+/g, '-')
    .replace(/\//g, '_')
    .replace(/=+$/, '');

const fetchWithAuth = async (url, options, token, updateToken) => {
  const request = (bearerToken) => fetch(url, {
    ...options,
    headers: {
      ...(options.headers || {}),
      ...(LOCAL_API ? {} : { Authorization: `Bearer ${bearerToken}` }),
    },
  });
  let response = await request(token);
  if (response.status !== 401 || LOCAL_API) return response;

  const refreshToken = sessionStorage.getItem('shaadi-refresh-token');
  if (!refreshToken) {
    sessionStorage.removeItem('shaadi-id-token');
    updateToken(null);
    return response;
  }
  const refreshResponse = await fetch(`${AUTH_DOMAIN}/oauth2/token`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
    body: new URLSearchParams({
      grant_type: 'refresh_token',
      client_id: COGNITO_CLIENT_ID,
      refresh_token: refreshToken,
    }),
  });
  const refreshed = await refreshResponse.json();
  if (!refreshResponse.ok || !refreshed.id_token) {
    sessionStorage.removeItem('shaadi-id-token');
    sessionStorage.removeItem('shaadi-refresh-token');
    updateToken(null);
    return response;
  }
  sessionStorage.setItem('shaadi-id-token', refreshed.id_token);
  updateToken(refreshed.id_token);
  response = await request(refreshed.id_token);
  return response;
};

export default function App() {
  const [guests, setGuests] = useState([]);
  const [result, setResult] = useState(null);
  const [liveStateLoaded, setLiveStateLoaded] = useState(false);
  const [showGuestForm, setShowGuestForm] = useState(false);
  const [guestDraft, setGuestDraft] = useState({
    name: '',
    family: '',
    diet: 'Veg',
    elderly: false,
    wheelchair: false,
    conflict_with: [],
  });
  const [constraints, setConstraints] = useState(DEFAULT_CONSTRAINTS);
  const [view, setView] = useState('plan'); // plan | tables | guests
  const [selectedTableId, setSelectedTableId] = useState('T1');
  const [search, setSearch] = useState('');
  const [lastBanner, setLastBanner] = useState('');
  const [authToken, setAuthToken] = useState(() => (
    LOCAL_API ? 'local-development' : sessionStorage.getItem('shaadi-id-token')
  ));
  const [authLoading, setAuthLoading] = useState(true);
  const [authError, setAuthError] = useState('');
  const [syncStatus, setSyncStatus] = useState('connecting');
  const stateVersion = useRef(0);
  const pendingWrites = useRef(0);
  const stateLoaded = useRef(false);

  const isSyncReady = syncStatus === 'connected';
  const selectedTable = result?.tables.find((t) => t.id === selectedTableId) || result?.tables[0];
  const authHeaders = LOCAL_API ? {} : { Authorization: `Bearer ${authToken}` };

  useEffect(() => {
    let active = true;
    const completeLogin = async () => {
      try {
        const params = new URLSearchParams(window.location.search);
        const error = params.get('error_description') || params.get('error');
        if (error) {
          throw new Error(error);
        }
        const code = params.get('code');
        if (!code) return;
        const callbackState = params.get('state');
        const expectedState = sessionStorage.getItem('shaadi-oauth-state');
        const verifier = sessionStorage.getItem('shaadi-pkce-verifier');
        if (!callbackState || callbackState !== expectedState || !verifier) {
          throw new Error('Sign-in verification failed. Please sign in again.');
        }
        const response = await fetch(`${AUTH_DOMAIN}/oauth2/token`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
          body: new URLSearchParams({
            grant_type: 'authorization_code',
            client_id: COGNITO_CLIENT_ID,
            code,
            redirect_uri: AUTH_REDIRECT_URI,
            code_verifier: verifier,
          }),
        });
        const payload = await response.json();
        if (!response.ok || !payload.id_token) {
          throw new Error(payload.error_description || 'Could not complete sign-in.');
        }
        sessionStorage.setItem('shaadi-id-token', payload.id_token);
        if (payload.refresh_token) sessionStorage.setItem('shaadi-refresh-token', payload.refresh_token);
        sessionStorage.removeItem('shaadi-pkce-verifier');
        sessionStorage.removeItem('shaadi-oauth-state');
        if (active) setAuthToken(payload.id_token);
      } catch (error) {
        if (active) setAuthError(error.message);
      } finally {
        window.history.replaceState({}, document.title, window.location.pathname);
        if (active) setAuthLoading(false);
      }
    };
    completeLogin();
    return () => {
      active = false;
    };
  }, []);

  const applyLiveState = (liveState) => {
    setGuests(Array.isArray(liveState.guests) ? liveState.guests : []);
    setConstraints({ ...DEFAULT_CONSTRAINTS, ...liveState.constraints });
    setResult(liveState.result);
    stateVersion.current = Number(liveState.version || 0);
    stateLoaded.current = true;
    setLiveStateLoaded(true);
  };

  useEffect(() => {
    if ((!authToken && !LOCAL_API) || !AUTH_CONFIGURED) return undefined;
    let active = true;
    const syncState = async () => {
      if (pendingWrites.current) return;
      try {
        const response = await fetchWithAuth(STATE_URL, { headers: authHeaders }, authToken, setAuthToken);
        const liveState = await response.json();
        if (!response.ok) {
          throw new Error(liveState.error || liveState.detail || `State request failed (${response.status})`);
        }
        if (!active || pendingWrites.current) return;
        const version = Number(liveState.version || 0);
        if (!stateLoaded.current || version > stateVersion.current) applyLiveState(liveState);
        if (active) setSyncStatus('connected');
      } catch (error) {
        if (active) {
          setSyncStatus('offline');
          setLastBanner(`Live state unavailable: ${error.message}`);
        }
      }
    };
    syncState();
    const intervalId = window.setInterval(syncState, 2000);
    return () => {
      active = false;
      window.clearInterval(intervalId);
    };
  }, [authToken]);

  const persistPlan = async (nextGuests, nextConstraints, previousAssignments) => {
    pendingWrites.current += 1;
    setSyncStatus('syncing');
    try {
      const response = await fetchWithAuth(`${API_ROOT}/solve`, {
        method: 'POST',
        headers: {
          ...authHeaders,
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({
          event_id: EVENT_ID,
          constraints: nextConstraints,
          guests: nextGuests,
          previous_assignments: previousAssignments,
          expected_version: stateVersion.current,
        }),
      }, authToken, setAuthToken);
      const payload = await response.json();
      if (!response.ok) {
        if (response.status === 409) {
          const currentResponse = await fetchWithAuth(STATE_URL, { headers: authHeaders }, authToken, setAuthToken);
          if (currentResponse.ok) applyLiveState(await currentResponse.json());
          throw new Error('Another user changed this event. The latest plan was refreshed; retry your change.');
        }
        throw new Error(payload.error || payload.detail || `Save failed (${response.status})`);
      }
      const stateResponse = await fetchWithAuth(STATE_URL, { headers: authHeaders }, authToken, setAuthToken);
      if (!stateResponse.ok) throw new Error(`Saved, but state refresh failed (${stateResponse.status})`);
      applyLiveState(await stateResponse.json());
      setSyncStatus('connected');
      return true;
    } catch (error) {
      setSyncStatus('offline');
      setLastBanner(`Live save failed: ${error.message}`);
      return false;
    } finally {
      pendingWrites.current -= 1;
    }
  };

  const toggleConstraint = async (key) => {
    const nextConstraints = { ...constraints, [key]: !constraints[key] };
    if (await persistPlan(guests, nextConstraints, result.assignments)) {
      setLastBanner(`Updated constraint: ${key.replace(/_/g, ' ')}`);
    }
  };

  const handleAddGuest = async (event) => {
    event.preventDefault();
    if (!guestDraft.name.trim() || !guestDraft.family.trim()) return;

    const newGuest = {
      id: crypto.randomUUID(),
      name: guestDraft.name.trim(),
      family: guestDraft.family.trim(),
      elderly: guestDraft.elderly,
      wheelchair: guestDraft.wheelchair,
      diet: guestDraft.diet,
      conflict_with: guestDraft.conflict_with,
      rsvp: 'confirmed',
    };
    const nextGuests = [...guests, newGuest];
    if (await persistPlan(nextGuests, constraints, result.assignments)) {
      setGuestDraft({ name: '', family: '', diet: 'Veg', elderly: false, wheelchair: false, conflict_with: [] });
      setShowGuestForm(false);
      setLastBanner(`Added ${newGuest.name} and re-solved.`);
    }
  };

  const handleRemoveGuest = async (guestId) => {
    const nextGuests = guests
      .filter((guest) => guest.id !== guestId)
      .map((guest) => ({
        ...guest,
        conflict_with: (guest.conflict_with || []).filter((id) => id !== guestId),
      }));
    if (await persistPlan(nextGuests, constraints, result.assignments)) {
      setLastBanner('Guest removed and seating re-solved live.');
    }
  };

  const handleClearGuests = async () => {
    if (await persistPlan([], constraints, {})) setLastBanner('All live guest data cleared.');
  };

  const beginLogin = async () => {
    const verifier = randomBase64Url(32);
    const state = randomBase64Url(16);
    const challenge = toBase64Url(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(verifier)));
    sessionStorage.setItem('shaadi-pkce-verifier', verifier);
    sessionStorage.setItem('shaadi-oauth-state', state);
    const authorizeUrl = new URL(`${AUTH_DOMAIN}/oauth2/authorize`);
    authorizeUrl.search = new URLSearchParams({
      response_type: 'code',
      client_id: COGNITO_CLIENT_ID,
      redirect_uri: AUTH_REDIRECT_URI,
      scope: 'openid email',
      state,
      code_challenge_method: 'S256',
      code_challenge: challenge,
    });
    window.location.assign(authorizeUrl);
  };

  const signOut = () => {
    sessionStorage.removeItem('shaadi-id-token');
    sessionStorage.removeItem('shaadi-refresh-token');
    setAuthToken(null);
    setLiveStateLoaded(false);
    stateLoaded.current = false;
    const logoutUrl = new URL(`${AUTH_DOMAIN}/logout`);
    logoutUrl.search = new URLSearchParams({
      client_id: COGNITO_CLIENT_ID,
      logout_uri: AUTH_REDIRECT_URI,
    });
    window.location.assign(logoutUrl);
  };

  const filteredGuests = useMemo(() => {
    const q = search.trim().toLowerCase();
    return guests
      .filter((g) => !q || g.name.toLowerCase().includes(q) || g.family.toLowerCase().includes(q) || g.diet.toLowerCase().includes(q));
  }, [guests, search]);

  if (authLoading) {
    return <div className="connection-screen">Checking secure sign-in…</div>;
  }

  if (!AUTH_CONFIGURED) {
    return (
      <div className="connection-screen">
        <h1>Live event setup required</h1>
        <p>{LOCAL_API
          ? 'Configure VITE_API_URL and VITE_EVENT_ID to connect to the local persistent API.'
          : 'Configure VITE_API_URL, VITE_EVENT_ID, VITE_COGNITO_DOMAIN, and VITE_COGNITO_CLIENT_ID to connect to the authenticated API.'}</p>
        {authError && <p role="alert">{authError}</p>}
      </div>
    );
  }

  if (!authToken && !LOCAL_API) {
    return (
      <div className="connection-screen">
        <h1>Shaadi Seating Solver</h1>
        <p>Sign in with the account assigned to event <strong>{EVENT_ID}</strong>. Access is restricted to that event.</p>
        {authError && <p role="alert">{authError}</p>}
        <button className="resolve-btn login-btn" onClick={beginLogin}>
          <LogIn size={16} /> Sign in securely
        </button>
      </div>
    );
  }

  if (!liveStateLoaded || !result) {
    return (
      <div className="connection-screen">
        <h1>{syncStatus === 'offline' ? 'Live service unavailable' : 'Loading live event…'}</h1>
        <p>{lastBanner || 'Connecting to the event API and loading its persisted seating state.'}</p>
        {syncStatus === 'offline' && (
          <button className="small-btn" onClick={() => window.location.reload()}>Retry connection</button>
        )}
        {!LOCAL_API && <button className="small-btn" onClick={signOut}>Sign out</button>}
      </div>
    );
  }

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
        <div className={`team-pill sync-${syncStatus}`}>
          <span className="sync-dot" />
          {syncStatus === 'connected' ? 'Live sync' : syncStatus === 'syncing' ? 'Saving…' : syncStatus === 'connecting' ? 'Connecting…' : 'Sync offline'}
        </div>
        {!LOCAL_API && (
          <button className="small-btn" onClick={signOut} title="Sign out of this event">
            <LogOut size={14} /> Sign out
          </button>
        )}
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
                    disabled={!isSyncReady}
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
                <button type="button" className="small-btn" disabled={!isSyncReady} onClick={() => setShowGuestForm((shown) => !shown)}>
                  {showGuestForm ? 'Cancel' : 'Add Guest'}
                </button>
                {guests.length > 0 && (
                  <button type="button" className="small-btn danger" disabled={!isSyncReady} onClick={handleClearGuests}>Clear All</button>
                )}
              </div>
              {showGuestForm && (
                <form className="guest-form" onSubmit={handleAddGuest}>
                  <input
                    required
                    disabled={!isSyncReady}
                    value={guestDraft.name}
                    onChange={(event) => setGuestDraft((draft) => ({ ...draft, name: event.target.value }))}
                    placeholder="Guest name"
                  />
                  <input
                    required
                    disabled={!isSyncReady}
                    value={guestDraft.family}
                    onChange={(event) => setGuestDraft((draft) => ({ ...draft, family: event.target.value }))}
                    placeholder="Family"
                  />
                  <select
                    disabled={!isSyncReady}
                    value={guestDraft.diet}
                    onChange={(event) => setGuestDraft((draft) => ({ ...draft, diet: event.target.value }))}
                  >
                    <option>Veg</option>
                    <option>Non-Veg</option>
                    <option>Jain</option>
                  </select>
                  <label><input type="checkbox" disabled={!isSyncReady} checked={guestDraft.elderly} onChange={(event) => setGuestDraft((draft) => ({ ...draft, elderly: event.target.checked }))} /> Elder</label>
                  <label><input type="checkbox" disabled={!isSyncReady} checked={guestDraft.wheelchair} onChange={(event) => setGuestDraft((draft) => ({ ...draft, wheelchair: event.target.checked }))} /> Wheelchair</label>
                  {guests.length > 0 && (
                    <label className="conflict-select">
                      Conflicts
                      <select
                        multiple
                        disabled={!isSyncReady}
                        value={guestDraft.conflict_with}
                        onChange={(event) => setGuestDraft((draft) => ({
                          ...draft,
                          conflict_with: Array.from(event.target.selectedOptions, (option) => option.value),
                        }))}
                      >
                        {guests.map((guest) => <option key={guest.id} value={guest.id}>{guest.name}</option>)}
                      </select>
                    </label>
                  )}
                  <button type="submit" className="small-btn" disabled={!isSyncReady}>Save & Solve</button>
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
                        <td><button type="button" className="row-remove" disabled={!isSyncReady} onClick={() => handleRemoveGuest(g.id)}>Remove</button></td>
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
              <span>Elders, wheelchair access, guest conflicts</span>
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
              <li>Conflict pairs: <b>{result.insights.conflicts_separated}/{result.insights.conflict_pairs}</b> separated</li>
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
