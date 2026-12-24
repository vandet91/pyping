// Shared by every page: API calls, dates, toasts, charts and the live header.

function asDate(ts) {
  // The API sends UTC without a timezone.
  const s = ts.toString();
  return new Date(/Z$|[+-]\d\d:\d\d$/.test(s) ? s : s + 'Z');
}
function formatDate(ts) { return ts ? asDate(ts).toLocaleString() : '—'; }
function formatDateShort(ts) { return ts ? asDate(ts).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) : '—'; }
function formatMs(ms) { return ms === null || ms === undefined ? '—' : (ms < 10 ? ms.toFixed(1) : Math.round(ms)) + 'ms'; }
function formatPct(p) { return p === null || p === undefined ? '—' : p + '%'; }
function formatDuration(seconds) {
  const s = Math.max(0, Math.floor(seconds));
  if (s < 60) return s + 's';
  if (s < 3600) return Math.floor(s / 60) + 'm ' + (s % 60) + 's';
  if (s < 86400) return Math.floor(s / 3600) + 'h ' + Math.floor(s % 3600 / 60) + 'm';
  return Math.floor(s / 86400) + 'd ' + Math.floor(s % 86400 / 3600) + 'h';
}

function updateClock() {
  const el = document.getElementById('clock');
  if (el) el.textContent = new Date().toLocaleTimeString();
}
updateClock(); setInterval(updateClock, 1000);

function getToken() { return localStorage.getItem('pyping_token'); }
function isAdmin() { return localStorage.getItem('pyping_role') === 'admin'; }
function setRole(role) {
  localStorage.setItem('pyping_role', role);
  document.documentElement.setAttribute('data-role', role);
}
function logout() {
  ['pyping_token', 'pyping_email', 'pyping_role'].forEach(k => localStorage.removeItem(k));
  window.location.href = '/login';
}

let _toastTimer;
function toast(msg, type) {
  const el = document.getElementById('toast');
  el.textContent = msg;
  el.className = 'show ' + (type || '');
  clearTimeout(_toastTimer);
  _toastTimer = setTimeout(() => { el.className = ''; }, 4000);
}

let _fetchCount = 0;
function _setFetching(active) {
  _fetchCount = Math.max(0, _fetchCount + (active ? 1 : -1));
  const bar = document.getElementById('page-progress');
  if (bar) bar.style.opacity = _fetchCount > 0 ? '1' : '0';
}

function errorText(data) {
  // Validation errors arrive as a list of {loc, msg}.
  if (Array.isArray(data?.detail)) {
    return data.detail.map(e => e.loc[e.loc.length - 1] + ': ' + e.msg.replace(/^Value error, /, '')).join('; ');
  }
  return data?.detail || data?.message || 'Request failed';
}

// Returns the parsed response, or null after showing the error. quiet: background refresh, no progress bar or toast.
async function apiFetch(url, { quiet = false, ...opts } = {}) {
  const token = getToken();
  const headers = {
    'Content-Type': 'application/json',
    ...(token ? { Authorization: 'Bearer ' + token } : {}),
    ...opts.headers,
  };
  if (!quiet) _setFetching(true);
  try {
    const res = await fetch(url, { ...opts, headers });
    if (res.status === 401) { window.location.href = '/login'; return null; }
    const data = await res.json().catch(() => null);
    if (!res.ok) {
      if (!quiet) toast(errorText(data), 'error');
      return null;
    }
    return data;
  } catch (e) {
    if (!quiet) toast('Cannot reach the PyPing server', 'error');
    return null;
  } finally {
    if (!quiet) _setFetching(false);
  }
}

async function downloadFile(url, filename) {
  const res = await fetch(url, { headers: { Authorization: 'Bearer ' + getToken() } });
  if (!res.ok) { toast('Export failed (' + res.status + ')', 'error'); return; }
  const href = URL.createObjectURL(await res.blob());
  const a = document.createElement('a');
  a.href = href; a.download = filename;
  document.body.appendChild(a); a.click(); a.remove();
  URL.revokeObjectURL(href);
}

// ── Charts ────────────────────────────────────────────────────────────────

// Average response per time bucket. Buckets without a reply stay empty instead of dropping to zero.
function drawResponseChart(canvas, history, previous) {
  if (previous) previous.destroy();
  const dark = document.body.classList.contains('dark-mode');
  const ink = dark ? '#b4b6c2' : '#5d6068', grid = dark ? '#3a3a3a' : '#e6e6e6', line = dark ? '#5bb8f5' : '#0b68a8';
  const lonely = i => history[i - 1]?.avg_ms == null && history[i + 1]?.avg_ms == null;
  return new Chart(canvas, {
    type: 'line',
    data: {
      labels: history.map(h => formatDateShort(h.ts)),
      datasets: [{
        data: history.map(h => h.avg_ms), borderColor: line, backgroundColor: line, borderWidth: 2,
        stepped: 'middle', spanGaps: false,
        pointRadius: history.map((h, i) => lonely(i) ? 4 : 0), pointHoverRadius: 5,
      }],
    },
    options: {
      responsive: true, maintainAspectRatio: false, animation: false,
      interaction: { mode: 'index', intersect: false },
      plugins: {
        legend: { display: false },
        tooltip: { displayColors: false, callbacks: { label: c => 'Average ' + formatMs(c.parsed.y) } },
      },
      scales: {
        y: { beginAtZero: true, border: { display: false }, grid: { color: grid }, ticks: { color: ink, maxTicksLimit: 5, callback: v => v + ' ms' } },
        x: { grid: { display: false }, ticks: { color: ink, maxTicksLimit: 8, maxRotation: 0 } },
      },
    },
  });
}

function stripClass(b) { return !b.total ? '' : !b.offline ? 'up' : !b.online ? 'down' : 'part'; }
function stripTitle(b) {
  return formatDateShort(b.ts) + ' — ' + (b.total ? b.online + ' of ' + b.total + ' checks answered' : 'no checks');
}

// ── Header and sidebar state ──────────────────────────────────────────────

async function loadCurrentUser() {
  const me = await apiFetch('/api/v1/users/me', { quiet: true });
  if (!me) return;
  const role = (me.role || 'viewer').replace('UserRole.', '');
  localStorage.setItem('pyping_email', me.email || '');
  setRole(role);
  const scope = document.documentElement._x_dataStack?.[0];
  if (scope) { scope.userEmail = me.email; scope.userRole = role; }
}

async function refreshChrome() {
  if (document.hidden) return;
  const [sched, open] = await Promise.all([
    apiFetch('/api/v1/scheduler/status', { quiet: true }),
    apiFetch('/api/v1/incidents?state=open&page_size=1', { quiet: true }),
  ]);
  const chip = document.getElementById('autoping-chip');
  if (chip && sched) {
    chip.textContent = sched.data.running ? '■ AUTO PING ON' : '□ AUTO PING OFF';
    chip.classList.toggle('live', sched.data.running);
  }
  const count = document.getElementById('open-incidents');
  if (count && open) { count.textContent = open.pagination.total; count.hidden = !open.pagination.total; }
}

if (document.getElementById('sidebar')) {
  if (!getToken()) window.location.href = '/login';
  else { loadCurrentUser(); refreshChrome(); setInterval(refreshChrome, 30000); }
}
