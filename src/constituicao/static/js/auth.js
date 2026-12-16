(() => {
  'use strict';

  const elCfg = document.getElementById('firebase-config');
  const form = document.getElementById('form-auth-conta');
  const btnGoogle = document.getElementById('btn-auth-google');
  const btnEnviar = document.getElementById('btn-auth-enviar');
  const elErro = document.getElementById('auth-erro');
  const elOk = document.getElementById('auth-ok');

  if (!elCfg || !form) return;

  const firebaseConfig = JSON.parse(elCfg.textContent || '{}');
  const modo = form.dataset.modo || 'entrar';
  const proximo = form.dataset.proximo || '/titulo/titulo-1';

  function mostrarErro(msg) {
    if (elOk) elOk.hidden = true;
    if (elErro) {
      elErro.textContent = msg;
      elErro.hidden = false;
    }
  }

  function mostrarOk(msg) {
    if (elErro) elErro.hidden = true;
    if (elOk) {
      elOk.textContent = msg;
      elOk.hidden = false;
    }
  }

  function traduzirErroFirebase(err) {
    const code = (err && err.code) || '';
    const mapa = {
      'auth/invalid-credential': 'E-mail ou senha inválidos.',
      'auth/wrong-password': 'E-mail ou senha inválidos.',
      'auth/user-not-found': 'Nenhuma conta encontrada com este e-mail.',
      'auth/email-already-in-use': 'Este e-mail já está cadastrado. Tente entrar.',
      'auth/weak-password': 'Escolha uma senha com pelo menos 6 caracteres.',
      'auth/popup-closed-by-user': 'Login com Google cancelado.',
      'auth/too-many-requests': 'Muitas tentativas seguidas. Aguarde alguns instantes.',
    };
    return mapa[code] || (err && err.message) || 'Não foi possível concluir a autenticação.';
  }

  async function carregarFirebase() {
    if (!firebaseConfig.apiKey) {
      throw new Error('Firebase Auth não configurado neste ambiente.');
    }
    const [appMod, authMod] = await Promise.all([
      import('https://www.gstatic.com/firebasejs/11.0.2/firebase-app.js'),
      import('https://www.gstatic.com/firebasejs/11.0.2/firebase-auth.js'),
    ]);
    const app = appMod.getApps().length
      ? appMod.getApps()[0]
      : appMod.initializeApp(firebaseConfig);
    return { auth: authMod.getAuth(app), authMod };
  }

  async function criarSessaoBackend(user, { aceitouTermos = false, radarOptin = null } = {}) {
    const idToken = await user.getIdToken(true);
    const body = { idToken, aceitouTermos };
    if (radarOptin !== null) body.radarOptin = radarOptin;

    const resp = await window.fetch('/api/auth/sessao', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-Requested-With': 'fetch',
      },
      body: JSON.stringify(body),
    });
    const dados = await resp.json().catch(() => ({}));
    if (!resp.ok) {
      throw new Error(dados.erro || 'Não foi possível iniciar a sessão no servidor.');
    }
    try {
      window.sessionStorage.setItem('cf_nav_conta_estado', 'autenticado');
    } catch {
      // Ignora indisponibilidade de sessionStorage
    }
    window.location.assign(proximo);
  }

  if (btnGoogle) {
    btnGoogle.addEventListener('click', async () => {
      if (modo === 'criar') {
        const chkTermos = form.querySelector('input[name="aceitou_termos"]');
        if (chkTermos && !chkTermos.checked) {
          mostrarErro('Confirme o aceite dos Termos de Uso e da Política de Privacidade.');
          return;
        }
      }
      btnGoogle.disabled = true;
      try {
        const { auth, authMod } = await carregarFirebase();
        const provider = new authMod.GoogleAuthProvider();
        const cred = await authMod.signInWithPopup(auth, provider);
        const chkRadar = form.querySelector('input[name="radar_optin"]');
        await criarSessaoBackend(cred.user, {
          aceitouTermos: modo === 'criar',
          radarOptin: chkRadar ? chkRadar.checked : null,
        });
      } catch (err) {
        mostrarErro(traduzirErroFirebase(err));
      } finally {
        btnGoogle.disabled = false;
      }
    });
  }

  form.addEventListener('submit', async (ev) => {
    ev.preventDefault();
    if (btnEnviar) btnEnviar.disabled = true;
    const fd = new FormData(form);
    const email = String(fd.get('email') || '').trim();
    const senha = String(fd.get('senha') || '');
    const nome = String(fd.get('nome') || '').trim();

    try {
      const { auth, authMod } = await carregarFirebase();
      if (modo === 'recuperar') {
        await authMod.sendPasswordResetEmail(auth, email);
        mostrarOk('Se o e-mail estiver cadastrado, enviamos um link de redefinição de senha.');
        return;
      }

      if (modo === 'criar') {
        const cred = await authMod.createUserWithEmailAndPassword(auth, email, senha);
        if (nome) {
          await authMod.updateProfile(cred.user, { displayName: nome });
        }
        const chkRadar = form.querySelector('input[name="radar_optin"]');
        await criarSessaoBackend(cred.user, {
          aceitouTermos: true,
          radarOptin: chkRadar ? chkRadar.checked : false,
        });
        return;
      }

      const cred = await authMod.signInWithEmailAndPassword(auth, email, senha);
      await criarSessaoBackend(cred.user);
    } catch (err) {
      mostrarErro(traduzirErroFirebase(err));
    } finally {
      if (btnEnviar) btnEnviar.disabled = false;
    }
  });
})();
