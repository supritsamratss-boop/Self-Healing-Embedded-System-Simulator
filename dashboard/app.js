/**
 * Self-Healing Embedded System Simulator — Dashboard App
 * =======================================================
 * Real-time dashboard with WebSocket, canvas gauges, and live charts.
 */

// ── Configuration ────────────────────────────────────────
const API_BASE = `http://${location.hostname}:${location.port}`;
const WS_URL = `ws://${location.hostname}:8081`;
const POLL_INTERVAL = 300; // Fallback polling interval (ms)

// ── State ────────────────────────────────────────────────
let state = null;
let ws = null;
let wsConnected = false;
let pollTimer = null;
let cpuHistory = [];
let memHistory = [];
const MAX_HISTORY = 100;

// ── DOM References ───────────────────────────────────────
const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => document.querySelectorAll(sel);

// ── Initialize ───────────────────────────────────────────
document.addEventListener('DOMContentLoaded', () => {
    setupEventListeners();
    connectWebSocket();
    startPolling();
});

// ── Event Listeners ──────────────────────────────────────
function setupEventListeners() {
    // Control buttons
    $('#btn-init').addEventListener('click', () => apiPost('/api/init', { task_count: 8 }));
    $('#btn-start').addEventListener('click', () => apiPost('/api/start', { max_ticks: 2000 }));
    $('#btn-pause').addEventListener('click', () => apiPost('/api/pause'));
    $('#btn-stop').addEventListener('click', () => apiPost('/api/stop'));
    $('#btn-tick').addEventListener('click', () => apiPost('/api/tick'));
    $('#btn-reset').addEventListener('click', () => { apiPost('/api/reset'); location.reload(); });

    // Fault injection
    $('#btn-crash').addEventListener('click', () => apiPost('/api/inject', { fault_type: 'CRASH' }));
    $('#btn-overload').addEventListener('click', () => apiPost('/api/inject', { fault_type: 'OVERLOAD' }));
    $('#btn-timeout').addEventListener('click', () => apiPost('/api/inject', { fault_type: 'TIMEOUT' }));
    $('#btn-deadlock').addEventListener('click', () => apiPost('/api/inject', { fault_type: 'DEADLOCK' }));

    // Speed slider
    $('#speed-slider').addEventListener('input', (e) => {
        const speed = parseFloat(e.target.value);
        $('#speed-val').textContent = speed + 'x';
        apiPost('/api/speed', { speed });
    });

    // Tabs
    $$('.tab').forEach(tab => {
        tab.addEventListener('click', (e) => {
            const target = e.target.dataset.tab;
            $$('.tab').forEach(t => t.classList.remove('active'));
            $$('.tab-content').forEach(t => t.classList.remove('active'));
            e.target.classList.add('active');
            $(`#tab-${target}`).classList.add('active');
        });
    });
}

// ── WebSocket ────────────────────────────────────────────
function connectWebSocket() {
    try {
        ws = new WebSocket(WS_URL);

        ws.onopen = () => {
            wsConnected = true;
            console.log('WebSocket connected');
        };

        ws.onmessage = (event) => {
            try {
                const data = JSON.parse(event.data);
                updateDashboard(data);
            } catch (e) {
                // ignore parse errors
            }
        };

        ws.onclose = () => {
            wsConnected = false;
            setTimeout(connectWebSocket, 2000);
        };

        ws.onerror = () => {
            wsConnected = false;
        };
    } catch (e) {
        wsConnected = false;
    }
}

// ── Polling Fallback ─────────────────────────────────────
function startPolling() {
    pollTimer = setInterval(async () => {
        if (wsConnected) return; // Skip if WS is live
        try {
            const res = await fetch(`${API_BASE}/api/state`);
            const data = await res.json();
            updateDashboard(data);
        } catch (e) {
            // server not ready
        }
    }, POLL_INTERVAL);
}

// ── API Helpers ──────────────────────────────────────────
async function apiPost(path, body = {}) {
    try {
        const res = await fetch(`${API_BASE}${path}`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(body),
        });
        return await res.json();
    } catch (e) {
        console.error('API error:', e);
        return null;
    }
}

// ── Dashboard Update ─────────────────────────────────────
function updateDashboard(data) {
    if (!data) return;
    state = data;

    updateTopBar(data);
    updateTaskList(data.tasks);
    updateGauges(data.resources);
    updateHistoryChart(data.cpu_history, data.memory_history);
    updateCoreGrid(data.resources);
    updateFaultFeed(data.faults);
    updateRecoveryFeed(data.recovery);
    updateLogFeed(data.logs);
}

