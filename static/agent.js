// Scope — Voice Agent Frontend
// Handles: WebSocket, mic capture, waveform visualizer, transcript, badges

const WS_URL = `ws://${location.host}/ws/conversation`;

// ===== DOM Elements =====
const blobDisplay = document.getElementById('blobDisplay');
const waveBars = blobDisplay.querySelectorAll('.wave-bar');
const transcriptEl = document.getElementById('transcript');
const recordBtn = document.getElementById('recordBtn');
const endSessionBtn = document.getElementById('endSessionBtn');
const statusBar = document.getElementById('statusBar');
const projectNameEl = document.getElementById('projectName');
const indexMetaEl = document.getElementById('indexMeta');
const statusTitle = document.getElementById('statusTitle');
const instructionText = document.getElementById('instructionText');
const statusDot = document.getElementById('statusDot');
const liveDot = document.getElementById('liveDot');
const liveText = document.getElementById('liveText');
const sessionModal = document.getElementById('sessionModal');
const restartBtn = document.getElementById('restartBtn');
const viewTranscriptBtn = document.getElementById('viewTranscriptBtn');
const summaryDuration = document.getElementById('summaryDuration');
const summaryInteractions = document.getElementById('summaryInteractions');

// ===== State =====
let ws = null;
let mediaRecorder = null;
let audioChunks = [];
let isRecording = false;
let blobState = 'idle'; // idle | listening | speaking | loading
let animationId = null;
let speakTriggerCount = 0;
let elapsedSeconds = 0;
let timerInterval = null;
let sessionEnded = false;
let currentSessionId = null;

// Audio playback — reuse single context
let audioCtx = null;
let audioQueue = [];
let isPlayingAudio = false;

function getAudioContext() {
  if (!audioCtx || audioCtx.state === 'closed') {
    audioCtx = new (window.AudioContext || window.webkitAudioContext)();
  }
  if (audioCtx.state === 'suspended') {
    audioCtx.resume();
  }
  return audioCtx;
}

// ===== Waveform Visualizer =====
let phase = 0;
const barCount = waveBars.length;
const centerIdx = Math.floor(barCount / 2);

function updateVisualizer() {
  if (sessionEnded) return;

  const isActive = blobState === 'speaking' || blobState === 'listening';
  const speed = isActive ? 0.3 : 0.06;
  phase += speed;

  const intensity = isActive ? 1.0 : 0.12;

  for (let i = 0; i < barCount; i++) {
    const distFromCenter = Math.abs(i - centerIdx);
    const distRatio = distFromCenter / centerIdx;

    // Base height decreases from center
    const baseH = isActive
      ? 60 - distFromCenter * 8
      : 14 - distFromCenter * 1.5;

    // Wave offset per bar creates a ripple effect
    const waveOffset = i * 0.6;
    const wave1 = Math.sin(phase * 1.8 + waveOffset) * (25 * intensity);
    const wave2 = Math.cos(phase * 2.6 + waveOffset * 1.3) * (12 * intensity);
    const noise = (Math.random() - 0.5) * (8 * intensity);

    const height = Math.max(4, baseH + wave1 + wave2 + noise);
    waveBars[i].style.height = `${height}px`;
  }

  animationId = requestAnimationFrame(updateVisualizer);
}

function setVisualizerState(state) {
  const isActive = state === 'speaking' || state === 'listening';
  waveBars.forEach((bar, i) => {
    const distFromCenter = Math.abs(i - centerIdx);
    bar.classList.toggle('active', isActive);
    bar.classList.toggle('dim', !isActive && distFromCenter > 1);
    if (isActive) {
      bar.classList.remove('dim');
    }
  });
}

// ===== UI State Transitions =====
function setBlobState(state, extra) {
  blobState = state;
  setVisualizerState(state);

  switch (state) {
    case 'idle':
      statusTitle.textContent = 'LISTENING';
      statusTitle.className = 'status-title';
      statusDot.className = 'status-dot';
      instructionText.innerHTML = 'Speak now or press <span class="key-hint">SPACE</span> to talk';
      break;

    case 'listening':
      statusTitle.textContent = 'RECORDING';
      statusTitle.className = 'status-title speaking';
      statusDot.className = 'status-dot active';
      instructionText.innerHTML = 'Listening... Release <span class="key-hint">SPACE</span> when finished';
      break;

    case 'speaking':
      statusTitle.textContent = 'SPEAKING';
      statusTitle.className = 'status-title speaking';
      statusDot.className = 'status-dot active';
      instructionText.textContent = 'Agent is responding...';
      break;

    case 'loading':
      statusTitle.textContent = 'PROCESSING';
      statusTitle.className = 'status-title processing';
      statusDot.className = 'status-dot';
      instructionText.textContent = extra ? `Fetching module: ${extra}...` : 'Processing...';
      break;
  }
}

