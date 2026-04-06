#!/usr/bin/env python3
import re

# Read the file
with open(r'C:\Users\mahin\truck_monitor\templates\admin.html', 'r', encoding='utf-8') as f:
    content = f.read()

# Define the new simplified JS functions block
new_js_functions = '''
// ── Simplified System Configuration ──
let sysPorts = [];
let sysCurrentPort = null;
let sysIsMock = true;

// Helper: Parse "8:00" or "8:00:00" format to seconds
function parseTimeToSeconds(str) {
    if (!str) return 0;
    const parts = str.split(':').map(Number);
    if (parts.length === 2) {
        return (parts[0] * 3600) + (parts[1] * 60);
    } else if (parts.length === 3) {
        return (parts[0] * 3600) + (parts[1] * 60) + parts[2];
    }
    return 0;
}

// Helper: Format seconds to "H:MM" string
function formatSecondsToTime(seconds) {
    const h = Math.floor(seconds / 3600);
    const m = Math.floor((seconds % 3600) / 60);
    return `${h}:${m.toString().padStart(2, '0')}`;
}

// Load system config into UI
async function loadSystemConfig() {
    showLoading(true);
    try {
        const res = await fetch('/api/admin/config');
        const data = await res.json();

        // Set time inputs
        document.getElementById('sys-daily').value = formatSecondsToTime(data.hours.daily_limit_sec);
        document.getElementById('sys-cont').value = formatSecondsToTime(data.hours.cont_limit_sec);
        document.getElementById('sys-weekly').value = Math.round(data.hours.weekly_limit_sec / 3600);
        document.getElementById('sys-rest').value = Math.round(data.hours.rest_required_sec / 60);
        document.getElementById('sys-warn').value = Math.round(data.hours.warn_before_sec / 60);

        // Set hardware controls
        document.getElementById('sys-mock').checked = data.other.hardware_mock;
        document.getElementById('sys-port').value = data.other.arduino_port || '';

        // Update hardware status
        sysIsMock = data.other.hardware_mock;
        sysCurrentPort = data.other.arduino_port;
        updateHwStatus();

        showToast('কনফিগ লোড হয়েছে', 'success');
    } catch (err) {
        showToast('লোড ব্যর্থ: ' + err.message, 'danger');
    } finally {
        showLoading(false);
    }
}

// Save system config from UI
async function saveSystemConfig() {
    showLoading(true);
    try {
        const dailySec = parseTimeToSeconds(document.getElementById('sys-daily').value);
        const contSec = parseTimeToSeconds(document.getElementById('sys-cont').value);
        const weeklyHours = parseInt(document.getElementById('sys-weekly').value) || 0;
        const restMin = parseInt(document.getElementById('sys-rest').value) || 0;
        const warnMin = parseInt(document.getElementById('sys-warn').value) || 0;

        if (dailySec <= 0 || contSec <= 0 || weeklyHours <= 0 || restMin <= 0) {
            showToast('সব ফিল্ডumes daroor hai', 'danger');
            return;
        }

        const payload = {
            daily_limit_sec: dailySec,
            cont_limit_sec: contSec,
            weekly_limit_sec: weeklyHours * 3600,
            rest_required_sec: restMin * 60,
            warn_before_sec: warnMin * 60,
            hardware_mock: document.getElementById('sys-mock').checked ? 1 : 0,
            arduino_port: document.getElementById('sys-port').value
        };

        const res = await fetch('/api/admin/config', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify(payload)
        });
        const data = await res.json();
        showToast(data.message, data.ok ? 'success' : 'danger');
    } catch (err) {
        showToast('সেভ ব্যর্থ: ' + err.message, 'danger');
    } finally {
        showLoading(false);
    }
}

// Reset system config to defaults
async function resetSystemConfig() {
    if (!confirm('সব কনফিগ ডিফল্টে রিসেট করবেন?')) return;
    showLoading(true);
    try {
        const res = await fetch('/api/admin/config/reset', { method: 'POST' });
        const data = await res.json();
        showToast(data.message, 'success');
        if (data.ok) {
            setTimeout(loadSystemConfig, 500);
        }
    } catch (err) {
        showToast('রিসেট ব্যর্থ: ' + err.message, 'danger');
    } finally {
        showLoading(false);
    }
}

// Connect/Disconnect hardware
async function connectHardware() {
    const port = document.getElementById('sys-port').value;
    if (sysIsMock) {
        showToast('Mock mode: hardware connect needed', 'warning');
        return;
    }
    if (!port) {
        showToast('COM port select karo', 'danger');
        return;
    }

    showLoading(true);
    try {
        const res = await fetch('/api/hardware/test', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({ command: 'connect', port: port })
        });
        const data = await res.json();
        if (data.success) {
            sysCurrentPort = data.current_port;
            sysIsMock = data.is_mock;
            showToast(data.message, 'success');
            updateHwStatus();
        } else {
            showToast(data.message, 'danger');
        }
    } catch (err) {
        showToast('Connection error: ' + err.message, 'danger');
    } finally {
        showLoading(false);
    }
}

// Refresh available ports
async function refreshPorts() {
    showLoading(true);
    try {
        const res = await fetch('/api/hardware/ports');
        const data = await res.json();
        sysPorts = data.ports;
        sysCurrentPort = data.current;
        sysIsMock = data.mock;

        const select = document.getElementById('sys-port');
        select.innerHTML = '<option value="">-- Select Port --</option>';
        data.ports.forEach(p => {
            const opt = document.createElement('option');
            opt.value = p.device;
            opt.textContent = `${p.device} (${p.description})`;
            if (p.device === data.current) opt.selected = true;
            select.appendChild(opt);
        });

        updateHwStatus();
    } catch (err) {
        showToast('Failed to load ports: ' + err.message, 'danger');
    } finally {
        showLoading(false);
    }
}

// Update hardware status display
function updateHwStatus() {
    const txt = document.getElementById('hw-status-text');
    if (sysIsMock) {
        txt.innerHTML = '<strong>স্ট্যাটাস:</strong> 🔵 Mock Mode (সিমুলেশন)';
        txt.style.color = 'var(--am)';
    } else if (sysCurrentPort) {
        txt.innerHTML = `<strong>স্ট্যাটাস:</strong> ⚡ Real Hardware — ${sysCurrentPort}`;
        txt.style.color = 'var(--gn)';
    } else {
        txt.innerHTML = '<strong>স্ট্যাটাস:</strong> −− Not Connected';
        txt.style.color = 'var(--mt)';
    }
}

// Send hardware command (for LED test)
async function sendHwCmd(command) {
    if (sysIsMock) {
        showToast(`Mock mode: ${command} would be sent`, 'info');
        return;
    }
    showLoading(true);
    try {
        const res = await fetch('/api/hardware/test', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({ command: command })
        });
        const data = await res.json();
        if (data.success) {
            showToast(`${command} → ${data.message}`, 'success');
        } else {
            showToast(data.message, 'danger');
        }
    } catch (err) {
        showToast('Command failed: ' + err.message, 'danger');
    } finally {
        showLoading(false);
    }
}
'''

# Pattern to find and replace all old config functions and old hardware functions
# We'll find from "function formatHMS" up to (but not including) "function showAlertHw"
pattern = r'(function formatHMS\([\s\S]*?)(function showAlertHw)'

content_new = re.sub(pattern, new_js_functions + '\n\n// ', content, count=1)

# Write back
with open(r'C:\Users\mahin\truck_monitor\templates\admin.html', 'w', encoding='utf-8') as f:
    f.write(content_new)

print("✅ Replacement complete")
