document.addEventListener('DOMContentLoaded', () => {
    const loginForm = document.getElementById('login-form');
    const signupForm = document.getElementById('signup-form');
    const authError = document.getElementById('auth-error');
    const roleSelector = document.getElementById('role-selector');
    const loginRoleSelector = document.getElementById('login-role-selector');
    if (loginForm) {
        loginForm.addEventListener('submit', async (e) => {
            e.preventDefault();
            const emailEl = document.getElementById('email');
            const email = emailEl ? emailEl.value : '';
            const password = document.getElementById('password').value;
            const loginRoleEl = document.querySelector('input[name="loginRole"]:checked');
            const expectedRole = loginRoleEl ? loginRoleEl.value : 'patient';
            const btn = loginForm.querySelector('button');
            btn.textContent = 'Logging in...';
            btn.disabled = true;
            try {
                const res = await fetch('/auth/login', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ email, password })
                });
                const data = await res.json();
                if (res.ok) {
                    localStorage.setItem('token', data.token);
                    const role = data.role || localStorage.getItem('role') || 'patient';
                    if (role !== expectedRole) {
                        showError(`This account is registered as ${role}. Please choose the correct login type.`);
                        btn.textContent = 'Login';
                        btn.disabled = false;
                        return;
                    }
                    localStorage.setItem('role', role);
                    const target = role === 'doctor' ? 'doctor.html' : (role === 'admin' ? 'admin.html' : 'patient.html');
                    window.location.href = `${target}?token=${encodeURIComponent(data.token)}`;
                } else {
                    showError(data.detail || 'Login failed');
                    btn.textContent = 'Login';
                    btn.disabled = false;
                }
            } catch (err) {
                showError('Network error connecting to server');
                btn.textContent = 'Login';
                btn.disabled = false;
            }
        });
    }

    if (signupForm) {
        signupForm.addEventListener('submit', async (e) => {
            e.preventDefault();
            const fullNameEl = document.getElementById('fullName');
            const emailEl = document.getElementById('email');
            const password = document.getElementById('password').value;
            const roleEl = document.querySelector('input[name="role"]:checked');
            const role = roleEl ? roleEl.value : 'patient';
            const btn = signupForm.querySelector('button');
            btn.textContent = 'Creating account...';
            btn.disabled = true;
            try {
                const res = await fetch('/auth/signup', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({
                        password,
                        fullName: fullNameEl ? fullNameEl.value : '',
                        email: emailEl ? emailEl.value : '',
                        role
                    })
                });
                const data = await res.json();
                if (res.ok) {
                    localStorage.setItem('role', role);
                    window.location.href = 'login.html';
                } else {
                    showError(data.detail || 'Signup failed');
                    btn.textContent = 'Sign Up';
                    btn.disabled = false;
                }
            } catch (err) {
                showError('Network error connecting to server');
                btn.textContent = 'Sign Up';
                btn.disabled = false;
            }
        });
    }

    function showError(msg) {
        if (authError) {
            authError.textContent = msg;
            authError.classList.remove('hidden');
        }
    }

    if (roleSelector) {
        roleSelector.addEventListener('click', (e) => {
            const pill = e.target.closest('.role-pill');
            if (!pill) return;
            roleSelector.querySelectorAll('.role-pill').forEach((el) => el.classList.remove('active'));
            pill.classList.add('active');
            const input = pill.querySelector('input');
            if (input) input.checked = true;
        });
    }

    if (loginRoleSelector) {
        loginRoleSelector.addEventListener('click', (e) => {
            const pill = e.target.closest('.role-pill');
            if (!pill) return;
            loginRoleSelector.querySelectorAll('.role-pill').forEach((el) => el.classList.remove('active'));
            pill.classList.add('active');
            const input = pill.querySelector('input');
            if (input) input.checked = true;
        });
    }
});