// ===== Connection Status =====
function setConnectionStatus(status) {
  liveDot.className = `live-dot ${status}`;
  liveText.className = `live-text ${status}`;

  switch (status) {
    case 'connected':
      liveText.textContent = 'LIVE';
      liveDot.className = 'live-dot';
      liveText.className = 'live-text';
      break;
    case 'connecting':
      liveText.textContent = 'CONNECTING';
      break;
    case 'disconnected':
      liveText.textContent = 'OFFLINE';
      break;
  }
}

// ===== Timer =====
function formatTime(seconds) {
  const mins = Math.floor(seconds / 60).toString().padStart(2, '0');
  const secs = (seconds % 60).toString().padStart(2, '0');
  return `${mins}:${secs}`;
}

function startTimer() {
  stopTimer();
  timerInterval = setInterval(() => {
    elapsedSeconds++;
  }, 1000);
}

function stopTimer() {
  if (timerInterval) {
    clearInterval(timerInterval);
    timerInterval = null;
  }
}

// ===== Toast Notification =====
function showNotification(message) {
  const toast = document.createElement('div');
  toast.className = 'toast';
  toast.textContent = message;
  document.body.appendChild(toast);

  requestAnimationFrame(() => {
    toast.classList.add('visible');
  });

  setTimeout(() => {
    toast.classList.remove('visible');
    setTimeout(() => toast.remove(), 300);
  }, 2500);
}

// ===== Transcript =====
function addTranscriptLine(role, text, verdict) {
  const line = document.createElement('div');
  line.className = `transcript-line ${role}`;

  // Badge (for agent messages with verdict)
  if (role === 'agent' && verdict && verdict !== 'neutral') {
    const badge = document.createElement('span');
    badge.className = `badge ${verdict}`;
    const badges = {
      feasible: '✅ FEASIBLE',
      risky: '⚠ RISKY',
      blocked: '❌ BLOCKED',
    };
    badge.textContent = badges[verdict] || '';
    if (badge.textContent) line.appendChild(badge);
  }

  // Label
  const label = document.createElement('span');
  label.className = 'label';
  label.textContent = role === 'user' ? 'USR' : 'AGT';
  line.appendChild(label);

  // Content
  const content = document.createElement('span');
  content.className = 'content';
  content.textContent = text;
  line.appendChild(content);

  transcriptEl.appendChild(line);
  transcriptEl.scrollTop = transcriptEl.scrollHeight;
}

function addToolCallLine(moduleName) {
  const line = document.createElement('div');
  line.className = 'transcript-line tool-call';
  line.textContent = `↳ fetching module: ${moduleName}...`;
  transcriptEl.appendChild(line);
  transcriptEl.scrollTop = transcriptEl.scrollHeight;
}

// ===== Audio Playback =====
async function playAudioBlob(blob) {
  audioQueue.push(blob);
  if (!isPlayingAudio) {
    processAudioQueue();
  }
}

async function processAudioQueue() {
  if (audioQueue.length === 0) {
    isPlayingAudio = false;
    // Return to idle after all audio finishes
    if (blobState === 'speaking') {
      setBlobState('idle');
    }
    return;
  }

  isPlayingAudio = true;
  setBlobState('speaking');

  const blob = audioQueue.shift();
  const ctx = getAudioContext();

  try {
    const arrayBuffer = await blob.arrayBuffer();
    const audioBuffer = await ctx.decodeAudioData(arrayBuffer);
    const source = ctx.createBufferSource();
    source.buffer = audioBuffer;
    source.connect(ctx.destination);

    source.onended = () => {
      processAudioQueue();
    };

    source.start();
  } catch (e) {
    console.warn('Audio decode failed, skipping:', e);
    processAudioQueue();
  }
}

