// ========================================
// Admin Dashboard JavaScript - Optimized v2.0
// ========================================

/**
 * Performance Optimizations:
 * - DOM element caching for frequent queries
 * - API request deduplication & caching
 * - AbortController to cancel stale requests
 * - Debounced/throttled event handlers
 * - Event delegation for navigation
 * - Proper chart lifecycle management
 * - Visibility-based polling intervals
 * - DocumentFragment for batch DOM updates
 */

// ── Constants ─────────────────────────────────────────────────────────────
const CONFIG = {
    POLL_INTERVAL_ACTIVE: 5000,
    POLL_INTERVAL_HIDDEN: 30000,
    RESIZE_DEBOUNCE: 150,
    API_CACHE_TTL: 30000,
    TOAST_DURATION: 4000
};

// ── Application State ────────────────────────────────────────────────────
const state = {
    currentPage: 'dashboard',
    activeSessions: [],
    pollInterval: null,
    abortController: null,
    lastApiCall: new Map(),
    apiCache: new Map(),
    domCache: new Map(),
    charts: { weekly: null, topDrivers: null, hourly: null },
    isPageVisible: true,
    sysPorts: [],
    sysCurrentPort: null,
    sysIsMock: true,
    webcamStream: null,
    currentDriverLicense: null,
    toastContainer: null
};

// ── DOM Caching ──────────────────────────────────────────────────────────
const $ = (selector, force = false) => {
    const key = selector;
    if (!state.domCache.has(key) || force) {
        state.domCache.set(key, document.querySelector(selector));
    }
    return state.domCache.get(key);
};

const $$ = (selector, force = false) => {
    const key = selector + '_all';
    if (!state.domCache.has(key) || force) {
        state.domCache.set(key, document.querySelectorAll(selector));
    }
    return state.domCache.get(key);
};

function clearDomCache() {
    state.domCache.clear();
}

// ── API Layer with Optimization ──────────────────────────────────────────

/**
 * Fetch with deduplication, caching, and cancellation
 */
async function apiFetch(url, options = {}) {
    // Cancel previous request
    if (state.abortController) {
        state.abortController.abort();
    }
    state.abortController = new AbortController();

    const signal = state.abortController.signal;
    const cacheKey = `${url}:${JSON.stringify(options)}`;
    const isGet = !options.method || options.method === 'GET';

    // Return cached data for GET requests
    if (isGet && state.apiCache.has(cacheKey)) {
        const cached = state.apiCache.get(cacheKey);
        if (Date.now() - cached.timestamp < CONFIG.API_CACHE_TTL) {
            return cached.data;
        }
        state.apiCache.delete(cacheKey);
    }

    // Deduplication: return same promise if request already in flight
    if (state.lastApiCall.has(url)) {
        return state.lastApiCall.get(url);
    }

    try {
        const promise = fetch(url, {
            headers: { 'Content-Type': 'application/json' },
            signal,
            ...options
        }).then(async res => {
            state.lastApiCall.delete(url);
            const data = await res.json();

            if (!res.ok || !data.ok) {
                throw new Error(data.message || `HTTP ${res.status}`);
            }

            // Cache successful GETs
            if (isGet) {
                state.apiCache.set(cacheKey, {
                    data,
                    timestamp: Date.now()
                });
            }

            return data;
        }).catch(err => {
            state.lastApiCall.delete(url);
            if (err.name === 'AbortError') {
                return Promise.reject(new Error('cancelled'));
            }
            return Promise.reject(err);
        });

        state.lastApiCall.set(url, promise);
        return await promise;
    } catch (err) {
        if (err.message === 'cancelled') throw err;
        throw err;
    }
}

function invalidateApiCache(pattern) {
    for (const key of state.apiCache.keys()) {
        if (key.includes(pattern)) {
            state.apiCache.delete(key);
        }
    }
}

const apiGet = (url, opts) => apiFetch(url, { ...opts, method: 'GET' });
const apiPost = (url, body, opts) => apiFetch(url, { ...opts, method: 'POST', body: JSON.stringify(body) });
const apiDelete = (url, opts) => apiFetch(url, { ...opts, method: 'DELETE' });

// ── Toast & Loading ──────────────────────────────────────────────────────

