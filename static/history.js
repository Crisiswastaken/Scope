// Scope — History / PRD Viewer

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
    console.error('Failed to load sessions:', e);
    sessionItemsEl.innerHTML = '<div class="prd-empty" style="padding:20px; font-size: 11px;">Failed to load sessions</div>';
  }
}

function renderSessionList() {
  if (sessions.length === 0) {
    sessionItemsEl.innerHTML = '<div class="prd-empty" style="padding:30px 20px; font-size: 11px;">No sessions yet — start a voice session first</div>';
    return;
  }

  sessionItemsEl.innerHTML = sessions.map(s => {
    const time = s.created_at ? new Date(s.created_at) : null;
    const timeStr = time ? time.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) : '';
    const dateStr = time ? time.toLocaleDateString([], { month: 'short', day: 'numeric' }) : '';
    const name = s.feature_name || 'Untitled Session';
    const effort = s.effort_estimate || '';
    const active = s.id === activeSessionId ? ' active' : '';

    // Truncate feature name for display
    const displayName = name.length > 50 ? name.substring(0, 50) + '...' : name;

    return `
      <div class="session-item${active}" data-id="${s.id}" onclick="selectSession('${s.id}')">
        <div class="session-time">${dateStr} ${timeStr}</div>
        <div class="session-name">${escapeHtml(displayName)}</div>
        ${effort ? `<div class="session-effort">Effort: ${escapeHtml(effort)}</div>` : ''}
      </div>
    `;
  }).join('');
}

async function selectSession(sessionId) {
  activeSessionId = sessionId;
  renderSessionList();

  // Show loading state
  prdViewerEl.innerHTML = '<div class="prd-empty">Loading PRD...</div>';

  try {
    const resp = await fetch(`/api/prd/${sessionId}`);
    if (!resp.ok) {
      prdViewerEl.innerHTML = '<div class="prd-empty">PRD not found</div>';
      return;
    }
    const data = await resp.json();
    renderPRD(data);
  } catch (e) {
    console.error('Failed to load PRD:', e);
    prdViewerEl.innerHTML = '<div class="prd-empty">Failed to load PRD</div>';
  }
}

function renderPRD(data) {
  const prd = data.prd_markdown || 'No PRD content';
  const featureName = data.feature_name || 'Untitled';

  // Basic markdown rendering
  const rendered = renderMarkdown(prd);

  prdViewerEl.innerHTML = `
    <div class="prd-content">${rendered}</div>
    <div class="prd-actions">
      <button class="btn download" onclick="downloadPRD('${escapeAttr(data.session_id)}', '${escapeAttr(featureName)}')">
        ↓ DOWNLOAD .MD
      </button>
    </div>
  `;
}

function renderMarkdown(md) {
  if (!md) return '';

  let html = escapeHtml(md);

  // Headers
  html = html.replace(/^### (.+)$/gm, '<h3>$1</h3>');
  html = html.replace(/^## (.+)$/gm, '<h2>$1</h2>');
  html = html.replace(/^# (.+)$/gm, '<h1>$1</h1>');

  // Bold
  html = html.replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>');

  // Italic
  html = html.replace(/\*(.+?)\*/g, '<em>$1</em>');

  // Checkboxes
  html = html.replace(/- \[ \] /g, '☐ ');
  html = html.replace(/- \[x\] /gi, '☑ ');

  // Bullet lists
  html = html.replace(/^- (.+)$/gm, '• $1');

  // Line breaks
  html = html.replace(/\n/g, '<br>');

  return html;
}

function downloadPRD(sessionId, featureName) {
  fetch(`/api/prd/${sessionId}`)
    .then(r => {
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      return r.json();
    })
    .then(data => {
      const blob = new Blob([data.prd_markdown || ''], { type: 'text/markdown' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      const safeName = (featureName || 'prd').replace(/[^a-zA-Z0-9_-]/g, '_').substring(0, 50);
      a.href = url;
      a.download = `${safeName}.md`;
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      URL.revokeObjectURL(url);
    })
    .catch(e => console.error('Download failed:', e));
}

function escapeHtml(str) {
  if (!str) return '';
  const div = document.createElement('div');
  div.textContent = str;
  return div.innerHTML;
}

function escapeAttr(str) {
  if (!str) return '';
  return str.replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}

// Init
loadSessions();