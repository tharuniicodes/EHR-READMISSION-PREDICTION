document.addEventListener('DOMContentLoaded', () => {
    const urlParams = new URLSearchParams(window.location.search);
    const tokenParam = urlParams.get('token');
    if (tokenParam && !localStorage.getItem('token')) {
        localStorage.setItem('token', tokenParam);
    }
    const token = localStorage.getItem('token');
    if (!token) {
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

    const logoutBtn = document.getElementById('logout-btn');
    if (logoutBtn) {
        logoutBtn.addEventListener('click', () => {
            localStorage.removeItem('token');
            localStorage.removeItem('role');
            window.location.href = 'login.html';
        });
    }

    const patientTableBody = document.querySelector('#patient-table tbody');
    const patientDetail = document.getElementById('patient-detail');
    const riskFilter = document.getElementById('risk-filter');
    const sortBy = document.getElementById('sort-by');
    const patientSearch = document.getElementById('patient-search');
    const alertList = document.getElementById('alert-list');
    const alertCount = document.getElementById('alert-count');
    const caseloadSummary = document.getElementById('caseload-summary');
    const riskTimeline = document.getElementById('risk-timeline');
    const encounterList = document.getElementById('encounter-list');
    const factorList = document.getElementById('factor-list');
    const interventionList = document.getElementById('intervention-list');
    const noteList = document.getElementById('note-list');
    const noteInput = document.getElementById('care-notes');
    const saveNote = document.getElementById('save-note');
    const timelineButtons = document.querySelectorAll('.pill-btn[data-window]');

    const apiFetch = async (path, options = {}) => {
        const res = await fetch(path, {
            ...options,
            headers: {
                'Content-Type': 'application/json',
                'Authorization': `Bearer ${token}`,
                'X-Auth-Token': token,
                ...(options.headers || {})
            }
        });
        if (!res.ok) {
            const text = await res.text();
            throw new Error(text || res.statusText);
        }
        return res.json();
    };

    const state = {
        patients: [],
        activePatient: null,
        timelineWindow: 30,
        notes: {}
    };

    const drawTimeline = (values) => {
        if (!riskTimeline) return;
        const ctx = riskTimeline.getContext('2d');
        const w = riskTimeline.width = riskTimeline.offsetWidth;
        const h = riskTimeline.height;
        ctx.clearRect(0, 0, w, h);
        if (!values.length) {
            ctx.fillStyle = '#64748b';
            ctx.fillText('No timeline data', 10, h / 2);
            return;
        }
        const maxVal = Math.max(...values, 1);
        ctx.strokeStyle = '#0f3d3e';
        ctx.lineWidth = 2;
        ctx.beginPath();
        values.forEach((val, i) => {
            const x = (i / (values.length - 1)) * (w - 20) + 10;
            const y = h - 20 - (val / maxVal) * (h - 40);
            if (i === 0) ctx.moveTo(x, y);
            else ctx.lineTo(x, y);
        });
        ctx.stroke();
        ctx.fillStyle = 'rgba(15, 61, 62, 0.08)';
        ctx.lineTo(w - 10, h - 20);
        ctx.lineTo(10, h - 20);
        ctx.closePath();
        ctx.fill();
    };

    const renderList = (listEl, items) => {
        if (!listEl) return;
        listEl.innerHTML = '';
        if (!items.length) {
            const li = document.createElement('li');
            li.textContent = 'No data available';
            listEl.appendChild(li);
            return;
        }
        items.forEach(item => {
            const li = document.createElement('li');
            li.textContent = item;
            listEl.appendChild(li);
        });
    };

    const formatDate = (iso) => {
        if (!iso) return '--';
        return iso.slice(0, 10);
    };

    const riskLabel = (prob) => {
        if (prob === null || typeof prob === 'undefined') return 'Unknown';
        if (prob >= 0.66) return 'High';
        if (prob >= 0.33) return 'Medium';
        return 'Low';
    };

    const loadPatients = async () => {
        const data = await apiFetch('/patients');
        const patients = data.patients || [];
        const enriched = await Promise.all(patients.map(async (p) => {
            let lastPred = null;
            let lastProb = null;
            let lastVisit = null;
            try {
                const preds = await apiFetch(`/patients/${p.id}/predictions`);
                if (preds.predictions && preds.predictions.length) {
                    lastPred = preds.predictions[0].createdAt;
                    lastProb = preds.predictions[0].probability;
                }
            } catch (_) {}
            try {
                const encounters = await apiFetch(`/patients/${p.id}/encounters`);
                if (encounters.encounters && encounters.encounters.length) {
                    lastVisit = encounters.encounters[0].createdAt;
                }
            } catch (_) {}
            if (!lastPred) {
                try {
                    const history = await apiFetch(`/patients/${p.id}/history`);
                    if (history.history && history.history.length) {
                        lastPred = history.history[0].createdAt;
                        lastProb = (history.history[0].predictionRisk || 0) / 100;
                        if (!lastVisit) lastVisit = history.history[0].createdAt;
                    }
                } catch (_) {}
            }
            return {
                ...p,
                lastPred,
                lastProb,
                lastVisit
            };
        }));
        state.patients = enriched;
        applyFilters();
    };

    const renderTable = (list) => {
        patientTableBody.innerHTML = '';
        list.forEach(patient => {
            const tr = document.createElement('tr');
            const prob = patient.lastProb;
            const risk = riskLabel(prob);
            const scorePct = prob ? (prob * 100).toFixed(0) : '--';
            tr.innerHTML = `
                <td>${patient.fullName || patient.email || 'Patient'}</td>
                <td><span class="risk-pill ${risk.toLowerCase()}">${risk} ${scorePct !== '--' ? `(${scorePct}%)` : ''}</span></td>
                <td>${formatDate(patient.lastVisit)}</td>
                <td>${formatDate(patient.lastPred)}</td>
            `;
            tr.addEventListener('click', () => showDetail(patient));
            patientTableBody.appendChild(tr);
        });
        const highCount = list.filter(p => riskLabel(p.lastProb) === 'High').length;
        const avgRisk = list.reduce((sum, p) => sum + (p.lastProb || 0), 0) / (list.length || 1);
        caseloadSummary.textContent = `${list.length} patients | ${highCount} high risk | Avg risk ${(avgRisk * 100).toFixed(1)}%`;
    };

    const applyFilters = () => {
        const risk = riskFilter.value;
        const query = patientSearch.value.toLowerCase();
        let filtered = state.patients.filter(p => {
            const riskVal = riskLabel(p.lastProb).toLowerCase();
            const matchRisk = risk === 'all' || riskVal === risk;
            const name = (p.fullName || p.email || '').toLowerCase();
            const matchQuery = !query || name.includes(query);
            return matchRisk && matchQuery;
        });
        const sort = sortBy.value;
        filtered.sort((a, b) => {
            if (sort === 'risk') return (b.lastProb || 0) - (a.lastProb || 0);
            if (sort === 'last_visit') return (b.lastVisit || '').localeCompare(a.lastVisit || '');
            return (a.fullName || '').localeCompare(b.fullName || '');
        });
        renderTable(filtered);
    };

    const showDetail = async (patient) => {
        state.activePatient = patient;
        patientDetail.innerHTML = `
            <h3>${patient.fullName || patient.email || 'Patient'}</h3>
            <p><strong>Age:</strong> ${patient.age ?? '--'}</p>
            <p><strong>Gender:</strong> ${patient.gender ?? '--'}</p>
            <p><strong>Race:</strong> ${patient.race ?? '--'}</p>
        `;

        let encounters = [];
        let predictions = [];
        let timeline = [];
        let alerts = [];

        try {
            const data = await apiFetch(`/patients/${patient.id}/encounters`);
            encounters = data.encounters || [];
        } catch (_) {}

        try {
            const data = await apiFetch(`/patients/${patient.id}/predictions`);
            predictions = data.predictions || [];
        } catch (_) {}

        try {
            const data = await apiFetch(`/patients/${patient.id}/risk-timeline`);
            timeline = data || [];
        } catch (_) {}

        try {
            const data = await apiFetch(`/patients/${patient.id}/alerts`);
            alerts = data.alerts || [];
        } catch (_) {}

        let encounterItems = encounters.slice(0, 5).map(e => {
            return `${formatDate(e.createdAt)} • Inpatient ${e.inpatientVisits ?? 0} • ER ${e.emergencyVisits ?? 0}`;
        });
        if (!encounterItems.length && timeline.length) {
            encounterItems = timeline.slice(0, 5).map(h => {
                return `${formatDate(h.date)} • ${h.risk ? `${h.risk}%` : 'Risk update'}`;
            });
        }
        renderList(encounterList, encounterItems);

        const latestPred = predictions[0];
        let prob = latestPred ? latestPred.probability : null;
        if (prob === null && timeline.length) {
            prob = (timeline[timeline.length - 1].risk || 0) / 100;
        }
        const risk = riskLabel(prob);
        const factors = [];
        const lastEnc = encounters[0];
        if (lastEnc) {
            if (lastEnc.timeInHospital) factors.push(`Time in hospital: ${lastEnc.timeInHospital} days`);
            if (lastEnc.numMedications) factors.push(`Medications: ${lastEnc.numMedications}`);
            if (lastEnc.inpatientVisits) factors.push(`Inpatient visits: ${lastEnc.inpatientVisits}`);
            if (lastEnc.emergencyVisits) factors.push(`Emergency visits: ${lastEnc.emergencyVisits}`);
        }
        if (!factors.length) factors.push('No recent encounter details');
        renderList(factorList, factors);

        const interventions = [];
        if (risk === 'High') {
            interventions.push('Follow-up within 7 days');
            interventions.push('Medication reconciliation');
            interventions.push('Care coordinator outreach');
        } else if (risk === 'Medium') {
            interventions.push('Schedule follow-up within 14 days');
            interventions.push('Monitor adherence');
        } else {
            interventions.push('Maintain current regimen');
        }
        renderList(interventionList, interventions);

        const notes = state.notes[patient.id] || [];
        renderList(noteList, notes);

        const values = timeline.map(t => (t.risk || 0) / 100);
        drawTimeline(values);

        if (alerts.length) {
            renderAlerts(alerts);
        }
    };

    const renderAlerts = (alerts) => {
        alertList.innerHTML = '';
        const unread = alerts.filter(a => !a.isRead).length;
        if (alertCount) alertCount.textContent = String(unread);
        alerts.forEach(alert => {
            const li = document.createElement('li');
            li.className = 'alert-item';
            li.innerHTML = `<span>${alert.message}</span><button class="pill-btn">${alert.isRead ? 'Read' : 'Mark Read'}</button>`;
            const btn = li.querySelector('button');
            if (!alert.isRead) {
                btn.addEventListener('click', async () => {
                    await apiFetch(`/alerts/${alert.id}/read`, { method: 'PATCH' });
                    loadAlerts();
                });
            }
            alertList.appendChild(li);
        });
    };

    const loadAlerts = async () => {
        try {
            const data = await apiFetch('/alerts');
            renderAlerts(data.alerts || []);
        } catch (_) {}
    };

    riskFilter.addEventListener('change', applyFilters);
    sortBy.addEventListener('change', applyFilters);
    patientSearch.addEventListener('input', applyFilters);

    if (timelineButtons.length) {
        timelineButtons.forEach(btn => {
            btn.addEventListener('click', () => {
                timelineButtons.forEach(b => b.classList.remove('active'));
                btn.classList.add('active');
                state.timelineWindow = Number(btn.dataset.window);
            });
        });
    }

    if (saveNote) {
        saveNote.addEventListener('click', () => {
            if (!state.activePatient || !noteInput) return;
            const text = noteInput.value.trim();
            if (!text) return;
            const notes = state.notes[state.activePatient.id] || [];
            notes.unshift(`${new Date().toISOString().slice(0, 10)} - ${text}`);
            state.notes[state.activePatient.id] = notes;
            noteInput.value = '';
            renderList(noteList, notes);
        });
    }

    const runPrediction = document.getElementById('run-prediction');
    if (runPrediction) {
        runPrediction.addEventListener('click', async () => {
            if (!state.activePatient) return;
            await apiFetch('/predict', {
                method: 'POST',
                body: JSON.stringify({ patientId: state.activePatient.id })
            });
            await showDetail(state.activePatient);
            await loadPatients();
        });
    }

    const createFollowup = document.getElementById('create-followup');
    if (createFollowup) {
        createFollowup.addEventListener('click', () => {
            alert('Follow-up created and added to care plan.');
        });
    }

    const flagCare = document.getElementById('flag-care');
    if (flagCare) {
        flagCare.addEventListener('click', () => {
            alert('Care coordinator flagged for this patient.');
        });
    }

    const exportCsv = document.getElementById('export-csv');
    if (exportCsv) {
        exportCsv.addEventListener('click', () => {
            const header = 'name,risk,score,last_visit,last_pred\n';
            const rows = state.patients.map(p => {
                const risk = riskLabel(p.lastProb);
                return `${p.fullName || p.email || ''},${risk},${p.lastProb || ''},${formatDate(p.lastVisit)},${formatDate(p.lastPred)}`;
            }).join('\n');
            const blob = new Blob([header + rows], { type: 'text/csv' });
            const url = URL.createObjectURL(blob);
            const link = document.createElement('a');
            link.href = url;
            link.download = 'doctor_caseload.csv';
            link.click();
            URL.revokeObjectURL(url);
        });
    }

    const downloadReport = document.getElementById('download-report');
    if (downloadReport) {
        downloadReport.addEventListener('click', () => {
            if (!state.activePatient) return;
            const p = state.activePatient;
            const header = 'field,value\n';
            const rows = [
                ['name', p.fullName || p.email || ''],
                ['age', p.age ?? ''],
                ['gender', p.gender ?? ''],
                ['race', p.race ?? '']
            ].map(r => `${r[0]},${r[1]}`).join('\n');
            const blob = new Blob([header + rows], { type: 'text/csv' });
            const url = URL.createObjectURL(blob);
            const link = document.createElement('a');
            link.href = url;
            link.download = `patient_${p.id}_report.csv`;
            link.click();
            URL.revokeObjectURL(url);
        });
    }

    loadPatients();
    loadAlerts();
});
