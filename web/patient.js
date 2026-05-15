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

    const el = (id) => document.getElementById(id);

    const patientIdLabel = el('patient-id');
    const patientName = el('patient-name');
    const patientAge = el('patient-age');
    const patientGender = el('patient-gender');
    const patientRace = el('patient-race');
    const patientBloodType = el('patient-bloodType');
    const patientBmi = el('patient-bmi');
    const vitalBp = el('vital-bp');
    const vitalGlucose = el('vital-glucose');
    const latestRisk = el('latest-risk');
    const trendIndicator = el('trend-indicator');
    const riskSummary = el('risk-summary');
    const riskChart = el('risk-chart');
    const historyBox = el('patient-history');
    const logoutBtn = el('logout-btn');
    const editToggle = el('edit-toggle');
    const editSave = el('edit-save');
    const editCancel = el('edit-cancel');
    const personalEdit = el('personal-edit');
    const profileModal = el('profile-modal');
    const profileForm = el('profile-form');
    const profileAge = el('profile-age');
    const profileGender = el('profile-gender');
    const profileRace = el('profile-race');
    const profileError = el('profile-error');

    const apiFetch = (url, options = {}) => {
        const u = new URL(url, window.location.origin);
        u.searchParams.set('token', token);
        const headers = {
            'Authorization': `Bearer ${token}`,
            'X-Auth-Token': token,
            ...(options.headers || {})
        };
        if (options.body && !headers['Content-Type']) {
            headers['Content-Type'] = 'application/json';
        }
        return fetch(u.toString(), {
            ...options,
            headers: {
                ...headers
            }
        });
    };

    if (logoutBtn) {
        logoutBtn.addEventListener('click', () => {
            localStorage.removeItem('token');
            localStorage.removeItem('role');
            window.location.href = 'login.html';
        });
    }

    const updateProfile = (details, user) => {
        if (patientName) patientName.textContent = details.fullName || user.username || 'Patient';
        if (patientAge) patientAge.textContent = (details.age || details.age === 0) ? `Age: ${details.age}` : 'Age: --';
        if (patientGender) patientGender.textContent = details.gender || '--';
        if (patientRace) patientRace.textContent = details.race || '--';
        if (patientBloodType) patientBloodType.textContent = details.bloodType || '--';
        if (patientBmi) {
            if (details.bmi) {
                patientBmi.textContent = `${details.bmi}`;
            } else {
                patientBmi.textContent = '--';
            }
        }
        if (vitalBp) vitalBp.textContent = details.bloodPressure ? String(details.bloodPressure) : '--';
        if (vitalGlucose) vitalGlucose.textContent = details.glucoseLevel ? String(details.glucoseLevel) : '--';
        if (patientIdLabel) {
            const idStr = user.id ? `ID: CUST-${user.id}` : 'ID: CUST-';
            patientIdLabel.textContent = idStr;
        }
    };

    const hasRequiredProfile = (data) => (
        data &&
        data.age !== null &&
        typeof data.age !== 'undefined' &&
        String(data.gender || '').trim() !== '' &&
        String(data.race || '').trim() !== ''
    );

    const setProfileError = (message) => {
        if (!profileError) return;
        if (!message) {
            profileError.textContent = '';
            profileError.classList.add('hidden');
            return;
        }
        profileError.textContent = message;
        profileError.classList.remove('hidden');
    };

    const showProfileModal = (data = {}) => {
        if (!profileModal) return;
        if (profileAge && (data.age || data.age === 0)) profileAge.value = String(data.age);
        if (profileGender && data.gender) profileGender.value = data.gender;
        if (profileRace && data.race) profileRace.value = data.race;
        setProfileError('');
        profileModal.classList.add('show');
        document.body.style.overflow = 'hidden';
    };

    const hideProfileModal = () => {
        if (!profileModal) return;
        profileModal.classList.remove('show');
        document.body.style.overflow = '';
        setProfileError('');
    };

    let currentPatientRecordId = null;

    if (profileForm) {
        profileForm.addEventListener('submit', async (e) => {
            e.preventDefault();
            if (!currentPatientRecordId) {
                setProfileError('Patient profile not found. Please refresh and try again.');
                return;
            }

            const ageNum = parseInt(profileAge.value, 10);
            const gender = profileGender.value;
            const race = profileRace.value;

            if (!Number.isInteger(ageNum) || ageNum < 0 || ageNum > 120) {
                setProfileError('Enter a valid age between 0 and 120.');
                return;
            }
            if (!gender) {
                setProfileError('Please select gender.');
                return;
            }
            if (!race) {
                setProfileError('Please select race.');
                return;
            }

            try {
                const res = await apiFetch(`/patients/${currentPatientRecordId}`, {
                    method: 'PATCH',
                    body: JSON.stringify({
                        age: ageNum,
                        gender,
                        race
                    })
                });
                if (res.status === 401) {
                    localStorage.removeItem('token');
                    localStorage.removeItem('role');
                    window.location.href = 'login.html';
                    return;
                }
                if (!res.ok) {
                    let msg = 'Failed to save profile.';
                    try {
                        const err = await res.json();
                        if (err && err.detail) msg = err.detail;
                    } catch (_) {
                        // ignore parse errors
                    }
                    setProfileError(msg);
                    return;
                }

                const data = await res.json();
                updateProfile(
                    {
                        fullName: data.fullName,
                        age: data.age,
                        gender: data.gender,
                        race: data.race,
                        bloodType: data.bloodType
                    },
                    { id: data.id }
                );
                hideProfileModal();
            } catch (_) {
                setProfileError('Network error while saving profile.');
            }
        });
    }

    let chartInstance = null;

    const renderChart = (labels, data) => {
        if (!riskChart || !window.Chart) return;
        if (chartInstance) chartInstance.destroy();
        const safeLabels = labels && labels.length ? labels : ['No data'];
        const safeData = data && data.length ? data : [0];
        const ctx = riskChart.getContext('2d');
        const gradient = ctx.createLinearGradient(0, 0, 0, riskChart.height || 200);
        gradient.addColorStop(0, 'rgba(14, 165, 233, 0.35)');
        gradient.addColorStop(1, 'rgba(14, 165, 233, 0.02)');
        chartInstance = new Chart(riskChart, {
            type: 'line',
            data: {
                labels: safeLabels,
                datasets: [
                    {
                        label: 'Risk %',
                        data: safeData,
                        borderColor: 'rgba(14, 165, 233, 1)',
                        backgroundColor: gradient,
                        fill: true,
                        tension: 0.45,
                        borderWidth: 3,
                        pointRadius: 4,
                        pointHoverRadius: 6,
                        pointBorderWidth: 2,
                        pointBackgroundColor: '#0ea5e9',
                        pointBorderColor: '#0f172a'
                    }
                ]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                scales: {
                    x: {
                        ticks: { color: '#94a3b8', maxTicksLimit: 6 },
                        grid: { color: 'rgba(148, 163, 184, 0.08)' }
                    },
                    y: {
                        ticks: {
                            color: '#94a3b8',
                            callback: (v) => `${v}%`
                        },
                        grid: { color: 'rgba(148, 163, 184, 0.08)' },
                        min: 0,
                        max: 100
                    }
                },
                plugins: {
                    legend: { display: false },
                    tooltip: {
                        backgroundColor: 'rgba(15, 23, 42, 0.95)',
                        borderColor: 'rgba(14, 165, 233, 0.6)',
                        borderWidth: 1,
                        titleColor: '#e2e8f0',
                        bodyColor: '#e2e8f0',
                        padding: 12,
                        displayColors: false,
                        callbacks: {
                            label: (ctx) => `Risk: ${ctx.parsed.y}%`
                        }
                    }
                }
            }
        });
    };

    const load = async () => {
        let patientRecordId = null;
        try {
            const res = await apiFetch('/patients');
            if (res.status === 401) {
                localStorage.removeItem('token');
                localStorage.removeItem('role');
                window.location.href = 'login.html';
                return;
            }
            const data = await res.json();
            if (data.patients && data.patients.length > 0) {
                patientRecordId = data.patients[0].id;
            }
        } catch (err) {
            // ignore
        }

        if (!patientRecordId) return;
        currentPatientRecordId = patientRecordId;

        try {
            const res = await apiFetch(`/patients/${patientRecordId}`);
            if (res.ok) {
                const data = await res.json();
                updateProfile(
                    {
                        fullName: data.fullName,
                        age: data.age,
                        gender: data.gender,
                        race: data.race,
                        bloodType: data.bloodType
                    },
                    { id: data.id }
                );
                if (hasRequiredProfile(data)) {
                    hideProfileModal();
                } else {
                    showProfileModal(data);
                }
            }
        } catch (err) {
            // ignore
        }

        try {
            const res = await apiFetch(`/patients/${patientRecordId}/risk-summary`);
            if (res.ok) {
                const data = await res.json();
                if (latestRisk) latestRisk.textContent = `Latest: ${data.latestRisk ?? '--'}%`;
                if (riskSummary) {
                    const avg = data.averageRisk ? data.averageRisk.toFixed(1) : '--';
                    const high = data.highestRisk ?? '--';
                    riskSummary.textContent = `Avg/High: ${avg}% / ${high}%`;
                }
            }
        } catch (err) {
            // ignore
        }

        try {
            const res = await apiFetch(`/patients/${patientRecordId}/risk-timeline`);
            if (res.ok) {
                const data = await res.json();
                const labels = data.slice(-6).map((d) => d.date);
                const values = data.slice(-6).map((d) => d.risk);
                renderChart(labels, values);
                if (trendIndicator && values.length >= 2) {
                    const delta = values[values.length - 1] - values[values.length - 2];
                    const up = delta > 0;
                    trendIndicator.textContent = `${up ? '↑' : '↓'} ${Math.abs(delta).toFixed(1)}%`;
                    trendIndicator.style.background = up ? 'rgba(239, 68, 68, 0.2)' : 'rgba(16, 185, 129, 0.2)';
                    trendIndicator.style.color = up ? '#fca5a5' : '#a7f3d0';
                }
            }
        } catch (err) {
            // ignore
        }

        try {
            const res = await apiFetch(`/patients/${patientRecordId}/history`);
            if (res.ok) {
                const data = await res.json();
                if (historyBox) {
                    if (!data.history || data.history.length === 0) {
                        historyBox.textContent = 'No history yet.';
                    } else {
                        historyBox.innerHTML = data.history
                            .map(
                                (h) => `
                                <div class="stat-row">
                                    <span class="stat-label">${h.admissionDate || h.createdAt}</span>
                                    <span class="stat-val">${h.diagnosis || 'Admission'} • ${h.predictionRisk}%</span>
                                </div>
                            `
                            )
                            .join('');
                    }
                }
            }
        } catch (err) {
            // ignore
        }
    };

    load();

    if (personalEdit) personalEdit.classList.add('hidden');
    if (editSave) editSave.classList.add('hidden');
    if (editCancel) editCancel.classList.add('hidden');
    if (editToggle) editToggle.classList.add('hidden');
});