// ── Top Bar ──────────────────────────────────────────────
function updateTopBar(data) {
    // Status
    const badge = $('#status-badge');
    const statusText = $('#status-text');
    badge.className = 'status-badge';

    if (data.running && !data.paused) {
        badge.classList.add('running');
        statusText.textContent = 'RUNNING';
    } else if (data.paused) {
        badge.classList.add('paused');
        statusText.textContent = 'PAUSED';
    } else if (data.tick > 0) {
        badge.classList.add('stopped');
        statusText.textContent = 'STOPPED';
    } else {
        badge.classList.add('idle');
        statusText.textContent = 'IDLE';
    }

    // Stats
    $('#val-tick').textContent = data.tick || 0;
    $('#val-tasks').textContent = data.summary?.active_tasks || 0;
    $('#val-faults').textContent = data.summary?.total_faults || 0;
    $('#val-recoveries').textContent = data.summary?.total_recoveries || 0;
}

// ── Task List (zero-flicker DOM node approach) ───────────
let _taskCardMap = new Map(); // task_id -> DOM node
let _prevTaskOrder = '';

function updateTaskList(tasks) {
    const container = $('#task-list');
    if (!tasks || Object.keys(tasks).length === 0) {
        if (!container.querySelector('.empty-state')) {
            container.innerHTML = '<div class="empty-state">No tasks yet. Click Initialize.</div>';
        }
        $('#task-count').textContent = '0';
        _taskCardMap.clear();
        _prevTaskOrder = '';
        return;
    }

    const taskArr = Object.values(tasks).sort((a, b) => a.priority - b.priority);
    $('#task-count').textContent = taskArr.length;

    // Check if task set or order changed
    const orderKey = taskArr.map(t => t.task_id).join(',');
    if (orderKey !== _prevTaskOrder) {
        // Remove stale cards
        const newIds = new Set(taskArr.map(t => t.task_id));
        for (const [id, node] of _taskCardMap) {
            if (!newIds.has(id)) {
                node.remove();
                _taskCardMap.delete(id);
            }
        }

        // Build any missing cards and append in order
        container.innerHTML = '';
        for (const t of taskArr) {
            let card = _taskCardMap.get(t.task_id);
            if (!card) {
                card = _createTaskCard(t);
                _taskCardMap.set(t.task_id, card);
            }
            container.appendChild(card);
        }
        _prevTaskOrder = orderKey;
    }

    // Update each card's data (pure property mutation, no innerHTML)
    for (const t of taskArr) {
        const card = _taskCardMap.get(t.task_id);
        if (!card) continue;
        _updateTaskCard(card, t);
    }
}

function _createTaskCard(t) {
    const card = document.createElement('div');
    card.className = 'task-card';
    card.id = `task-${t.task_id}`;

    // Name row
    const nameRow = document.createElement('div');
    nameRow.className = 'task-name';
    const stateBadge = document.createElement('span');
    stateBadge.className = 'task-state';
    stateBadge.dataset.field = 'state';
    const nameText = document.createTextNode('');
    nameRow.appendChild(stateBadge);
    nameRow.appendChild(nameText);
    card.appendChild(nameRow);
    card._nameText = nameText;
    card._stateBadge = stateBadge;

    // Meta row
    const metaRow = document.createElement('div');
    metaRow.className = 'task-meta';
    const priSpan = document.createElement('span');
    const cpuSpan = document.createElement('span');
    const memSpan = document.createElement('span');
    const coreSpan = document.createElement('span');
    const restartSpan = document.createElement('span');
    restartSpan.style.color = '#f87171';
    metaRow.append(priSpan, cpuSpan, memSpan, coreSpan, restartSpan);
    card.appendChild(metaRow);
    card._priSpan = priSpan;
    card._cpuSpan = cpuSpan;
    card._memSpan = memSpan;
    card._coreSpan = coreSpan;
    card._restartSpan = restartSpan;

    // Progress row
    const progRow = document.createElement('div');
    progRow.className = 'task-progress';
    const progBar = document.createElement('div');
    progBar.className = 'task-progress-bar';
    progRow.appendChild(progBar);
    card.appendChild(progRow);
    card._progBar = progBar;

    return card;
}