function showToast(message, type = 'info', duration = CONFIG.TOAST_DURATION) {
    if (!state.toastContainer) {
        state.toastContainer = document.getElementById('toast-container') || createToastContainer();
    }

    const toast = document.createElement('div');
    const colors = { info: 'var(--ac)', success: 'var(--gn)', warning: 'var(--am)', danger: 'var(--rd)' };
    toast.style.cssText = `padding:1rem;margin-bottom:.5rem;background:var(--s1);border:1px solid ${colors[type]};border-radius:8px;color:var(--tx);box-shadow:0 4px 12px rgba(0,0,0,.3);animation:slideIn .3s ease-out;display:flex;align-items:center;gap:.5rem`;

    const icons = { success: '✓', danger: '✗', warning: '⚠', info: 'ℹ' };
    toast.innerHTML = `<span style="color:${colors[type]};font-size:1.2rem">${icons[type]}</span><span>${message}</span>`;
    state.toastContainer.appendChild(toast);

    setTimeout(() => {
        toast.style.opacity = '0';
        toast.style.transform = 'translateX(100%)';
        toast.style.transition = 'all 0.3s ease-out';
        setTimeout(() => toast.remove(), 300);
    }, duration);
}

function createToastContainer() {
    const div = document.createElement('div');
    div.id = 'toast-container';
    document.body.appendChild(div);
    state.toastContainer = div;
    return div;
}

function showLoading(show = true) {
    const overlay = $('#loading-overlay', true);
    if (overlay) {
        overlay.style.display = show ? 'flex' : 'none';
    }
}

// ── Navigation ───────────────────────────────────────────────────────────

function initNavigation() {
    const nav = document.querySelector('nav');
    if (!nav) return;

    // Event delegation
    nav.addEventListener('click', (e) => {
        const item = e.target.closest('.nav-item');
        if (item?.dataset.section) {
            e.preventDefault();
            navigateTo(item.dataset.section);
        }
    });

    // Logout
    const logoutBtn = $('#btn-logout') || document.getElementById('btn-logout');
    logoutBtn?.addEventListener('click', async () => {
        if (confirm('লগআউট করতে চান?')) {
            try {
                await fetch('/admin/logout', { method: 'POST' });
                window.location.href = '/admin/login';
            } catch (err) {
                showToast('লগআউট ব্যর্থ:', 'danger');
            }
        }
    });
}

function navigateTo(page) {
    // Cancel pending requests
    if (state.abortController) {
        state.abortController.abort();
    }

    // Cleanup previous page
    cleanupCurrentPage();

    // Update nav state
    $$('.nav-item').forEach(n => n.classList.remove('active'));
    const activeNav = document.querySelector(`[data-section="${page}"]`);
    activeNav?.classList.add('active');

    // Show section
    document.querySelectorAll('.content-section').forEach(s => s.style.display = 'none');
    const section = document.getElementById(page);
    if (section) section.style.display = 'block';

    // Update title
    const titles = {
        drivers: 'ড্রাইভার তালিকা',
        'add-driver': 'নতুন ড্রাইভার',
        stats: 'সিস্টেম স্ট্যাট',
        logs: 'সিস্টেম লগ',
        analytics: 'এনালিটিক্স',
        system: 'সিস্টেম সেটিংস'
    };
    const titleEl = $('#page-title') || document.getElementById('page-title');
    if (titleEl) titleEl.textContent = titles[page] || page;

    state.currentPage = page;

    // Lazy load page data
    switch (page) {
        case 'drivers':
            loadDrivers();
            break;
        case 'stats':
            loadStats();
            break;
        case 'logs':
            loadLogs();
            break;
        case 'analytics':
            requestAnimationFrame(loadAnalytics);
            break;
        case 'system':
            loadSystemConfig();
            break;
        case 'add-driver':
            document.getElementById('add-driver-form')?.reset();
            break;
    }
}

function cleanupCurrentPage() {
    // Destroy charts
    Object.values(state.charts).forEach(chart => {
        if (chart) chart.destroy();
    });
    state.charts = { weekly: null, topDrivers: null, hourly: null };

    // Clear timeout
    if (state.resizeTimeout) {
        clearTimeout(state.resizeTimeout);
    }

    // Clear DOM cache
    clearDomCache();
}

// ── Polling with Visibility Awareness ────────────────────────────────────

function startPolling() {
    stopPolling();

    const poll = () => {
        state.isPageVisible = !document.hidden;
        state.pollIntervalMs = state.isPageVisible ? CONFIG.POLL_INTERVAL_ACTIVE : CONFIG.POLL_INTERVAL_HIDDEN;

        if (state.currentPage === 'dashboard' || state.currentPage === 'sessions') {
            navigateTo(state.currentPage);
        }

        // Reset interval to new timing
        stopPolling();
        state.pollInterval = setInterval(poll, state.pollIntervalMs);
    };

    poll(); // Initial poll after interval
}

function stopPolling() {
    if (state.pollInterval) {
        clearInterval(state.pollInterval);
        state.pollInterval = null;
    }
}

// Track visibility
document.addEventListener('visibilitychange', () => {
    state.isPageVisible = !document.hidden;
    if (state.isPageVisible && state.currentPage === 'dashboard') {
        loadDashboard();
    }
});

