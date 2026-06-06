const WS_URL = `${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws/conversation`;

const donutEl = document.getElementById('donut');
const transcriptEl = document.getElementById('transcript');
const recordBtn = document.getElementById('recordBtn');
const endSessionBtn = document.getElementById('endSessionBtn');
const statusBar = document.getElementById('statusBar');
const projectNameEl = document.getElementById('projectName');
const indexMetaEl = document.getElementById('indexMeta');
const liveText = document.getElementById('liveText');
const indexStatusEl = document.getElementById('index-status');
const indexStatusText = document.getElementById('indexStatusText');

let ws;
let mediaRecorder;
let audioChunks = [];
let isRecording = false;
let state = 'idle';
let loadingModule = '';
let sessionEnded = false;
let audioCtx;
let audioQueue = [];
let isPlayingAudio = false;

let A = 0;
let B = 0;
const pulse = ['· · · · ·', ' · · · · ', '  · · ·  ', ' · · · · '];
let pulseIdx = 0;
let loadingBlink = false;

function renderDonut() {
  if (state === 'listening') {
    donutEl.textContent = pulse[pulseIdx++ % pulse.length];
    setTimeout(renderDonut, 140);
    return;
  }
  if (state === 'loading') {
    loadingBlink = !loadingBlink;
    donutEl.textContent = loadingBlink ? '' : loadingModule
      ? `[ loading module: ${loadingModule} ]`
      : '[ processing ]';
    setTimeout(renderDonut, 360);
    return;
  }

  const width = 80;
  const height = 22;
  const z = new Array(width * height).fill(0);
  const b = new Array(width * height).fill(' ');
  for (let j = 0; j < 6.28; j += 0.07) {
    for (let i = 0; i < 6.28; i += 0.02) {
      const c = Math.sin(i), d = Math.cos(j), e = Math.sin(A), f = Math.sin(j);
      const g = Math.cos(A), h = d + 2, D = 1 / (c * h * e + f * g + 5);
      const l = Math.cos(i), m = Math.cos(B), n = Math.sin(B);
      const t = c * h * g - f * e;
      const x = Math.floor(width / 2 + 30 * D * (l * h * m - t * n));
      const y = Math.floor(height / 2 + 15 * D * (l * h * n + t * m));
      const o = x + width * y;
      const N = Math.floor(8 * ((f * e - c * d * g) * m - c * d * e - f * g - l * d * n));
      if (y > 0 && y < height && x > 0 && x < width && D > z[o]) {
        z[o] = D;
        b[o] = '.,-~:;=!*#$@'[Math.max(N, 0)];
      }
    }
  }
  donutEl.textContent = b.reduce((out, ch, i) => out + ch + (i % width === width - 1 ? '\n' : ''), '');
  A += state === 'speaking' ? 0.16 : 0.045;
  B += state === 'speaking' ? 0.09 : 0.025;
  requestAnimationFrame(renderDonut);
}

function setState(next, moduleName = '') {
  state = next;
  loadingModule = moduleName;
  donutEl.className = next;
}

function addTranscriptLine(role, text, verdict = 'neutral') {
  const line = document.createElement('div');
  line.className = `transcript-line ${role}`;
  const prefix = role === 'user' ? '[USR]' : `[AGT${verdict && verdict !== 'neutral' ? `:${verdict.toUpperCase()}` : ''}]`;
  const label = document.createElement('span');
  label.className = 'label';
  label.textContent = prefix;
  const content = document.createElement('span');
  content.className = 'content';
  content.textContent = text;
  line.append(label, content);
  transcriptEl.appendChild(line);
  transcriptEl.scrollTop = transcriptEl.scrollHeight;
}

function addToolCallLine(moduleName) {
  const line = document.createElement('div');
  line.className = 'transcript-line dim';
  line.textContent = `[AGT] fetching module: ${moduleName}...`;
  transcriptEl.appendChild(line);
}

function renderImpactChain(chains, verdict) {
  const container = document.getElementById('impact-container');
  container.innerHTML = '';
  const title = document.createElement('div');
  title.className = `impact-title ${verdict}`;
  title.textContent = verdict === 'blocked' ? '[ impact chain: blocked ]' : '[ impact chain: risky ]';
  container.appendChild(title);
  const entries = Array.isArray(chains)
    ? chains.map(item => [item.file, item])
    : Object.entries(chains || {});
  entries.forEach(([file, info]) => {
    const row = document.createElement('div');
    row.className = 'impact-card';
    row.textContent = `${file} <- ${(info.depended_on_by || []).join(', ') || 'no known dependents'} (${info.blast_radius || 'LOW'})`;
    container.appendChild(row);
  });
  container.style.display = entries.length ? 'block' : 'none';
}

function handleIndexStatus(status, message) {
  if (status === 'running' || status === 'checking') {
    indexStatusEl.style.display = 'block';
    indexStatusText.textContent = message || 'Indexing codebase...';
    recordBtn.disabled = true;
  } else if (status === 'ready' || status === 'complete' || status === 'done') {
    indexStatusText.textContent = message || 'Ready';
    setTimeout(() => {
      indexStatusEl.style.display = 'none';
      recordBtn.disabled = false;
    }, 800);
  } else if (status === 'failed') {
    indexStatusText.textContent = message || 'Indexing failed';
    setTimeout(() => {
      indexStatusEl.style.display = 'none';
      recordBtn.disabled = false;
    }, 2500);
  }
}

