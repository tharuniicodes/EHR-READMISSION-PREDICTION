document.addEventListener('DOMContentLoaded', () => {
    const token = localStorage.getItem('token');
    if (!token) {
        window.location.href = 'login.html';
        return;
    }

    const profileFields = {
        fullName: document.getElementById('profile-fullName'),
        email: document.getElementById('profile-email'),
        age: document.getElementById('profile-age'),
        gender: document.getElementById('profile-gender'),
        phone: document.getElementById('profile-phone'),
        bloodPressure: document.getElementById('profile-bloodPressure'),
        glucoseLevel: document.getElementById('profile-glucoseLevel'),
        bmi: document.getElementById('profile-bmi'),
        insulin: document.getElementById('profile-insulin'),
        cholesterol: document.getElementById('profile-cholesterol'),
        smokingStatus: document.getElementById('profile-smokingStatus'),
        physicalActivity: document.getElementById('profile-physicalActivity')
    };

    const profileStatus = document.getElementById('profile-status');
    const accountMeta = document.getElementById('account-meta');
    const saveBtn = document.getElementById('save-profile-btn');
    const reportsList = document.getElementById('reports-list');

    const setStatus = (text, ok = true) => {
        if (!profileStatus) return;
        profileStatus.textContent = text;
        profileStatus.classList.remove('good', 'warn');
        profileStatus.classList.add(ok ? 'good' : 'warn');
    };

    const fillProfile = (details) => {
        if (!details) return;
        Object.keys(profileFields).forEach((key) => {
            if (profileFields[key]) {
                profileFields[key].value = details[key] ?? '';
            }
        });
    };

    const loadProfile = async () => {
        try {
            const res = await fetch('/me', {
                headers: { 'Authorization': `Bearer ${token}` }
            });
            if (!res.ok) throw new Error('Failed to load profile');
            const data = await res.json();
            fillProfile(data.details);
            if (accountMeta && data.user) {
                const created = data.user.created_at ? `Created ${data.user.created_at}` : 'Created --';
                const lastLogin = data.user.last_login ? `Last login ${data.user.last_login}` : 'Last login --';
                accountMeta.textContent = `${data.user.role || 'customer'} | ${created} | ${lastLogin}`;
            }
        } catch (err) {
            setStatus('Profile: Failed to load', false);
        }
    };

    const loadReports = async () => {
        if (!reportsList) return;
        try {
            const res = await fetch('/customer/reports', {
                headers: { 'Authorization': `Bearer ${token}` }
            });
            if (!res.ok) throw new Error('Failed to load reports');
            const data = await res.json();
            reportsList.innerHTML = '';
            if (!data.reports || data.reports.length === 0) {
                reportsList.innerHTML = '<div style="opacity:0.7;">No reports yet.</div>';
                return;
            }
            data.reports.forEach((r) => {
                const card = document.createElement('div');
                card.className = 'panel';
                card.style.marginBottom = '0.75rem';
                card.style.padding = '0.75rem';
                card.style.background = 'rgba(255,255,255,0.02)';
                card.style.border = '1px solid var(--border)';
                card.style.borderRadius = '10px';

                const factors = r.details && r.details.riskFactors ? r.details.riskFactors.join(', ') : 'N/A';
                const recs = r.details && r.details.recommendations ? r.details.recommendations.join(' ') : 'N/A';

                card.innerHTML = `
                    <div style="display:flex; justify-content:space-between; gap:1rem; flex-wrap:wrap;">
                        <div><strong>${r.prediction}</strong></div>
                        <div>${r.createdAt}</div>
                    </div>
                    <div style="margin-top:0.5rem;">Risk Score: ${r.riskScore}% | Confidence: ${r.modelConfidence}</div>
                    <div style="margin-top:0.5rem;">Risk Factors: ${factors}</div>
                    <div style="margin-top:0.5rem;">Recommendations: ${recs}</div>
                `;
                reportsList.appendChild(card);
            });
        } catch (err) {
            reportsList.innerHTML = '<div style="opacity:0.7;">Failed to load reports.</div>';
        }
    };

    window.refreshReports = loadReports;

    if (saveBtn) {
        saveBtn.addEventListener('click', async () => {
            const payload = {};
            Object.keys(profileFields).forEach((key) => {
                const el = profileFields[key];
                if (!el) return;
                const val = el.value;
                payload[key] = val === '' ? null : (el.type === 'number' ? Number(val) : val);
            });
            setStatus('Profile: Saving...', true);
            try {
                const res = await fetch('/customer/details', {
                    method: 'PUT',
                    headers: {
                        'Content-Type': 'application/json',
                        'Authorization': `Bearer ${token}`
                    },
                    body: JSON.stringify(payload)
                });
                if (!res.ok) throw new Error('Save failed');
                setStatus('Profile: Updated', true);
                await loadProfile();
            } catch (err) {
                setStatus('Profile: Save failed', false);
            }
        });
    }

    loadProfile();
    loadReports();
});