// ===== WebSocket =====
function connectWebSocket() {
  setConnectionStatus('connecting');
  statusBar.textContent = 'connecting...';
  ws = new WebSocket(WS_URL);

  ws.onopen = () => {
    setConnectionStatus('connected');
    statusBar.textContent = 'connected — ready';
    recordBtn.disabled = false;
    setBlobState('idle');
    startTimer();
    showNotification('SESSION INITIALIZED');
  };

  ws.onmessage = async (event) => {
    // Binary message = audio
    if (event.data instanceof Blob) {
      await playAudioBlob(event.data);
      return;
    }

    // JSON message
    try {
      const msg = JSON.parse(event.data);
      handleEvent(msg);
    } catch (e) {
      console.error('Failed to parse WS message:', e);
    }
  };

  ws.onclose = () => {
    setConnectionStatus('disconnected');
    statusBar.textContent = 'disconnected';
    recordBtn.disabled = true;
  };

  ws.onerror = (err) => {
    setConnectionStatus('disconnected');
    statusBar.textContent = 'connection error';
    statusBar.classList.add('error');
    console.error('WebSocket error:', err);
  };
}

function handleEvent(msg) {
  switch (msg.type) {
    case 'transcript':
      if (msg.role === 'user') {
        const impactContainer = document.getElementById('impact-container');
        if (impactContainer) {
          impactContainer.innerHTML = '';
          impactContainer.style.display = 'none';
        }
        addTranscriptLine('user', msg.text);
        setBlobState('loading'); // Processing user input
        statusBar.textContent = 'processing...';
      } else {
        addTranscriptLine('agent', msg.text, msg.verdict);
        // Don't set idle here — audio playback will handle that
        if (!isPlayingAudio) {
          setBlobState('idle');
        }
        statusBar.textContent = 'connected — ready';
      }
      break;

    case 'tool_call':
      addToolCallLine(msg.module);
      setBlobState('loading', msg.module);
      statusBar.textContent = `fetching: ${msg.module}...`;
      break;

    case 'impact_chain':
      renderImpactChain(msg.impact_map, msg.verdict);
      break;

    case 'index_status':
      handleIndexStatus(msg.status, msg.message);
      break;

    case 'session_end':
      currentSessionId = msg.session_id;
      statusBar.textContent = 'generating PRD...';
      setBlobState('loading');
      if (msg.session_id) {
        generatePRD(msg.session_id);
      }
      break;

    case 'error':
      statusBar.textContent = `error: ${msg.message}`;
      statusBar.classList.add('error');
      console.error('Server error:', msg.message);
      setTimeout(() => {
        statusBar.classList.remove('error');
        statusBar.textContent = 'connected — ready';
      }, 5000);
      break;
  }
}

function renderImpactChain(impactMap, verdict) {
  const container = document.getElementById('impact-container');
  if (!container) return;

  container.innerHTML = '';
  container.style.display = 'block';

  const titleEl = document.createElement('h3');
  titleEl.className = `impact-title ${verdict}`;
  titleEl.textContent = verdict === 'blocked' 
    ? '❌ Critical Architecture Blockers Detected' 
    : '⚠ High-Risk Module Dependencies Detected';
  container.appendChild(titleEl);

  const listEl = document.createElement('div');
  listEl.className = 'impact-list';

  Object.entries(impactMap).forEach(([filepath, info]) => {
    const card = document.createElement('div');
    card.className = `impact-card radius-${info.blast_radius.toLowerCase()}`;

    const header = document.createElement('div');
    header.className = 'impact-card-header';

    const fileSpan = document.createElement('span');
    fileSpan.className = 'impact-filepath';
    fileSpan.textContent = filepath;
    header.appendChild(fileSpan);

    const badge = document.createElement('span');
    badge.className = `impact-badge radius-${info.blast_radius.toLowerCase()}`;
    badge.textContent = `${info.blast_radius} RISK (${info.blast_count} dependents)`;
    header.appendChild(badge);

    card.appendChild(header);

    if (info.depended_on_by && info.depended_on_by.length > 0) {
      const depsLabel = document.createElement('div');
      depsLabel.className = 'impact-deps-label';
      depsLabel.textContent = 'Affected Dependents:';
      card.appendChild(depsLabel);

      const depsList = document.createElement('div');
      depsList.className = 'impact-deps-list';
      info.depended_on_by.forEach(dep => {
        const depSpan = document.createElement('span');
        depSpan.className = 'impact-dep-item';
        depSpan.textContent = dep;
        depsList.appendChild(depSpan);
      });
      card.appendChild(depsList);
    }

    listEl.appendChild(card);
  });

  container.appendChild(listEl);
}