function _updateTaskCard(card, t) {
    // State badge
    const stateClass = `task-state state-${t.state}`;
    if (card._stateBadge.className !== stateClass) {
        card._stateBadge.className = stateClass;
    }
    if (card._stateBadge.textContent !== t.state) {
        card._stateBadge.textContent = t.state;
    }

    // Name text
    const nameStr = t.name + (t.is_throttled ? ' ⚡' : '');
    if (card._nameText.textContent !== nameStr) {
        card._nameText.textContent = nameStr;
    }

    // Meta fields
    const priText = `P${t.priority}`;
    if (card._priSpan.textContent !== priText) card._priSpan.textContent = priText;

    const cpuText = `CPU: ${(t.cpu_requirement * 100).toFixed(0)}%`;
    if (card._cpuSpan.textContent !== cpuText) card._cpuSpan.textContent = cpuText;

    const memText = `Mem: ${t.memory_mb}MB`;
    if (card._memSpan.textContent !== memText) card._memSpan.textContent = memText;

    const coreText = `Core: ${t.assigned_core >= 0 ? t.assigned_core : '-'}`;
    if (card._coreSpan.textContent !== coreText) card._coreSpan.textContent = coreText;

    const restartText = t.restart_count > 0 ? `↻${t.restart_count}` : '';
    if (card._restartSpan.textContent !== restartText) card._restartSpan.textContent = restartText;

    // Progress bar (CSS transition handles smooth animation)
    const progWidth = `${t.progress}%`;
    if (card._progBar.style.width !== progWidth) {
        card._progBar.style.width = progWidth;
    }
}


// ── Gauges (Canvas) ──────────────────────────────────────
function drawGauge(canvasId, value, color1, color2, threshold) {
    const canvas = $(canvasId);
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    const w = canvas.width;
    const h = canvas.height;
    const cx = w / 2;
    const cy = h / 2;
    const radius = Math.min(cx, cy) - 12;
    const startAngle = 0.75 * Math.PI;
    const endAngle = 2.25 * Math.PI;
    const totalAngle = endAngle - startAngle;

    ctx.clearRect(0, 0, w, h);

    // Background arc
    ctx.beginPath();
    ctx.arc(cx, cy, radius, startAngle, endAngle);
    ctx.strokeStyle = 'rgba(148,163,184,0.1)';
    ctx.lineWidth = 10;
    ctx.lineCap = 'round';
    ctx.stroke();

    // Threshold marker
    const threshAngle = startAngle + totalAngle * threshold;
    ctx.beginPath();
    ctx.arc(cx, cy, radius, threshAngle - 0.02, threshAngle + 0.02);
    ctx.strokeStyle = 'rgba(239,68,68,0.5)';
    ctx.lineWidth = 14;
    ctx.stroke();

    // Value arc
    const valueAngle = startAngle + totalAngle * Math.min(1, value);
    const grad = ctx.createLinearGradient(0, h, w, 0);
    const isOver = value > threshold;
    if (isOver) {
        grad.addColorStop(0, '#ef4444');
        grad.addColorStop(1, '#f97316');
    } else {
        grad.addColorStop(0, color1);
        grad.addColorStop(1, color2);
    }

    ctx.beginPath();
    ctx.arc(cx, cy, radius, startAngle, valueAngle);
    ctx.strokeStyle = grad;
    ctx.lineWidth = 10;
    ctx.lineCap = 'round';
    ctx.stroke();

    // Glow effect
    if (value > 0.5) {
        ctx.beginPath();
        ctx.arc(cx, cy, radius, startAngle, valueAngle);
        ctx.strokeStyle = isOver ? 'rgba(239,68,68,0.15)' : `rgba(6,182,212,0.1)`;
        ctx.lineWidth = 20;
        ctx.stroke();
    }
}

function updateGauges(resources) {
    if (!resources) return;

    const cpuVal = resources.cpu?.average || 0;
    const memVal = resources.memory?.utilization || 0;
    const cpuThresh = resources.cpu?.threshold || 0.9;
    const memThresh = resources.memory?.threshold || 0.85;

    drawGauge('#cpu-gauge', cpuVal, '#06b6d4', '#3b82f6', cpuThresh);
    drawGauge('#mem-gauge', memVal, '#8b5cf6', '#ec4899', memThresh);

    const cpuColor = cpuVal > cpuThresh ? '#ef4444' : '#06b6d4';
    const memColor = memVal > memThresh ? '#ef4444' : '#8b5cf6';

    $('#cpu-value').textContent = (cpuVal * 100).toFixed(1) + '%';
    $('#cpu-value').style.color = cpuColor;
    $('#mem-value').textContent = (memVal * 100).toFixed(1) + '%';
    $('#mem-value').style.color = memColor;
}

