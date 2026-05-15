document.addEventListener('DOMContentLoaded', () => {
    const urlParams = new URLSearchParams(window.location.search);
    const tokenParam = urlParams.get('token');
    if (tokenParam && !localStorage.getItem('token')) {
        localStorage.setItem('token', tokenParam);
    }
    const token = localStorage.getItem('token');
    const role = localStorage.getItem('role');
    if (!token) {
        window.location.href = 'login.html';
        return;
    }
    if (role && role !== 'admin') {
        window.location.href = 'login.html';
        return;
    }

    const updateProtectedLinks = () => {
        document.querySelectorAll('a[href$=".html"]').forEach((link) => {
            const href = link.getAttribute('href');
            if (!href || href.includes('login.html') || href.includes('signup.html') || href.includes('index.html')) return;
            const url = new URL(href, window.location.origin);
            if (!url.searchParams.get('token')) {
                url.searchParams.set('token', token);
                link.setAttribute('href', url.pathname + url.search);
            }
        });
    };
    updateProtectedLinks();

    // This page uses animate-on-scroll classes; make sure sections become visible.
    document.querySelectorAll('.animate-on-scroll').forEach((node) => {
        node.classList.add('is-visible');
    });

    const el = (id) => document.getElementById(id);
    const text = (id, value) => {
        const node = el(id);
        if (node) node.textContent = value;
    };
    const fmtDate = (iso) => {
        if (!iso) return '--';
        try {
            return iso.replace('T', ' ').slice(0, 16);
        } catch (_) {
            return String(iso);
        }
    };
    const asPct = (v) => (v === null || typeof v === 'undefined') ? '--' : `${(Number(v) * 100).toFixed(1)}%`;

    const adminStatus = el('admin-status');
    const apiHealthBadge = el('api-health-badge');
    const modelHealthBadge = el('model-health-badge');
    const logoutBtn = el('logout-btn');
    const refreshAllBtn = el('refresh-all-btn');

    const usersTableBody = document.querySelector('#users-table tbody');
    const userSearch = el('user-search');
    const userRoleFilter = el('user-role-filter');
    const userStatusFilter = el('user-status-filter');
    const selectedUserSummary = el('selected-user-summary');
    const selectedUserRole = el('selected-user-role');
    const selectedUserPassword = el('selected-user-password');
    const approveUserBtn = el('approve-user-btn');
    const rejectUserBtn = el('reject-user-btn');
    const activateUserBtn = el('activate-user-btn');
    const deactivateUserBtn = el('deactivate-user-btn');
    const saveRoleBtn = el('save-role-btn');
    const resetPasswordBtn = el('reset-password-btn');

    const activeModelSelect = el('active-model-select');
    const predictionThresholdInput = el('prediction-threshold-input');
    const modelEnabledSelect = el('model-enabled-select');
    const saveModelConfigBtn = el('save-model-config-btn');

    const highRiskThresholdInput = el('high-risk-threshold-input');
    const sessionTimeoutInput = el('session-timeout-input');
    const maintenanceModeSelect = el('maintenance-mode-select');
    const saveSettingsBtn = el('save-settings-btn');

    const auditActionFilter = el('audit-action-filter');
    const auditStatusFilter = el('audit-status-filter');
    const auditRoleFilter = el('audit-role-filter');
    const auditTableBody = document.querySelector('#audit-table tbody');

    const patientRecordSearch = el('patient-record-search');
    const patientRecordFilter = el('patient-record-filter');
    const exportPatientCsvBtn = el('export-patient-csv-btn');
    const patientRecordsTableBody = document.querySelector('#patient-records-table tbody');

    const state = {
        users: [],
        selectedUser: null,
        modelInfo: null,
        settings: null,
        patientRecords: [],
        debounceTimer: null
    };

    const setStatus = (message, ok = true) => {
        if (!adminStatus) return;
        adminStatus.textContent = message;
        adminStatus.classList.remove('good', 'warn');
        adminStatus.classList.add(ok ? 'good' : 'warn');
    };

    const apiFetch = async (path, options = {}) => {
        const url = new URL(path, window.location.origin);
        url.searchParams.set('token', token);
        const headers = {
            'Authorization': `Bearer ${token}`,
            'X-Auth-Token': token,
            ...(options.headers || {})
        };
        if (options.body && !headers['Content-Type']) {
            headers['Content-Type'] = 'application/json';
        }
        const res = await fetch(url.toString(), {
            ...options,
            headers
        });
        if (res.status === 401 || res.status === 403) {
            localStorage.removeItem('token');
            localStorage.removeItem('role');
            window.location.href = 'login.html';
            throw new Error('unauthorized');
        }
        return res;
    };

    const loadOverview = async () => {
        const res = await apiFetch('/admin/overview');
        if (!res.ok) throw new Error('overview_failed');
        const data = await res.json();
        text('kpi-total-users', String(data.totals.users));
        text('kpi-total-patients', String(data.totals.patients));
        text('kpi-preds-today', String(data.predictions.today));
        text('kpi-preds-week', String(data.predictions.week));
        text('kpi-active-doctors', String(data.totals.activeDoctors));
        text('kpi-high-risk', String(data.predictions.highRiskPatients));
        text('kpi-pending-approvals', String(data.totals.pendingApprovals));

        const uptime = Number(data.system.uptimeSeconds || 0);
        const hours = Math.floor(uptime / 3600);
        const mins = Math.floor((uptime % 3600) / 60);
        text('kpi-uptime', `${hours}h ${mins}m`);

        if (apiHealthBadge) {
            apiHealthBadge.textContent = `API: ${data.system.apiHealth}`;
            apiHealthBadge.classList.remove('good', 'warn');
            apiHealthBadge.classList.add(data.system.apiHealth === 'healthy' ? 'good' : 'warn');
        }
        if (modelHealthBadge) {
            modelHealthBadge.textContent = `Model: ${data.system.modelEnabled ? 'Enabled' : 'Disabled'}`;
            modelHealthBadge.classList.remove('good', 'warn');
            modelHealthBadge.classList.add(data.system.modelEnabled ? 'good' : 'warn');
        }
    };

    const statusLabel = (u) => {
        const active = u.isActive !== false;
        const approved = u.isApproved !== false;
        if (!approved) return 'Pending Approval';
        if (!active) return 'Inactive';
        return 'Active';
    };

    const filteredUsers = () => {
        const q = (userSearch?.value || '').trim().toLowerCase();
        const roleFilter = userRoleFilter?.value || 'all';
        const statusFilter = userStatusFilter?.value || 'all';
        return state.users.filter((u) => {
            const name = (u.fullName || '').toLowerCase();
            const email = (u.email || '').toLowerCase();
            const matchQ = !q || name.includes(q) || email.includes(q);
            const matchRole = roleFilter === 'all' || u.role === roleFilter;
            let matchStatus = true;
            if (statusFilter === 'pending') {
                matchStatus = u.isApproved === false;
            } else if (statusFilter === 'inactive') {
                matchStatus = u.isActive === false;
            } else if (statusFilter === 'active') {
                matchStatus = u.isActive !== false && u.isApproved !== false;
            }
            return matchQ && matchRole && matchStatus;
        });
    };

    const renderUsers = () => {
        if (!usersTableBody) return;
        usersTableBody.innerHTML = '';
        const list = filteredUsers();
        if (!list.length) {
            usersTableBody.innerHTML = '<tr><td colspan="4" style="opacity:0.7;">No matching users.</td></tr>';
            return;
        }
        list.forEach((u) => {
            const tr = document.createElement('tr');
            const selected = state.selectedUser && state.selectedUser.id === u.id;
            if (selected) tr.style.background = 'rgba(59,130,246,0.08)';
            tr.innerHTML = `
                <td><strong>${u.fullName || 'User'}</strong><div style="opacity:0.7; font-size:0.8rem;">${u.email || '--'}</div></td>
                <td>${u.role}</td>
                <td>${statusLabel(u)}</td>
                <td>${fmtDate(u.lastLogin)}</td>
            `;
            tr.style.cursor = 'pointer';
            tr.addEventListener('click', () => selectUser(u.id));
            usersTableBody.appendChild(tr);
        });
    };

    const loadUsers = async () => {
        const q = (userSearch?.value || '').trim();
        const path = q ? `/users?q=${encodeURIComponent(q)}` : '/users';
        const res = await apiFetch(path);
        if (!res.ok) throw new Error('users_failed');
        const data = await res.json();
        state.users = data.users || [];
        renderUsers();
    };

    const renderSelectedUser = () => {
        if (!selectedUserSummary) return;
        const u = state.selectedUser;
        if (!u) {
            selectedUserSummary.textContent = 'Select a user to manage account controls.';
            return;
        }
        selectedUserSummary.innerHTML = `
            <div><strong>${u.fullName || 'User'}</strong></div>
            <div style="opacity:0.8; margin-top:0.3rem;">${u.email || '--'}</div>
            <div style="opacity:0.8; margin-top:0.3rem;">Role: ${u.role}</div>
            <div style="opacity:0.8; margin-top:0.3rem;">Status: ${statusLabel(u)}</div>
            <div style="opacity:0.8; margin-top:0.3rem;">Last login: ${fmtDate(u.lastLogin)}</div>
        `;
        if (selectedUserRole) selectedUserRole.value = u.role || 'patient';
    };

    const selectUser = async (userId) => {
        const res = await apiFetch(`/users/${userId}`);
        if (!res.ok) throw new Error('user_detail_failed');
        const data = await res.json();
        const listMatch = state.users.find((u) => u.id === userId) || {};
        state.selectedUser = {
            id: data.user.id,
            fullName: data.user.fullName,
            email: data.user.email,
            role: data.user.role,
            createdAt: data.user.createdAt,
            lastLogin: data.user.lastLogin,
            isActive: data.user.isActive,
            isApproved: data.user.isApproved,
            details: data.details || {},
            ...listMatch
        };
        renderSelectedUser();
        renderUsers();
    };

    const patchSelectedStatus = async (patchPayload) => {
        if (!state.selectedUser) {
            setStatus('Admin: Select a user first', false);
            return;
        }
        const res = await apiFetch(`/users/${state.selectedUser.id}/status`, {
            method: 'PATCH',
            body: JSON.stringify(patchPayload)
        });
        if (!res.ok) {
            const msg = await res.text();
            throw new Error(msg || 'status_update_failed');
        }
        await loadUsers();
        await selectUser(state.selectedUser.id);
    };

    const loadModelInfo = async () => {
        const res = await apiFetch('/admin/model');
        if (!res.ok) throw new Error('model_info_failed');
        const data = await res.json();
        state.modelInfo = data;

        if (activeModelSelect) {
            activeModelSelect.innerHTML = '';
            (data.availableModels || []).forEach((name) => {
                const opt = document.createElement('option');
                opt.value = name;
                opt.textContent = name;
                activeModelSelect.appendChild(opt);
            });
            if (data.activeModel) activeModelSelect.value = data.activeModel;
        }
        if (predictionThresholdInput && typeof data.predictionThreshold !== 'undefined') {
            predictionThresholdInput.value = String(data.predictionThreshold);
        }
        if (modelEnabledSelect) {
            modelEnabledSelect.value = data.modelEnabled ? '1' : '0';
        }

        const metrics = data.metrics || {};
        text('metric-accuracy', asPct(metrics.accuracy));
        text('metric-auc', metrics.auc !== undefined ? Number(metrics.auc).toFixed(3) : '--');
        text('metric-f1', metrics.f1 !== undefined ? Number(metrics.f1).toFixed(3) : '--');
        text('metric-precision', metrics.precision !== undefined ? Number(metrics.precision).toFixed(3) : '--');
        text('metric-recall', metrics.recall !== undefined ? Number(metrics.recall).toFixed(3) : '--');
    };

    const saveModelConfig = async () => {
        const payload = {
            activeModel: activeModelSelect ? activeModelSelect.value : null,
            modelEnabled: modelEnabledSelect ? modelEnabledSelect.value === '1' : null,
            predictionThreshold: predictionThresholdInput ? Number(predictionThresholdInput.value) : null
        };
        const res = await apiFetch('/admin/model/config', {
            method: 'PUT',
            body: JSON.stringify(payload)
        });
        if (!res.ok) {
            const msg = await res.text();
            throw new Error(msg || 'save_model_failed');
        }
    };

    const loadSettings = async () => {
        const res = await apiFetch('/admin/settings');
        if (!res.ok) throw new Error('settings_failed');
        const data = await res.json();
        state.settings = data;
        if (highRiskThresholdInput) highRiskThresholdInput.value = String(data.highRiskThreshold);
        if (sessionTimeoutInput) sessionTimeoutInput.value = String(data.sessionTimeoutMinutes);
        if (maintenanceModeSelect) maintenanceModeSelect.value = data.maintenanceMode ? '1' : '0';
    };

    const saveSettings = async () => {
        const payload = {
            highRiskThreshold: highRiskThresholdInput ? Number(highRiskThresholdInput.value) : null,
            sessionTimeoutMinutes: sessionTimeoutInput ? Number(sessionTimeoutInput.value) : null,
            maintenanceMode: maintenanceModeSelect ? maintenanceModeSelect.value === '1' : null
        };
        const res = await apiFetch('/admin/settings', {
            method: 'PUT',
            body: JSON.stringify(payload)
        });
        if (!res.ok) {
            const msg = await res.text();
            throw new Error(msg || 'save_settings_failed');
        }
    };

    const loadAuditLogs = async () => {
        const params = new URLSearchParams();
        params.set('limit', '120');
        if (auditActionFilter && auditActionFilter.value.trim()) params.set('action', auditActionFilter.value.trim());
        if (auditStatusFilter && auditStatusFilter.value) params.set('status', auditStatusFilter.value);
        if (auditRoleFilter && auditRoleFilter.value) params.set('actor_role', auditRoleFilter.value);
        const res = await apiFetch(`/admin/audit-logs?${params.toString()}`);
        if (!res.ok) throw new Error('audit_failed');
        const data = await res.json();
        const logs = data.logs || [];
        if (!auditTableBody) return;
        auditTableBody.innerHTML = '';
        if (!logs.length) {
            auditTableBody.innerHTML = '<tr><td colspan="5" style="opacity:0.7;">No logs found.</td></tr>';
            return;
        }
        logs.forEach((log) => {
            const tr = document.createElement('tr');
            tr.innerHTML = `
                <td>${fmtDate(log.createdAt)}</td>
                <td>${log.action}</td>
                <td>${log.actor?.fullName || log.actor?.email || `User ${log.actorUserId || '--'}`}</td>
                <td>${log.targetType || '--'} ${log.targetId ? `#${log.targetId}` : ''}</td>
                <td>${log.status}</td>
            `;
            auditTableBody.appendChild(tr);
        });
    };

    const loadPatientRecords = async () => {
        const params = new URLSearchParams();
        if (patientRecordSearch && patientRecordSearch.value.trim()) {
            params.set('q', patientRecordSearch.value.trim());
        }
        if (patientRecordFilter && patientRecordFilter.value === 'flagged') {
            params.set('flagged_only', 'true');
        }
        const res = await apiFetch(`/admin/patient-records?${params.toString()}`);
        if (!res.ok) throw new Error('patient_records_failed');
        const data = await res.json();
        state.patientRecords = data.records || [];
        renderPatientRecords();
    };

    const renderPatientRecords = () => {
        if (!patientRecordsTableBody) return;
        patientRecordsTableBody.innerHTML = '';
        if (!state.patientRecords.length) {
            patientRecordsTableBody.innerHTML = '<tr><td colspan="5" style="opacity:0.7;">No patient records found.</td></tr>';
            return;
        }
        state.patientRecords.forEach((r) => {
            const tr = document.createElement('tr');
            const latestRisk = (r.latestRisk === null || typeof r.latestRisk === 'undefined')
                ? '--'
                : `${Number(r.latestRisk).toFixed(1)}%`;
            tr.innerHTML = `
                <td>
                    <strong>${r.fullName || 'Patient'}</strong>
                    <div style="opacity:0.7; font-size:0.8rem;">${r.email || '--'}</div>
                </td>
                <td>Age: ${r.age ?? '--'} | Gender: ${r.gender || '--'} | Race: ${r.race || '--'}</td>
                <td>${latestRisk}</td>
                <td>${r.isFlagged ? '<span style="color:var(--danger);">Flagged</span>' : '<span style="color:var(--safe);">OK</span>'}</td>
                <td><button class="pill-btn" data-delete-id="${r.patientId}">Delete</button></td>
            `;
            patientRecordsTableBody.appendChild(tr);
        });

        patientRecordsTableBody.querySelectorAll('button[data-delete-id]').forEach((btn) => {
            btn.addEventListener('click', async () => {
                const id = Number(btn.getAttribute('data-delete-id'));
                if (!id) return;
                if (!confirm(`Delete patient record ${id}? This removes related clinical rows.`)) return;
                try {
                    const res = await apiFetch(`/admin/patient-records/${id}`, { method: 'DELETE' });
                    if (!res.ok) throw new Error('delete_patient_failed');
                    await loadPatientRecords();
                    setStatus(`Admin: Deleted patient record ${id}`, true);
                } catch (_) {
                    setStatus('Admin: Failed to delete patient record', false);
                }
            });
        });
    };

    const downloadPatientCsv = () => {
        const params = new URLSearchParams();
        if (patientRecordSearch && patientRecordSearch.value.trim()) {
            params.set('q', patientRecordSearch.value.trim());
        }
        if (patientRecordFilter && patientRecordFilter.value === 'flagged') {
            params.set('flagged_only', 'true');
        }
        params.set('token', token);
        const url = `/admin/patient-records/export.csv?${params.toString()}`;
        const link = document.createElement('a');
        link.href = url;
        link.download = 'patient_records.csv';
        link.click();
    };

    const scheduleReload = (fn, delay = 200) => {
        if (state.debounceTimer) clearTimeout(state.debounceTimer);
        state.debounceTimer = setTimeout(() => {
            fn().catch(() => {
                // handled by callers
            });
        }, delay);
    };

    const refreshAll = async () => {
        setStatus('Admin: Refreshing...', true);
        try {
            await Promise.all([
                loadOverview(),
                loadUsers(),
                loadModelInfo(),
                loadSettings(),
                loadAuditLogs(),
                loadPatientRecords()
            ]);
            renderSelectedUser();
            setStatus('Admin: Synced', true);
        } catch (_) {
            setStatus('Admin: Refresh failed', false);
        }
    };

    if (logoutBtn) {
        logoutBtn.addEventListener('click', () => {
            localStorage.removeItem('token');
            localStorage.removeItem('role');
            window.location.href = 'login.html';
        });
    }
    if (refreshAllBtn) {
        refreshAllBtn.addEventListener('click', () => {
            refreshAll();
        });
    }

    if (userSearch) userSearch.addEventListener('input', () => scheduleReload(loadUsers, 250));
    if (userRoleFilter) userRoleFilter.addEventListener('change', renderUsers);
    if (userStatusFilter) userStatusFilter.addEventListener('change', renderUsers);

    if (approveUserBtn) {
        approveUserBtn.addEventListener('click', async () => {
            try {
                await patchSelectedStatus({ isApproved: true });
                setStatus('Admin: User approved', true);
            } catch (_) {
                setStatus('Admin: Approval failed', false);
            }
        });
    }
    if (rejectUserBtn) {
        rejectUserBtn.addEventListener('click', async () => {
            try {
                await patchSelectedStatus({ isApproved: false });
                setStatus('Admin: User rejected', true);
            } catch (_) {
                setStatus('Admin: Reject failed', false);
            }
        });
    }
    if (activateUserBtn) {
        activateUserBtn.addEventListener('click', async () => {
            try {
                await patchSelectedStatus({ isActive: true });
                setStatus('Admin: User activated', true);
            } catch (_) {
                setStatus('Admin: Activate failed', false);
            }
        });
    }
    if (deactivateUserBtn) {
        deactivateUserBtn.addEventListener('click', async () => {
            try {
                await patchSelectedStatus({ isActive: false });
                setStatus('Admin: User deactivated', true);
            } catch (_) {
                setStatus('Admin: Deactivate failed', false);
            }
        });
    }
    if (saveRoleBtn) {
        saveRoleBtn.addEventListener('click', async () => {
            if (!state.selectedUser || !selectedUserRole) {
                setStatus('Admin: Select a user first', false);
                return;
            }
            try {
                await patchSelectedStatus({ role: selectedUserRole.value });
                setStatus('Admin: Role updated', true);
            } catch (_) {
                setStatus('Admin: Role update failed', false);
            }
        });
    }
    if (resetPasswordBtn) {
        resetPasswordBtn.addEventListener('click', async () => {
            if (!state.selectedUser || !selectedUserPassword || !selectedUserPassword.value.trim()) {
                setStatus('Admin: Select user and enter password', false);
                return;
            }
            try {
                const res = await apiFetch(`/users/${state.selectedUser.id}/reset-password`, {
                    method: 'POST',
                    body: JSON.stringify({ password: selectedUserPassword.value.trim() })
                });
                if (!res.ok) throw new Error('reset_failed');
                selectedUserPassword.value = '';
                setStatus('Admin: Password reset', true);
            } catch (_) {
                setStatus('Admin: Password reset failed', false);
            }
        });
    }

    if (saveModelConfigBtn) {
        saveModelConfigBtn.addEventListener('click', async () => {
            try {
                await saveModelConfig();
                await Promise.all([loadModelInfo(), loadOverview(), loadAuditLogs()]);
                setStatus('Admin: Model config saved', true);
            } catch (_) {
                setStatus('Admin: Failed to save model config', false);
            }
        });
    }

    if (saveSettingsBtn) {
        saveSettingsBtn.addEventListener('click', async () => {
            try {
                await saveSettings();
                await Promise.all([loadSettings(), loadOverview(), loadAuditLogs()]);
                setStatus('Admin: Settings saved', true);
            } catch (_) {
                setStatus('Admin: Failed to save settings', false);
            }
        });
    }

    if (auditActionFilter) auditActionFilter.addEventListener('input', () => scheduleReload(loadAuditLogs, 300));
    if (auditStatusFilter) auditStatusFilter.addEventListener('change', () => loadAuditLogs().catch(() => setStatus('Admin: Failed to load audit logs', false)));
    if (auditRoleFilter) auditRoleFilter.addEventListener('change', () => loadAuditLogs().catch(() => setStatus('Admin: Failed to load audit logs', false)));

    if (patientRecordSearch) patientRecordSearch.addEventListener('input', () => scheduleReload(loadPatientRecords, 300));
    if (patientRecordFilter) patientRecordFilter.addEventListener('change', () => loadPatientRecords().catch(() => setStatus('Admin: Failed to load patient records', false)));
    if (exportPatientCsvBtn) {
        exportPatientCsvBtn.addEventListener('click', () => {
            downloadPatientCsv();
        });
    }

    refreshAll();
});