function handleIndexStatus(status, message) {
  const indexStatusEl = document.getElementById('index-status');
  const indexStatusText = document.getElementById('indexStatusText');
  if (!indexStatusEl || !indexStatusText) return;

  if (status === 'running' || status === 'checking') {
    indexStatusEl.style.display = 'block';
    indexStatusText.textContent = message || 'Indexing codebase...';
    recordBtn.disabled = true;
    recordBtn.textContent = 'INDEXING IN PROGRESS';
  } else if (status === 'complete' || status === 'done') {
    indexStatusText.textContent = message || 'Indexing complete!';
    setTimeout(() => {
      indexStatusEl.style.display = 'none';
      recordBtn.disabled = false;
      recordBtn.textContent = 'HOLD SPACE TO SPEAK';
    }, 2000);
  } else if (status === 'failed') {
    indexStatusText.textContent = message || 'Indexing failed';
    setTimeout(() => {
      indexStatusEl.style.display = 'none';
      recordBtn.disabled = false;
      recordBtn.textContent = 'HOLD SPACE TO SPEAK';
    }, 4000);
  }
}

async function generatePRD(sessionId) {
  try {
    const resp = await fetch('/api/prd/generate', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ session_id: sessionId }),
    });
    if (resp.ok) {
      const data = await resp.json();
      statusBar.textContent = 'PRD generated!';
      statusBar.classList.add('success');
      showNotification('PRD GENERATED SUCCESSFULLY');
      if (data.conflicts) {
        setTimeout(() => {
          alert("⚠️ PRD CONFLICTS & OVERLAPS DETECTED:\n\n" + data.conflicts + "\n\nPress OK to view the PRD.");
          window.location.href = '/history';
        }, 1000);
      } else {
        setTimeout(() => {
          window.location.href = '/history';
        }, 2000);
      }
    } else {
      let detail = 'Unknown error';
      try {
        const err = await resp.json();
        detail = err.detail || detail;
      } catch (_) {}
      statusBar.textContent = `PRD error: ${detail}`;
      statusBar.classList.add('error');
      showNotification('PRD GENERATION FAILED');
    }
  } catch (e) {
    statusBar.textContent = `PRD error: ${e.message}`;
    statusBar.classList.add('error');
  }
}

// ===== Audio Recording =====
async function startRecording() {
  if (isRecording || sessionEnded) return;

  try {
    const stream = await navigator.mediaDevices.getUserMedia({
      audio: {
        echoCancellation: true,
        noiseSuppression: true,
        sampleRate: 16000,
      }
    });

    // Determine supported MIME type
    let mimeType = 'audio/webm;codecs=opus';
    if (!MediaRecorder.isTypeSupported(mimeType)) {
      mimeType = 'audio/webm';
      if (!MediaRecorder.isTypeSupported(mimeType)) {
        mimeType = ''; // Let browser choose
      }
    }

    const options = mimeType ? { mimeType } : {};
    mediaRecorder = new MediaRecorder(stream, options);
    audioChunks = [];

    mediaRecorder.ondataavailable = (e) => {
      if (e.data.size > 0) audioChunks.push(e.data);
    };

    mediaRecorder.onstop = () => {
      const blob = new Blob(audioChunks, { type: mediaRecorder.mimeType || 'audio/webm' });
      if (blob.size > 100 && ws && ws.readyState === WebSocket.OPEN) {
        ws.send(blob);
        statusBar.textContent = 'processing...';
      }
      stream.getTracks().forEach(t => t.stop());
    };

    mediaRecorder.start();
    isRecording = true;
    speakTriggerCount++;

    // Ensure AudioContext is activated by user gesture
    getAudioContext();

    recordBtn.textContent = 'RELEASE TO SEND';
    recordBtn.classList.add('active');
    setBlobState('listening');
    statusBar.textContent = 'recording...';
  } catch (e) {
    console.error('Mic error:', e);
    statusBar.textContent = 'mic access denied';
    statusBar.classList.add('error');
    showNotification('MICROPHONE ACCESS DENIED');
  }
}