// ── History Chart ────────────────────────────────────────
function updateHistoryChart(cpuHist, memHist) {
    const canvas = $('#history-chart');
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    const w = canvas.width;
    const h = canvas.height;
    const pad = { top: 8, right: 8, bottom: 20, left: 35 };

    // Use server data if available, else local tracking
    if (cpuHist && cpuHist.length > 0) {
        cpuHistory = cpuHist.map(d => d.value);
    }
    if (memHist && memHist.length > 0) {
        memHistory = memHist.map(d => d.value);
    }

    ctx.clearRect(0, 0, w, h);

    const chartW = w - pad.left - pad.right;
    const chartH = h - pad.top - pad.bottom;

    // Grid lines
    ctx.strokeStyle = 'rgba(148,163,184,0.08)';
    ctx.lineWidth = 1;
    for (let i = 0; i <= 4; i++) {
        const y = pad.top + (chartH / 4) * i;
        ctx.beginPath();
        ctx.moveTo(pad.left, y);
        ctx.lineTo(w - pad.right, y);
        ctx.stroke();

        // Y-axis labels
        ctx.fillStyle = 'rgba(148,163,184,0.4)';
        ctx.font = '9px "JetBrains Mono"';
        ctx.textAlign = 'right';
        ctx.fillText(((4 - i) * 25) + '%', pad.left - 5, y + 3);
    }

    // Draw lines
    function drawLine(data, color, alpha) {
        if (data.length < 2) return;
        const step = chartW / (MAX_HISTORY - 1);

        ctx.beginPath();
        ctx.strokeStyle = color;
        ctx.lineWidth = 2;
        ctx.globalAlpha = alpha;

        const startIdx = Math.max(0, data.length - MAX_HISTORY);
        for (let i = startIdx; i < data.length; i++) {
            const x = pad.left + (i - startIdx) * step;
            const y = pad.top + chartH * (1 - Math.min(1, data[i]));
            if (i === startIdx) ctx.moveTo(x, y);
            else ctx.lineTo(x, y);
        }
        ctx.stroke();

        // Fill area
        const lastIdx = data.length - 1;
        const lastX = pad.left + (lastIdx - startIdx) * step;
        ctx.lineTo(lastX, pad.top + chartH);
        ctx.lineTo(pad.left, pad.top + chartH);
        ctx.closePath();
        ctx.fillStyle = color;
        ctx.globalAlpha = 0.05;
        ctx.fill();
        ctx.globalAlpha = 1;
    }

    drawLine(cpuHistory, '#06b6d4', 0.9);
    drawLine(memHistory, '#8b5cf6', 0.9);
}

// ── Core Grid (in-place updates) ─────────────────────────
let _coreGridInit = false;

function updateCoreGrid(resources) {
    const container = $('#core-grid');
    if (!resources || !resources.cpu) return;

    const perCore = resources.cpu.per_core || {};
    const coreIds = Object.keys(perCore);

    // Build structure once
    if (!_coreGridInit || container.children.length !== coreIds.length) {
        let html = '';
        for (const coreId of coreIds) {
            html += `
            <div class="core-card" id="core-${coreId}">
                <div class="core-id">Core ${coreId}</div>
                <div class="core-task idle">Idle</div>
                <div class="core-load-bar">
                    <div class="core-load-fill" style="width: 0%"></div>
                </div>
            </div>`;
        }
        container.innerHTML = html;
        _coreGridInit = true;
    }

    // Update each core card in-place
    for (const [coreId, load] of Object.entries(perCore)) {
        const card = $(`#core-${coreId}`);
        if (!card) continue;

        const isActive = load > 0;
        let taskName = 'Idle';
        if (state && state.tasks) {
            for (const t of Object.values(state.tasks)) {
                if (t.assigned_core == coreId && t.state === 'RUNNING') {
                    taskName = t.name;
                    break;
                }
            }
        }

        // Update class
        if (isActive) card.classList.add('active');
        else card.classList.remove('active');

        // Update task name
        const taskEl = card.querySelector('.core-task');
        const newText = isActive ? taskName : 'Idle';
        if (taskEl.textContent !== newText) {
            taskEl.textContent = newText;
            if (isActive) { taskEl.classList.remove('idle'); }
            else { taskEl.classList.add('idle'); }
        }

        // Update load bar
        const fillEl = card.querySelector('.core-load-fill');
        fillEl.style.width = (load * 100).toFixed(0) + '%';
    }
}

// ── Fault Feed (content-hash diffing) ────────────────────
let _prevFaultHash = '';

