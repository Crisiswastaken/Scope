const sessionItemsEl = document.getElementById('sessionItems');
const prdViewerEl = document.getElementById('prdViewer');

let sessions = [];
let activeSessionId = null;

async function loadSessions() {
  try {
    const resp = await fetch('/api/sessions');
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
    const data = await resp.json();
    sessions = data.sessions || [];
    renderSessionList();
  } catch (e) {
    sessionItemsEl.innerHTML = '<div class="prd-empty">Failed to load sessions</div>';
  }
}

function renderSessionList() {
  if (!sessions.length) {
    sessionItemsEl.innerHTML = '<div class="prd-empty">No sessions yet - start a voice session first</div>';
    return;
  }

  sessionItemsEl.innerHTML = sessions.map((session) => {
    const time = session.created_at ? new Date(session.created_at) : null;
    const timestamp = time ? `${time.toLocaleDateString()} ${time.toLocaleTimeString()}` : '';
    const name = session.feature_name || 'Untitled Session';
    const effort = session.effort_estimate || '';
    const active = session.id === activeSessionId ? ' active' : '';
    return `
      <div class="session-item${active}" data-id="${escapeAttr(session.id)}">
        <div class="session-time">${escapeHtml(timestamp)}</div>
        <div class="session-name">${escapeHtml(name)}</div>
        ${effort ? `<div class="session-effort">Effort: ${escapeHtml(effort)}</div>` : ''}
      </div>
    `;
  }).join('');

  sessionItemsEl.querySelectorAll('.session-item').forEach((item) => {
    item.addEventListener('click', () => selectSession(item.dataset.id));
  });
}

async function selectSession(sessionId) {
  activeSessionId = sessionId;
  renderSessionList();
  prdViewerEl.innerHTML = '<div class="prd-empty">Loading PRD...</div>';

  try {
    const resp = await fetch(`/api/prd/${encodeURIComponent(sessionId)}`);
    if (!resp.ok) {
      prdViewerEl.innerHTML = '<div class="prd-empty">PRD not found</div>';
      return;
    }
    renderPRD(await resp.json());
  } catch (_) {
    prdViewerEl.innerHTML = '<div class="prd-empty">Failed to load PRD</div>';
  }
}

function renderPRD(data) {
  const prd = data.prd_markdown || 'No PRD content';
  const featureName = data.feature_name || 'prd';
  prdViewerEl.innerHTML = `
    <pre class="prd-content"></pre>
    <div class="prd-actions">
      <button class="btn download" id="downloadBtn">DOWNLOAD .MD</button>
    </div>
  `;
  prdViewerEl.querySelector('.prd-content').textContent = prd;
  prdViewerEl.querySelector('#downloadBtn').addEventListener('click', () => {
    downloadPRD(data.session_id, featureName);
  });
}

async function downloadPRD(sessionId, featureName) {
  const resp = await fetch(`/api/prd/${encodeURIComponent(sessionId)}`);
  if (!resp.ok) return;
  const data = await resp.json();
  const blob = new Blob([data.prd_markdown || ''], { type: 'text/markdown' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  const safeName = (featureName || 'prd').replace(/[^a-zA-Z0-9_-]/g, '_').slice(0, 50);
  a.href = url;
  a.download = `${safeName || 'prd'}.md`;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

function escapeHtml(str) {
  const div = document.createElement('div');
  div.textContent = str || '';
  return div.innerHTML;
}

function escapeAttr(str) {
  return String(str || '').replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}

loadSessions();