// ── Dashboard ────────────────────────────────────────────────────────────

async function loadDashboard() {
    showLoading(true);
    try {
        const [stats, active] = await Promise.all([
            apiGet('/api/admin/stats'),
            apiGet('/api/admin/sessions/active')
        ]);

        if (!stats || !active) return;

        const totalDrivers = $('#stat-total-drivers');
        const activeSessions = $('#stat-active-sessions');
        const driveHours = $('#stat-drive-hours');
        const faceStatus = $('#stat-face-status');

        if (totalDrivers) totalDrivers.textContent = stats.total_drivers || 0;
        if (activeSessions) activeSessions.textContent = active.sessions?.length || 0;
        if (driveHours) driveHours.textContent = (stats.drive_hours_today || 0).toFixed(1);
        if (faceStatus) {
            faceStatus.textContent = stats.face_recognition === 'active' ? '🟢 Active' : '⚪ Mock';
        }

        state.activeSessions = active.sessions || [];
        updateActivityFeed(active);

        if (state.currentPage === 'dashboard') {
            drawWeeklyChart();
        }

    } catch (err) {
        if (err.message !== 'cancelled' && err.message !== 'Request cancelled') {
            console.error('Dashboard load failed:', err);
        }
    } finally {
        showLoading(false);
    }
}

function updateActivityFeed(activeData) {
    const feed = $('#activity-feed');
    if (!feed) return;

    // Placeholder - can be enhanced
    sessionCount = activeData.sessions?.length || 0;
    if (sessionCount > 0) {
        feed.innerHTML = `<li class="activity-item"><div class="activity-text">${sessionCount}活跃会话</div></li>`;
    } else {
        feed.innerHTML = '<li class="activity-item"><div class="activity-text">无活动会话</div></li>';
    }
}

// ── Charts ────────────────────────────────────────────────────────────────

const chartColors = {
    primary: 'rgba(59, 130, 246, 0.8)',
    primaryLight: 'rgba(59, 130, 246, 0.2)',
    success: 'rgba(34, 197, 94, 0.8)',
    successLight: 'rgba(34, 197, 94, 0.2)',
    warning: 'rgba(245, 158, 11, 0.8)',
    warningLight: 'rgba(245, 158, 11, 0.2)'
};

function destroyChart(chart) {
    if (chart?.destroy) {
        chart.destroy();
    }
}

