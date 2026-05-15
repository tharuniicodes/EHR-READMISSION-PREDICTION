(async () => {
    const fmt = (value, digits = 3) => {
        if (value === null || typeof value === 'undefined' || Number.isNaN(value)) return '—';
        return Number(value).toFixed(digits);
    };

    try {
        const res = await fetch('metrics.json', { cache: 'no-store' });
        if (!res.ok) return;
        const data = await res.json();

        const setText = (id, value) => {
            const el = document.getElementById(id);
            if (!el) return;
            el.textContent = value;
        };

        if (data.dataset_size) {
            setText('dataset-size', data.dataset_size.toLocaleString());
        }

        setText('metric-auc', fmt(data.auc));
        setText('metric-precision', fmt(data.precision));
        setText('metric-recall', fmt(data.recall));
        setText('metric-f1', fmt(data.f1));

        if (Array.isArray(data.confusion_matrix)) {
            const [[tn, fp], [fn, tp]] = data.confusion_matrix;
            setText('cm-tn', tn);
            setText('cm-fp', fp);
            setText('cm-fn', fn);
            setText('cm-tp', tp);
        }

        if (data.fairness) {
            setText('fair-female-precision', fmt(data.fairness.female?.precision));
            setText('fair-female-recall', fmt(data.fairness.female?.recall));
            setText('fair-male-precision', fmt(data.fairness.male?.precision));
            setText('fair-male-recall', fmt(data.fairness.male?.recall));
            setText('fair-age-precision', fmt(data.fairness.age_65_plus?.precision));
            setText('fair-age-recall', fmt(data.fairness.age_65_plus?.recall));
        }
    } catch (err) {
        // keep default values
    }
})();