function updateFaultFeed(faults) {
    const container = $('#fault-feed');
    if (!faults || !faults.recent_faults || faults.recent_faults.length === 0) {
        if (_prevFaultHash !== 'empty') {
            container.innerHTML = '<div class="empty-state">No faults detected.</div>';
            _prevFaultHash = 'empty';
        }
        return;
    }

    // Simple hash to detect changes
    const hash = faults.recent_faults.length + ':' +
        (faults.recent_faults[faults.recent_faults.length - 1]?.tick || 0) + ':' +
        (faults.recent_faults[faults.recent_faults.length - 1]?.resolved || false);

    if (hash === _prevFaultHash) return;
    _prevFaultHash = hash;

    const recent = faults.recent_faults.slice().reverse();
    let html = '';

    for (const f of recent) {
        const icons = { CRASH: '💥', OVERLOAD: '🔥', TIMEOUT: '⏱️', DEADLOCK: '🔒' };
        const icon = icons[f.fault_type] || '⚠️';
        const resolved = f.resolved ? '<span style="color:#10b981;font-size:0.6rem;">✔ RESOLVED</span>' : '';

        html += `
        <div class="event-card fault-${f.fault_type}">
            <div class="event-header">
                <span class="event-type" style="color: inherit">${icon} ${f.fault_type}</span>
                <span class="event-tick">T${f.tick} ${resolved}</span>
            </div>
            <div class="event-msg">${f.description}</div>
        </div>`;
    }
    container.innerHTML = html;
}

// ── Recovery Feed (content-hash diffing) ─────────────────
let _prevRecoveryHash = '';

function updateRecoveryFeed(recovery) {
    const container = $('#recovery-feed');
    if (!recovery || !recovery.recent || recovery.recent.length === 0) {
        if (_prevRecoveryHash !== 'empty') {
            container.innerHTML = '<div class="empty-state">No recovery actions yet.</div>';
            _prevRecoveryHash = 'empty';
        }
        return;
    }

    const hash = recovery.total_recoveries + ':' + recovery.recent.length;
    if (hash === _prevRecoveryHash) return;
    _prevRecoveryHash = hash;

    const recent = recovery.recent.slice().reverse();
    let html = '';

    // Summary bar
    const successRate = recovery.success_rate?.toFixed(0) || 0;
    html += `
    <div style="padding:8px 10px;margin-bottom:6px;border-radius:6px;background:rgba(16,185,129,0.1);
                border:1px solid rgba(16,185,129,0.2);font-size:0.75rem;text-align:center;">
        Success Rate: <strong style="color:#10b981">${successRate}%</strong>
        &nbsp;|&nbsp; Total: <strong>${recovery.total_recoveries}</strong>
    </div>`;

    for (const r of recent) {
        const icons = { RESTART: '🔄', THROTTLE: '⚡', KILL: '☠️', REDISTRIBUTE: '🔀', PREEMPT: '⏸️' };
        const icon = icons[r.action] || '🔧';
        const cls = r.success ? 'recovery' : 'recovery failed';

        html += `
        <div class="event-card ${cls}">
            <div class="event-header">
                <span class="event-type">${icon} ${r.action}</span>
                <span class="event-tick">T${r.tick} ${r.success ? '✔' : '✘'}</span>
            </div>
            <div class="event-msg">${r.description}</div>
        </div>`;
    }
    container.innerHTML = html;
}

// ── Log Feed (content-hash diffing) ──────────────────────
let _prevLogHash = '';

function updateLogFeed(logs) {
    const container = $('#log-feed');
    if (!logs || logs.length === 0) {
        if (_prevLogHash !== 'empty') {
            container.innerHTML = '<div class="empty-state">No logs yet.</div>';
            _prevLogHash = 'empty';
        }
        return;
    }

    // Hash based on last log id and count
    const hash = logs.length + ':' + (logs[logs.length - 1]?.id || 0);
    if (hash === _prevLogHash) return;
    _prevLogHash = hash;

    const recent = logs.slice().reverse().slice(0, 30);
    let html = '';

    for (const log of recent) {
        const sevColors = {
            DEBUG: '#64748b', INFO: '#06b6d4', WARNING: '#f59e0b',
            ERROR: '#ef4444', CRITICAL: '#ec4899'
        };
        const color = sevColors[log.severity] || '#94a3b8';

        html += `
        <div class="event-card log-${log.severity}">
            <div class="event-header">
                <span class="event-type" style="color:${color}">${log.severity}</span>
                <span class="event-tick">T${log.tick} [${log.source}]</span>
            </div>
            <div class="event-msg">${log.message}</div>
        </div>`;
    }
    container.innerHTML = html;
}