function drawWeeklyChart() {
    const canvas = document.getElementById('weeklyChart');
    if (!canvas) return;

    destroyChart(state.charts.weekly);

    state.charts.weekly = new Chart(canvas.getContext('2d'), {
        type: 'line',
        data: {
            labels: ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'],
            datasets: [{
                label: 'Hours Driven',
                data: [0, 0, 0, 0, 0, 0, 0],
                borderColor: chartColors.primary,
                backgroundColor: chartColors.primaryLight,
                fill: true,
                tension: 0.4,
                pointRadius: 4,
                pointHoverRadius: 6
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: true,
            plugins: { legend: { display: false } },
            scales: {
                x: { grid: { color: 'rgba(255,255,255,0.05)' }, ticks: { color: '#9ca3af' } },
                y: { grid: { color: 'rgba(255,255,255,0.05)' }, ticks: { color: '#9ca3af', callback: v => v + 'h' }, beginAtZero: true }
            }
        }
    });
}

// ── Drivers ──────────────────────────────────────────────────────────────

async function loadDrivers() {
    showLoading(true);
    try {
        const data = await apiGet('/api/admin/drivers');
        const tbody = $('#drivers-table');
        if (!tbody) return;

        if (!data.drivers?.length) {
            tbody.innerHTML = '<tr><td colspan="6">কোনো ড্রাইভার নেই</td></tr>';
            return;
        }

        const fragment = document.createDocumentFragment();
        data.drivers.forEach(d => {
            const tr = document.createElement('tr');
            tr.innerHTML = `
                <td><code style="color:var(--ac);font-family:Courier New">${d.license}</code></td>
                <td>${d.name}</td>
                <td>${d.vehicle}</td>
                <td>${d.face_file ? '<span class="badge green">✅ আছে</span>' : '<span class="badge yellow">❌ নেই</span>'}</td>
                <td>${d.active ? '<span class="badge green">সক্রিয়</span>' : '<span class="badge red">নিষ্ক্রিয়</span>'}</td>
                <td>
                    <button class="btn btn-sm btn-blue" onclick="openFaceModal('${d.license}','${d.name}')">📷 মুখ যোগ</button>
                    <button class="btn btn-sm btn-red" onclick="deleteDriver('${d.license}')">🗑️</button>
                </td>
            `;
            fragment.appendChild(tr);
        });

        tbody.innerHTML = '';
        tbody.appendChild(fragment);

    } catch (err) {
        if (err.message !== 'cancelled') {
            const tbody = $('#drivers-table');
            if (tbody) tbody.innerHTML = '<tr><td colspan="6">লোড ব্যর্থ</td></tr>';
        }
    } finally {
        showLoading(false);
    }
}

async function deleteDriver(license) {
    if (!confirm(`নিশ্চিত: ${license} ডিলিট করবেন?`)) return;

    showLoading(true);
    try {
        await apiDelete(`/api/admin/delete_driver/${license}`);
        showToast('ড্রাইভার ডিলিট হয়েছে', 'success');
        invalidateApiCache('/drivers');
        await loadDrivers();
    } catch (err) {
        if (err.message !== 'cancelled') {
            showToast('ডিলিট ব্যর্থ: ' + err.message, 'danger');
        }
    } finally {
        showLoading(false);
    }
}

// ── Face Registration ────────────────────────────────────────────────────

window.openFaceModal = openFaceModal;
window.closeFaceModal = closeFaceModal;
window.saveFace = saveFace;

function openFaceModal(license, name) {
    state.currentDriverLicense = license;
    const nameEl = $('#face-driver-name');
    if (nameEl) nameEl.textContent = `ড্রাইভার: ${name} (${license})`;

    const img = $('#preview-img');
    const placeholder = $('#preview-placeholder');
    const video = $('#webcam-video');
    const stopBtn = $('#stop-cam-btn');
    const alertEl = $('#face-alert');
    const modal = $('#face-modal');

    if (img) { img.style.display = 'none'; img.src = ''; }
    if (placeholder) placeholder.style.display = 'block';
    if (video) video.style.display = 'none';
    if (stopBtn) stopBtn.style.display = 'none';
    if (alertEl) { alertEl.className = 'alert'; alertEl.textContent = ''; }
    if (modal) modal.classList.add('show');

    stopWebcam();
}

function closeFaceModal() {
    stopWebcam();
    const modal = $('#face-modal');
    if (modal) modal.classList.remove('show');
    state.currentDriverLicense = null;
    clearDomCache();
}

function previewFace(e) {
    const file = e.target.files?.[0];
    if (!file) return;
    stopWebcam();

    const reader = new FileReader();
    reader.onload = (evt) => {
        const img = $('#preview-img');
        const placeholder = $('#preview-placeholder');
        if (img) {
            img.src = evt.target.result;
            img.style.display = 'block';
        }
        if (placeholder) placeholder.style.display = 'none';
    };
    reader.readAsDataURL(file);
}

async function startWebcam() {
    try {
        const stream = await navigator.mediaDevices.getUserMedia({
            video: { facingMode: 'user', width: 640, height: 480 }
        });
        state.webcamStream = stream;

        const video = $('#webcam-video');
        const stopBtn = $('#stop-cam-btn');
        const placeholder = $('#preview-placeholder');

        if (video) {
            video.srcObject = stream;
            video.style.display = 'block';
        }
        if (placeholder) placeholder.style.display = 'none';
        if (stopBtn) stopBtn.style.display = 'inline-flex';

        showAlert('face-alert', 'ওয়েবক্যাম চালু। ক্লিক করে ক্যাপচার করুন', 'info');
    } catch (err) {
        showAlert('face-alert', 'ওয়েবক্যাম অ্যাক্সেস সমস্যা: ' + err.message, 'danger');
    }
}

function stopWebcam() {
    if (state.webcamStream) {
        state.webcamStream.getTracks().forEach(track => track.stop());
        state.webcamStream = null;
        const video = $('#webcam-video');
        const stopBtn = $('#stop-cam-btn');
        if (video) video.style.display = 'none';
        if (stopBtn) stopBtn.style.display = 'none';
    }
}

window.saveFace = async function() {
    if (!state.currentDriverLicense) {
        showAlert('face-alert', 'লাইসেন্স নম্বর পাওয়া যায়নি', 'danger');
        return;
    }

    const img = document.querySelector('#face-preview img');
    if (!img || img.style.display === 'none') {
        showAlert('face-alert', 'কোনো ছবি নির্বাচন করা হয়নি', 'danger');
        return;
    }

    showLoading(true);
    try {
        const data = await apiPost('/api/admin/register_face', {
            license: state.currentDriverLicense,
            image: img.src
        });
        showAlert('face-alert', data.message, 'success');
        invalidateApiCache('/drivers');
        setTimeout(() => {
            closeFaceModal();
            loadDrivers();
        }, 1000);
    } catch (err) {
        if (err.message !== 'cancelled') {
            showAlert('face-alert', 'সেভ ব্যর্থ: ' + err.message, 'danger');
        }
    } finally {
        showLoading(false);
    }
};

function showAlert(id, msg, type) {
    const el = document.getElementById(id);
    if (!el) return;
    el.textContent = msg;
    el.className = `alert show ${type === 'success' ? 'alert-success' : 'alert-danger'}`;
}

// ── Stats ─────────────────────────────────────────────────────────────────

async function loadStats() {
    showLoading(true);
    try {
        const data = await apiGet('/api/admin/stats');

        const elTotal = $('#stat-total-drivers');
        const elSessions = $('#stat-sessions-today');
        const elHours = $('#stat-drive-hours');
        const elFace = $('#stat-face');
        const elHardware = $('#stat-hardware');
        const elUptime = $('#stat-uptime');

        if (elTotal) elTotal.textContent = data.total_drivers || 0;
        if (elSessions) elSessions.textContent = data.sessions_today || 0;
        if (elHours) elHours.textContent = (data.drive_hours_today || 0).toFixed(1);
        if (elFace) {
            elFace.textContent = data.face_recognition === 'active' ? '✅ সক্রিয়' : '⚪ Mock';
            elFace.className = 'stat-value ' + (data.face_recognition === 'active' ? 'green' : '');
        }
        if (elHardware) {
            elHardware.textContent = data.hardware === 'real' ? '⚡ Real' : '🔵 Mock';
            elHardware.className = 'stat-value ' + (data.hardware === 'real' ? 'green' : '');
        }
        if (elUptime) elUptime.textContent = data.server_uptime || '-';

    } catch (err) {
        if (err.message !== 'cancelled') {
            console.error('Stats load failed:', err);
        }
    } finally {
        showLoading(false);
    }
}

// ── Logs ─────────────────────────────────────────────────────────────────

async function loadLogs() {
    showLoading(true);
    try {
        const filter = $('#log-filter')?.value || 'all';
        const data = await apiGet(`/api/admin/logs?filter=${filter}&limit=100`);
        const container = $('#logs-list');
        if (!container) return;

        if (!data.logs?.length) {
            container.innerHTML = 'কোনো লög নেই';
            return;
        }

        const fragment = document.createDocumentFragment();
        data.logs.forEach(log => {
            const div = document.createElement('div');
            div.className = 'log-entry';
            div.innerHTML = `
                <div class="log-time">${new Date(log.timestamp).toLocaleString('bn-BD')}</div>
                <div class="log-type ${log.type?.toLowerCase()}">${log.type}</div>
                <div>${log.message}${log.license ? ` (${log.license})` : ''}</div>
            `;
            fragment.appendChild(div);
        });

        container.innerHTML = '';
        container.appendChild(fragment);

    } catch (err) {
        if (err.message !== 'cancelled') {
            console.error('Logs load failed:', err);
        }
    } finally {
        showLoading(false);
    }
}

// ── Analytics ────────────────────────────────────────────────────────────

async function loadAnalytics() {
    showLoading(true);
    try {
        const days = parseInt($('#analytics-range')?.value) || 7;

        const [usage, hourly] = await Promise.all([
            apiGet(`/api/admin/analytics/driver-usage?days=${days}`),
            apiGet(`/api/admin/analytics/hourly?days=${days}`)
        ]);

        if (!usage || !hourly) return;

        drawTopDriversChart(usage.drivers || []);
        drawHourlyChart(hourly.hourly || []);

    } catch (err) {
        if (err.message !== 'cancelled') {
            console.error('Analytics load failed:', err);
            showToast('এনালিটিকস লোড ব্যর্থ', 'danger');
        }
    } finally {
        showLoading(false);
    }
}

function drawTopDriversChart(drivers) {
    const canvas = document.getElementById('top-drivers-chart');
    if (!canvas) return;

    destroyChart(state.charts.topDrivers);

    const sortedDrivers = [...drivers]
        .sort((a, b) => b.hours - a.hours)
        .slice(0, 10);

    if (sortedDrivers.length === 0) {
        const ctx = canvas.getContext('2d');
        ctx.clearRect(0, 0, canvas.width, canvas.height);
        ctx.fillStyle = '#9ca3af';
        ctx.font = '14px sans-serif';
        ctx.textAlign = 'center';
        ctx.fillText('No data available', canvas.width / 2, canvas.height / 2);
        return;
    }

    const ctx = canvas.getContext('2d');
    const labels = sortedDrivers.map(d => {
        const name = d.name.length > 15 ? d.name.substring(0, 15) + '...' : d.name;
        return `${name} (${d.license})`;
    });
    const data = sortedDrivers.map(d => parseFloat(d.hours.toFixed(2)));

    const backgroundColors = data.map((_, idx) => {
        const alpha = 0.8 - Math.min(idx * 0.05, 0.5);
        return `rgba(59, 130, 246, ${alpha})`;
    });

    state.charts.topDrivers = new Chart(ctx, {
        type: 'bar',
        data: {
            labels: labels,
            datasets: [{
                label: 'ড্রাইভিং ঘণ্টা',
                data: data,
                backgroundColor: backgroundColors,
                borderRadius: 4,
                barThickness: 20
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: {
                legend: { display: false },
                tooltip: {
                    callbacks: {
                        label: function(context) {
                            const driver = sortedDrivers[context.dataIndex];
                            return [
                                `নাম: ${driver.name}`,
                                `লাইসেন্স: ${driver.license}`,
                                `ঘণ্টা: ${driver.hours.toFixed(2)}`
                            ];
                        }
                    }
                }
            },
            scales: {
                x: {
                    grid: { color: 'rgba(255,255,255,0.05)' },
                    ticks: {
                        color: '#9ca3af',
                        font: { size: 10 },
                        maxRotation: 45,
                        minRotation: 45
                    }
                },
                y: {
                    grid: { color: 'rgba(255,255,255,0.05)' },
                    ticks: {
                        color: '#9ca3af',
                        callback: (value) => value + 'h'
                    },
                    beginAtZero: true
                }
            }
        }
    });
}

function drawHourlyChart(hourlyData) {
    const canvas = document.getElementById('trend-chart');
    if (!canvas) return;

    destroyChart(state.charts.hourly);

    if (!hourlyData?.length) {
        const ctx = canvas.getContext('2d');
        ctx.clearRect(0, 0, canvas.width, canvas.height);
        ctx.fillStyle = '#9ca3af';
        ctx.font = '14px sans-serif';
        ctx.textAlign = 'center';
        ctx.fillText('No data available', canvas.width / 2, canvas.height / 2);
        return;
    }

    const ctx = canvas.getContext('2d');
    const labels = hourlyData.map(h => `${h.hour}:00`);
    const data = hourlyData.map(h => parseFloat(h.hours.toFixed(2)));

    const gradient = ctx.createLinearGradient(0, 0, 0, canvas.height);
    gradient.addColorStop(0, 'rgba(245, 158, 11, 0.5)');
    gradient.addColorStop(1, 'rgba(245, 158, 11, 0.0)');

    state.charts.hourly = new Chart(ctx, {
        type: 'line',
        data: {
            labels: labels,
            datasets: [{
                label: 'ড্রাইভিং ঘণ্টা',
                data: data,
                borderColor: chartColors.warning,
                backgroundColor: gradient,
                fill: true,
                tension: 0.4,
                pointRadius: 4,
                pointBackgroundColor: chartColors.warning,
                pointBorderColor: '#fff',
                pointBorderWidth: 2,
                pointHoverRadius: 6
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: {
                legend: { display: false },
                tooltip: {
                    callbacks: {
                        label: function(context) {
                            return `${context.parsed.y.toFixed(2)} ঘণ্টা`;
                        }
                    }
                }
            },
            scales: {
                x: {
                    grid: { color: 'rgba(255,255,255,0.05)', drawBorder: false },
                    ticks: {
                        color: '#9ca3af',
                        maxRotation: 45,
                        minRotation: 45,
                        font: { size: 10 }
                    }
                },
                y: {
                    grid: { color: 'rgba(255,255,255,0.05)' },
                    ticks: {
                        color: '#9ca3af',
                        callback: (value) => value + 'h'
                    },
                    beginAtZero: true
                }
            },
            animation: {
                duration: 500,
                easing: 'easeOutQuart'
            }
        }
    });
}

window.exportAnalyticsCSV = function() {
    const days = $('#analytics-range')?.value || 7;
    window.location.href = `/api/admin/export/analytics?days=${days}&format=csv`;
};

// ── System Config ────────────────────────────────────────────────────────

async function loadSystemConfig() {
    showLoading(true);
    try {
        const data = await apiGet('/api/admin/config');

        const daily = $('#sys-daily');
        const cont = $('#sys-cont');
        const weekly = $('#sys-weekly');
        const rest = $('#sys-rest');
        const warn = $('#sys-warn');

        if (daily) daily.value = formatSecondsToTime(data.hours.daily_limit_sec);
        if (cont) cont.value = formatSecondsToTime(data.hours.cont_limit_sec);
        if (weekly) weekly.value = Math.round(data.hours.weekly_limit_sec / 3600);
        if (rest) rest.value = Math.round(data.hours.rest_required_sec / 60);
        if (warn) warn.value = Math.round(data.hours.warn_before_sec / 60);

        const mock = $('#sys-mock');
        const port = $('#sys-port');
        if (mock) mock.checked = data.other.hardware_mock;
        if (port) port.value = data.other.arduino_port || '';

        const tolSlider = $('#sys-tolerance');
        const tolValue = $('#tolerance-value');
        if (tolSlider) {
            tolSlider.value = data.other.face_tolerance || 0.5;
            if (tolValue) tolValue.textContent = (data.other.face_tolerance || 0.5).toFixed(2);
        }

        state.sysPorts = [];
        state.sysCurrentPort = null;
        state.sysIsMock = data.other.hardware_mock;
        await refreshPorts();
        updateHwStatus();

        showToast('কনফিগ লোড হয়েছে', 'success');

    } catch (err) {
        if (err.message !== 'cancelled') {
            showToast('লোড ব্যর্থ: ' + err.message, 'danger');
        }
    } finally {
        showLoading(false);
    }
}

async function saveSystemConfig() {
    const dailySec = parseTimeToSeconds($('#sys-daily')?.value || '0');
    const contSec = parseTimeToSeconds($('#sys-cont')?.value || '0');
    const weeklyHours = parseInt($('#sys-weekly')?.value || '0');
    const restMin = parseInt($('#sys-rest')?.value || '0');
    const warnMin = parseInt($('#sys-warn')?.value || '0');
    const tolerance = parseFloat($('#sys-tolerance')?.value || '0.5');
    const isMock = $('#sys-mock')?.checked || false;
    const port = $('#sys-port')?.value || '';

    if (dailySec <= 0 || contSec <= 0 || weeklyHours <= 0 || restMin <= 0) {
        showToast('সব ফিল্ড প্রয়োজন', 'danger');
        return;
    }

    showLoading(true);
    try {
        const payload = {
            daily_limit_sec: dailySec,
            cont_limit_sec: contSec,
            weekly_limit_sec: weeklyHours * 3600,
            rest_required_sec: restMin * 60,
            warn_before_sec: warnMin * 60,
            face_tolerance: tolerance,
            hardware_mock: isMock ? 1 : 0,
            arduino_port: port
        };

        const data = await apiPost('/api/admin/config', payload);
        showToast(data.message, 'success');
        invalidateApiCache('/config');
    } catch (err) {
        if (err.message !== 'cancelled') {
            showToast('সেভ ব্যর্থ: ' + err.message, 'danger');
        }
    } finally {
        showLoading(false);
    }
}

async function resetSystemConfig() {
    if (!confirm('সব কনফিগ ডিফল্টে রিসেট করবেন?')) return;

    showLoading(true);
    try {
        const data = await apiPost('/api/admin/config/reset', {});
        showToast(data.message, 'success');
        if (data.ok) setTimeout(loadSystemConfig, 500);
        invalidateApiCache('/config');
    } catch (err) {
        if (err.message !== 'cancelled') {
            showToast('রিসেট ব্যর্থ: ' + err.message, 'danger');
        }
    } finally {
        showLoading(false);
    }
}

async function refreshPorts() {
    try {
        const data = await apiGet('/api/hardware/ports');
        sysPorts = data.ports || [];
        sysCurrentPort = data.current;
        sysIsMock = data.mock;

        const select = $('#sys-port');
        if (select) {
            select.innerHTML = '<option value="">-- Select Port --</option>';
            data.ports.forEach(p => {
                const opt = document.createElement('option');
                opt.value = p.device;
                opt.textContent = `${p.device} (${p.description})`;
                if (p.device === data.current) opt.selected = true;
                select.appendChild(opt);
            });
        }

        updateHwStatus();
    } catch (err) {
        if (err.message !== 'cancelled') {
            console.error('Failed to refresh ports:', err);
        }
    }
}

async function connectHardware() {
    const port = $('#sys-port')?.value;
    if (sysIsMock) {
        showToast('Mock mode: hardware connect needed', 'warning');
        return;
    }
    if (!port) {
        showToast('Select a COM port first', 'danger');
        return;
    }

    showLoading(true);
    try {
        const data = await apiPost('/api/hardware/test', { command: 'connect', port });
        if (data.success) {
            sysCurrentPort = data.current_port;
            sysIsMock = data.is_mock;
            showToast(data.message, 'success');
            updateHwStatus();
        } else {
            showToast(data.message, 'danger');
        }
    } catch (err) {
        if (err.message !== 'cancelled') {
            showToast('Connection error: ' + err.message, 'danger');
        }
    } finally {
        showLoading(false);
    }
}

function updateHwStatus() {
    const el = $('#hw-status-text');
    if (el) {
        const text = sysIsMock ?
            '🔵 Mock Mode (Simulation)' :
            sysCurrentPort ? `⚡ Connected: ${sysCurrentPort}` : '⚪ Not Connected';
        const color = sysIsMock ? 'var(--am)' : (sysCurrentPort ? 'var(--gn)' : 'var(--mt)');
        el.innerHTML = `<strong>স্ট্যাটাস:</strong> <span style="color:${color}">${text}</span>`;
    }
}

window.sendHwCmd = async function(command) {
    if (sysIsMock) {
        showToast(`Mock mode: ${command} would be sent`, 'info');
        return;
    }

    showLoading(true);
    try {
        const data = await apiPost('/api/hardware/test', { command });
        if (data.success) {
            showToast(`${command} → ${data.message}`, 'success');
        } else {
            showToast(data.message, 'danger');
        }
    } catch (err) {
        if (err.message !== 'cancelled') {
            showToast('Command failed: ' + err.message, 'danger');
        }
    } finally {
        showLoading(false);
    }
};

// ── Database ─────────────────────────────────────────────────────────────

async function loadDatabaseInfo() {
    showLoading(true);
    try {
        const [stats, info] = await Promise.all([
            apiGet('/api/admin/stats'),
            apiGet('/api/admin/database/info')
        ]);

        const pathEl = $('#db-path');
        const sizeEl = $('#db-size');
        const driversEl = $('#db-drivers');
        const sessionsEl = $('#db-sessions');
        const logsEl = $('#db-logs');

        if (pathEl) pathEl.textContent = info.path || 'data/drivers.db';
        if (sizeEl) sizeEl.textContent = info.size || 'unknown';
        if (driversEl) driversEl.textContent = stats.total_drivers || 0;
        if (sessionsEl) sessionsEl.textContent = stats.sessions_today || 0;
        if (logsEl) logsEl.textContent = info.logs_count || 0;

    } catch (err) {
        if (err.message !== 'cancelled') {
            console.error('Database info load failed:', err);
        }
    } finally {
        showLoading(false);
    }
}

// ── Utilities ────────────────────────────────────────────────────────────

function formatDuration(seconds) {
    const h = Math.floor(seconds / 3600);
    const m = Math.floor((seconds % 3600) / 60);
    const s = seconds % 60;
    if (h > 0) return `${h}:${m.toString().padStart(2, '0')}:${s.toString().padStart(2, '0')}`;
    return `${m}:${s.toString().padStart(2, '0')}`;
}

function formatSecondsToTime(seconds) {
    const h = Math.floor(seconds / 3600);
    const m = Math.floor((seconds % 3600) / 60);
    return `${h}:${m.toString().padStart(2, '0')}`;
}

function parseTimeToSeconds(str) {
    if (!str) return 0;
    const parts = str.split(':').map(Number);
    if (parts.length === 2) return (parts[0] * 3600) + (parts[1] * 60);
    if (parts.length === 3) return (parts[0] * 3600) + (parts[1] * 60) + parts[2];
    return 0;
}

// ── Throttle & Debounce ──────────────────────────────────────────────────

function debounce(func, wait) {
    let timeout;
    return function(...args) {
        clearTimeout(timeout);
        timeout = setTimeout(() => func.apply(this, args), wait);
    };
}

function throttle(func, limit) {
    let inThrottle;
    return function(...args) {
        if (!inThrottle) {
            func.apply(this, args);
            inThrottle = true;
            setTimeout(() => inThrottle = false, limit);
        }
    };
}

// Throttled resize handler
const handleResize = throttle(() => {
    Object.values(state.charts).forEach(chart => {
        if (chart?.resize) chart.resize();
    });
}, CONFIG.RESIZE_DEBOUNCE);

window.addEventListener('resize', handleResize, { passive: true });

// ── Entry Point ──────────────────────────────────────────────────────────

function initApp() {
    initNavigation();
    loadDashboard();
    startPolling();
}

if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initApp);
} else {
    // DOM already loaded (script at end of body)
    initApp();
}

// ── Cleanup ─────────────────────────────────────────────────────────────

window.addEventListener('beforeunload', () => {
    stopPolling();
    if (state.abortController) {
        state.abortController.abort();
    }
    if (state.webcamStream) {
        state.webcamStream.getTracks().forEach(track => track.stop());
    }
});

// Debug API (dev mode only)
if (typeof window !== 'undefined' && location.hostname === 'localhost') {
    window.AdminDebug = {
        clearCache: () => {
            state.apiCache.clear();
            state.domCache.clear();
            showToast('Cache cleared', 'success');
        },
        getState: () => {
            const stats = {
                cacheSize: state.apiCache.size,
                domCacheSize: state.domCache.size,
                currentPage: state.currentPage,
                isPageVisible: state.isPageVisible
            };
            console.table(stats);
            return stats;
        },
        invalidate: invalidateApiCache
    };
}
