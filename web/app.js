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

    const logoutBtn = document.getElementById('logout-btn');
    if (logoutBtn) {
        logoutBtn.addEventListener('click', () => {
            localStorage.removeItem('token');
            window.location.href = 'login.html';
        });
    }

    const form = document.getElementById('prediction-form');
    const submitBtn = document.getElementById('predict-btn');
    const spinner = document.getElementById('loading-spinner');
    const btnText = submitBtn.querySelector('span');
    const resultsPanel = document.getElementById('results-panel');
    const riskCard = document.getElementById('risk-card');
    const riskLabel = document.getElementById('risk-label');
    const riskProbValue = document.getElementById('risk-prob-value');
    const thresholdValue = document.getElementById('threshold-value');
    const reasonsList = document.getElementById('reasons-list');
    const explainabilityBars = document.getElementById('explainability-bars');

    const apiStatus = document.getElementById('api-status');
    const modelStatus = document.getElementById('model-status');
    const sessionStatus = document.getElementById('session-status');

    if (sessionStatus) {
        sessionStatus.textContent = 'Session: Active';
        sessionStatus.classList.add('good');
    }

    const setStatus = (el, text, ok) => {
        if (!el) return;
        el.textContent = text;
        el.classList.remove('good', 'warn');
        el.classList.add(ok ? 'good' : 'warn');
    };

    form.addEventListener('submit', async (e) => {
        e.preventDefault();

        btnText.textContent = 'Analyzing...';
        spinner.classList.remove('hidden');
        submitBtn.disabled = true;

        const formData = new FormData(form);
        const data = Object.fromEntries(formData.entries());

        const numericFields = [
            'time_in_hospital',
            'num_lab_procedures',
            'num_procedures',
            'num_medications',
            'number_outpatient',
            'number_emergency',
            'number_inpatient'
        ];

        numericFields.forEach(field => {
            if (data[field]) data[field] = parseInt(data[field], 10);
        });

        try {
            const u = new URL('/predict_legacy', window.location.origin);
            u.searchParams.set('token', token);
            const response = await fetch(u.toString(), {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                    'Authorization': `Bearer ${token}`,
                    'X-Auth-Token': token
                },
                body: JSON.stringify(data)
            });

            if (response.status === 401) {
                localStorage.removeItem('token');
                setStatus(sessionStatus, 'Session: Expired', false);
                window.location.href = 'login.html';
                return;
            }

            if (!response.ok) {
                throw new Error('Network response was not ok');
            }

            const result = await response.json();
            displayResults(result);
            if (typeof window.refreshReports === 'function') {
                window.refreshReports();
            }
            setStatus(apiStatus, 'API: Connected', true);
            setStatus(modelStatus, 'Model: Loaded', true);

        } catch (error) {
            console.error('Error predicting risk:', error);
            setStatus(apiStatus, 'API: Unreachable', false);
            setStatus(modelStatus, 'Model: Unknown', false);
            alert('Failed to get prediction. Ensure the backend is running.');
        } finally {
            btnText.textContent = 'Predict Risk';
            spinner.classList.add('hidden');
            submitBtn.disabled = false;
        }
    });

    function displayResults(result) {
        riskCard.className = 'risk-card ' + (result.risk === 'High' ? 'high' : 'low');
        riskLabel.textContent = result.risk + ' Risk';

        const probPct = (result.probability * 100).toFixed(1) + '%';
        riskProbValue.textContent = probPct;
        if (thresholdValue && typeof result.threshold !== 'undefined') {
            thresholdValue.textContent = result.threshold.toFixed(2);
        }

        if (reasonsList) reasonsList.innerHTML = '';
        if (explainabilityBars) explainabilityBars.innerHTML = '';

        if (result.top_reasons && result.top_reasons.length > 0) {
            const maxImportance = Math.max(...result.top_reasons.map(r => r.importance || 0)) || 1;
            result.top_reasons.forEach((reason, index) => {
                const li = document.createElement('li');
                li.className = 'reason-item';

                const featureDiv = document.createElement('div');
                featureDiv.className = 'reason-feature';
                let cleanName = reason.feature.replace(/_/g, ' ');
                cleanName = cleanName.charAt(0).toUpperCase() + cleanName.slice(1);
                featureDiv.textContent = cleanName;

                const valDiv = document.createElement('div');
                valDiv.className = 'reason-value';
                valDiv.textContent = `Impact: ${(reason.importance * 100).toFixed(1)}%`;

                li.appendChild(featureDiv);
                li.appendChild(valDiv);
                if (reasonsList) reasonsList.appendChild(li);

                const barRow = document.createElement('div');
                barRow.className = 'bar-row';

                const barLabel = document.createElement('div');
                barLabel.className = 'bar-label';
                barLabel.textContent = cleanName;

                const barTrack = document.createElement('div');
                barTrack.className = 'bar-track';

                const barSpan = document.createElement('span');
                const width = Math.max(8, Math.round((reason.importance / maxImportance) * 100));
                barSpan.style.width = `${width}%`;
                barTrack.appendChild(barSpan);

                barRow.appendChild(barLabel);
                barRow.appendChild(barTrack);
                if (explainabilityBars) explainabilityBars.appendChild(barRow);
            });
        } else {
            if (reasonsList) {
                reasonsList.innerHTML = '<li class="reason-item">No strong specific risk factors detected.</li>';
            }
            if (explainabilityBars) {
                explainabilityBars.innerHTML = '<div class="bar-row"><div class="bar-label">No dominant drivers</div><div class="bar-track"><span style="width:30%"></span></div></div>';
            }
        }
    }
});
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