function getAudioContext() {
  audioCtx ||= new (window.AudioContext || window.webkitAudioContext)();
  if (audioCtx.state === 'suspended') audioCtx.resume();
  return audioCtx;
}

async function playAudioBlob(blob) {
  audioQueue.push(blob);
  if (!isPlayingAudio) processAudioQueue();
}

async function processAudioQueue() {
  if (!audioQueue.length) {
    isPlayingAudio = false;
    if (!isRecording && !sessionEnded) setState('idle');
    return;
  }
  isPlayingAudio = true;
  setState('speaking');
  try {
    const ctx = getAudioContext();
    const buffer = await (await audioQueue.shift()).arrayBuffer();
    const audioBuffer = await ctx.decodeAudioData(buffer);
    const source = ctx.createBufferSource();
    source.buffer = audioBuffer;
    source.connect(ctx.destination);
    source.onended = processAudioQueue;
    source.start();
  } catch (_) {
    processAudioQueue();
  }
}

function handleEvent(msg) {
  if (msg.type === 'transcript') {
    addTranscriptLine(msg.role === 'user' ? 'user' : 'agent', msg.text, msg.verdict);
    setState(msg.role === 'user' ? 'loading' : 'idle');
    statusBar.textContent = msg.role === 'user' ? 'processing...' : 'ready';
  } else if (msg.type === 'tool_call') {
    addToolCallLine(msg.module);
    setState('loading', msg.module);
  } else if (msg.type === 'impact_chain') {
    renderImpactChain(msg.chains || msg.impact_map, msg.verdict);
  } else if (msg.type === 'index_status') {
    handleIndexStatus(msg.status, msg.message);
  } else if (msg.type === 'session_end') {
    sessionEnded = true;
    setState('loading');
    statusBar.textContent = 'PRD generated';
    setTimeout(() => { location.href = '/history'; }, 2000);
  } else if (msg.type === 'error') {
    statusBar.textContent = `error: ${msg.message}`;
  }
}

function connectWebSocket() {
  ws = new WebSocket(WS_URL);
  liveText.textContent = 'CONNECTING';
  ws.onopen = () => {
    liveText.textContent = 'LIVE';
    statusBar.textContent = 'ready';
    recordBtn.disabled = false;
  };
  ws.onmessage = async (event) => {
    if (event.data instanceof Blob) {
      await playAudioBlob(event.data);
      return;
    }
    handleEvent(JSON.parse(event.data));
  };
  ws.onclose = () => {
    liveText.textContent = 'OFFLINE';
    recordBtn.disabled = true;
  };
}

async function startRecording() {
  if (isRecording || sessionEnded || recordBtn.disabled) return;
  const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
  const mimeType = MediaRecorder.isTypeSupported('audio/webm;codecs=opus')
    ? 'audio/webm;codecs=opus'
    : 'audio/webm';
  mediaRecorder = new MediaRecorder(stream, { mimeType });
  audioChunks = [];
  mediaRecorder.ondataavailable = (event) => {
    if (event.data.size) audioChunks.push(event.data);
  };
  mediaRecorder.onstop = () => {
    const blob = new Blob(audioChunks, { type: mediaRecorder.mimeType || 'audio/webm' });
    if (blob.size > 100 && ws?.readyState === WebSocket.OPEN) ws.send(blob);
    stream.getTracks().forEach(track => track.stop());
  };
  getAudioContext();
  mediaRecorder.start();
  isRecording = true;
  recordBtn.textContent = 'RELEASE TO SEND';
  setState('listening');
}

function stopRecording() {
  if (!isRecording) return;
  if (mediaRecorder?.state === 'recording') mediaRecorder.stop();
  isRecording = false;
  recordBtn.textContent = 'HOLD SPACE TO SPEAK';
  setState('loading');
}

async function generatePRD(sessionId) {
  const resp = await fetch('/api/prd/generate', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ session_id: sessionId }),
  });
  if (resp.ok) {
    setTimeout(() => { location.href = '/history'; }, 2000);
  } else {
    statusBar.textContent = 'PRD generation failed';
  }
}

recordBtn.addEventListener('mousedown', startRecording);
recordBtn.addEventListener('mouseup', stopRecording);
recordBtn.addEventListener('mouseleave', stopRecording);
document.addEventListener('keydown', (event) => {
  if (event.code === 'Space' && !event.repeat) {
    event.preventDefault();
    startRecording();
  }
});
document.addEventListener('keyup', (event) => {
  if (event.code === 'Space') {
    event.preventDefault();
    stopRecording();
  }
});
endSessionBtn.addEventListener('click', () => {
  if (ws?.readyState === WebSocket.OPEN) ws.send(JSON.stringify({ type: 'end_session' }));
});

async function init() {
  try {
    const resp = await fetch('/api/index/status');
    const data = await resp.json();
    projectNameEl.textContent = data.project_name || 'Scope';
    indexMetaEl.textContent = data.indexed ? `idx: ${data.modules.length} modules` : 'idx: not indexed';
  } catch (_) {
    projectNameEl.textContent = 'Scope';
  }
  indexStatusEl.style.display = 'none';
  renderDonut();
  connectWebSocket();
}

init();