function stopRecording() {
  if (!isRecording) return;

  if (mediaRecorder && mediaRecorder.state === 'recording') {
    mediaRecorder.stop();
  }
  isRecording = false;
  recordBtn.textContent = 'HOLD SPACE TO SPEAK';
  recordBtn.classList.remove('active');
}

// ===== Event Listeners =====

// Mouse — Record Button
recordBtn.addEventListener('mousedown', (e) => {
  e.preventDefault();
  startRecording();
});

recordBtn.addEventListener('mouseup', (e) => {
  e.preventDefault();
  stopRecording();
});

recordBtn.addEventListener('mouseleave', () => {
  if (isRecording) stopRecording();
});

// Touch support
recordBtn.addEventListener('touchstart', (e) => {
  e.preventDefault();
  startRecording();
}, { passive: false });

recordBtn.addEventListener('touchend', (e) => {
  e.preventDefault();
  stopRecording();
});

// Spacebar — hold to record (with repeat guard)
document.addEventListener('keydown', (e) => {
  if (e.code === 'Space' && !e.repeat && !isRecording && !sessionEnded) {
    e.preventDefault();
    startRecording();
  }
});

document.addEventListener('keyup', (e) => {
  if (e.code === 'Space' && isRecording) {
    e.preventDefault();
    stopRecording();
  }
});

// End Session
endSessionBtn.addEventListener('click', () => {
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({ type: 'end_session' }));
    statusBar.textContent = 'ending session...';
  }
  endSession();
});

function endSession() {
  sessionEnded = true;
  stopTimer();
  if (isRecording) stopRecording();

  summaryDuration.textContent = formatTime(elapsedSeconds);
  summaryInteractions.textContent = speakTriggerCount;

  sessionModal.classList.add('visible');
}

// Restart — reconnects WebSocket for a fresh session
restartBtn.addEventListener('click', () => {
  sessionModal.classList.remove('visible');

  // Reset state
  elapsedSeconds = 0;
  speakTriggerCount = 0;
  sessionEnded = false;
  currentSessionId = null;
  transcriptEl.innerHTML = '';
  audioQueue = [];
  isPlayingAudio = false;

  statusBar.textContent = 'reconnecting...';
  statusBar.classList.remove('error', 'success');

  // Close old WS and reconnect
  if (ws) {
    try { ws.close(); } catch (_) {}
    ws = null;
  }

  connectWebSocket();
  showNotification('NEW SESSION INITIALIZED');
});

// Download Logs
viewTranscriptBtn.addEventListener('click', () => {
  const lines = Array.from(transcriptEl.querySelectorAll('.transcript-line'))
    .map(l => l.textContent)
    .join('\n');

  const rawLog = [
    'SCOPE ENGINE SESSION REPORT',
    '='.repeat(40),
    `Duration: ${formatTime(elapsedSeconds)}`,
    `Interactions: ${speakTriggerCount}`,
    `Timestamp: ${new Date().toISOString()}`,
    '',
    'TRANSCRIPT',
    '-'.repeat(40),
    lines || '[NO TRANSCRIPT DATA]',
    '',
    '-'.repeat(40),
    'END OF REPORT',
  ].join('\n');

  const blob = new Blob([rawLog], { type: 'text/plain' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = `scope-session-${Math.floor(Date.now() / 1000)}.txt`;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);

  showNotification('LOGS EXPORTED');
});

// ===== Init =====
async function init() {
  // Fetch index status for header
  try {
    const resp = await fetch('/api/index/status');
    const data = await resp.json();
    projectNameEl.textContent = data.project_name || 'Unknown Project';
    if (data.indexed) {
      const lastIdx = data.last_indexed ? new Date(data.last_indexed) : null;
      const ago = lastIdx ? timeAgo(lastIdx) : 'never';
      indexMetaEl.textContent = `idx: ${ago} · ${data.modules.length} modules`;
    } else {
      indexMetaEl.textContent = 'idx: not indexed';
    }
  } catch (e) {
    projectNameEl.textContent = 'Scope';
    indexMetaEl.textContent = '';
  }

  updateVisualizer();
  connectWebSocket();
}

function timeAgo(date) {
  const mins = Math.floor((Date.now() - date.getTime()) / 60000);
  if (mins < 1) return 'just now';
  if (mins < 60) return `${mins}m ago`;
  const hours = Math.floor(mins / 60);
  if (hours < 24) return `${hours}h ago`;
  return `${Math.floor(hours / 24)}d ago`;
}

init();