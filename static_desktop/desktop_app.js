/* desktop_app.js — EIR DR. Desktop (tema Organic Professional)
 * Autocontenido: cero dependencia de /static/ del proyecto principal,
 * cero CDN en runtime. Habla con el backend real vía
 * POST /api/shell/conversar (rol, mensaje, historial) y GET /health.
 *
 * Honestidad (L4/L7 AGENTS.md): nunca se inventan pasos, cifras de
 * hardware ni resultados. Todo lo que se pinta viene de la respuesta
 * real del backend o se declara explícitamente como "no implementado".
 */
(() => {
  'use strict';

  const ROLES = {
    odontologo:  { label: 'Odontólogo' },
    recepcion:   { label: 'Recepción' },
    laboratorio: { label: 'Laboratorio' },
    marketing:   { label: 'Marketing' },
  };

  const state = {
    mode: 'chat',
    role: 'odontologo',
    historyByRole: { odontologo: [], recepcion: [], laboratorio: [], marketing: [] },
    conversations: [], // {id, role, title, timestamp}
    connection: 'checking',
    sesion: { autenticado: false }, // reflejo de /api/sesion (el token vive en el proceso Python)
    update: { fase: 'inactivo', version: '', pollTimer: null },
    inferenceMode: 'cloud', // 'cloud' | 'byok' (F2 selector)
    paradigmaPlan: false, // M-057/M-061 · false=build (default histórico), true=plan
    preguntasPlan: {}, // M-063 · wizard de preguntas: cuántas ya se hicieron, por rol
  };

  // ─── Markdown seguro (reutilizado de atelier_shell.js web) ───
  // Escapa TODO primero, luego aplica markdown inline encima.
  // Nunca se renderiza HTML crudo del LLM (regla L4).
  function escapeHtml(s) {
    // D097 · bug de larga data (desde 32383c8): estos reemplazos usaban los
    // caracteres literales &/</>/" en vez de las entidades HTML — la
    // comilla suelta rompía el parseo de TODO el archivo (SyntaxError),
    // y aunque no lo hiciera, la función no escapaba nada (reemplazaba
    // cada carácter por sí mismo). Nunca se detectó porque nadie miraba
    // la consola del navegador — el .exe simplemente nunca cargaba JS.
    return String(s == null ? "" : s)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }
  function mdInline(s) {
    return s
      .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
      .replace(/\*([^*]+)\*/g, "<em>$1</em>")
      .replace(/`([^`]+)`/g, "<code>$1</code>");
  }
  function mdToHtml(text) {
    const lineas = escapeHtml(text).split("\n");
    let html = "", enLista = null;
    const cerrarLista = () => { if (enLista) { html += `</${enLista}>`; enLista = null; } };
    for (let raw of lineas) {
      const l = raw.trim();
      if (!l) { cerrarLista(); continue; }
      let m;
      if ((m = l.match(/^#{2,4}\s+(.*)/))) { cerrarLista(); html += `<h4>${mdInline(m[1])}</h4>`; continue; }
      if ((m = l.match(/^\*\*(.+?):\*\*$/))) { cerrarLista(); html += `<p class="md-sub">${mdInline(m[1])}</p>`; continue; }
      if ((m = l.match(/^\d+\.\s+(.*)/))) { if (enLista !== "ol") { cerrarLista(); html += "<ol>"; enLista = "ol"; } html += `<li>${mdInline(m[1])}</li>`; continue; }
      if ((m = l.match(/^[*-]\s+(.*)/))) { if (enLista !== "ul") { cerrarLista(); html += "<ul>"; enLista = "ul"; } html += `<li>${mdInline(m[1])}</li>`; continue; }
      cerrarLista();
      html += `<p>${mdInline(l)}</p>`;
    }
    cerrarLista();
    return html || "<p></p>";
  }

  // ─── M-058/M-061 · nombres de tool locales ─── que el servidor cloud puede pedir
  // en delegación (D085, solo lectura). Etiqueta legible en la traza cuando
  // aparecen — NO es un indicador en vivo (la respuesta llega ya completa,
  // sin streaming), es honesto sobre lo que EIR hizo, no sobre cuándo.
  const ETIQUETAS_TOOL = {
    leer_archivo: 'Leyó un archivo local',
    listar_archivos: 'Listó archivos locales',
    buscar_texto: 'Buscó texto en archivos locales',
    lsp_definicion: 'Buscó una definición de código',
    lsp_referencias: 'Buscó referencias de código',
    lsp_diagnosticos: 'Revisó diagnósticos de código',
  };

  const el = (id) => document.getElementById(id);

  /**
   * Mapa de elementos del DOM, tipado una sola vez aquí (en vez de castear
   * cada acceso disperso en el archivo). Los tipos concretos vienen del tag
   * real en desktop_chat.html — `el()` solo sabe HTMLElement|null, por eso
   * cada propiedad que necesita .value/.disabled/.href/.requestSubmit() se
   * anota con su subtipo real.
   * @type {{
   *   modeBtns: () => HTMLElement[], roleBtns: () => HTMLElement[],
   *   panelChat: HTMLElement, panelCowork: HTMLElement, panelAuto: HTMLElement,
   *   coworkGeneric: HTMLElement, coworkLab: HTMLElement,
   *   messages: HTMLElement, welcome: HTMLElement,
   *   chatForm: HTMLFormElement, chatInput: HTMLTextAreaElement, sendBtn: HTMLButtonElement,
   *   tracePanel: HTMLElement, traceContent: HTMLElement,
   *   labForm: HTMLFormElement, labInput: HTMLInputElement, labStream: HTMLElement,
   *   statusDot: HTMLElement, statusText: HTMLElement,
   *   historyList: HTMLElement, historyEmpty: HTMLElement, clearHistoryBtn: HTMLButtonElement,
   *   footerRoleLabel: HTMLElement, settingsBtn: HTMLButtonElement,
   *   sessionLoggedOut: HTMLElement, sessionLoggedIn: HTMLElement,
   *   sessionUser: HTMLElement, sessionCredito: HTMLElement,
   *   sessionLoginBtn: HTMLButtonElement, sessionLogoutBtn: HTMLButtonElement,
   *   loginModal: HTMLElement, loginForm: HTMLFormElement,
   *   loginEmail: HTMLInputElement, loginPassword: HTMLInputElement,
   *   loginError: HTMLElement, loginSubmitBtn: HTMLButtonElement, loginCancelBtn: HTMLButtonElement,
   *   updateBanner: HTMLElement, updateText: HTMLElement, updateLink: HTMLAnchorElement,
   *   paradigmaPlanBtn: HTMLButtonElement,
   * }}
   */
  const els = {
    modeBtns: () => /** @type {HTMLElement[]} */ (Array.from(document.querySelectorAll('.mode-btn'))),
    roleBtns: () => /** @type {HTMLElement[]} */ (Array.from(document.querySelectorAll('.role-btn'))),
    panelChat: el('panel-chat'),
    panelCowork: el('panel-cowork'),
    panelAuto: el('panel-auto'),
    coworkGeneric: el('cowork-generic'),
    coworkLab: el('cowork-lab'),
    messages: el('messages'),
    welcome: el('welcome-message'),
    chatForm: /** @type {HTMLFormElement} */ (el('chat-form')),
    chatInput: /** @type {HTMLTextAreaElement} */ (el('chat-input')),
    sendBtn: /** @type {HTMLButtonElement} */ (el('send-btn')),
    micBtn: /** @type {HTMLButtonElement} */ (el('mic-btn')),
    tracePanel: el('trace-panel'),
    traceContent: el('trace-content'),
    labForm: /** @type {HTMLFormElement} */ (el('lab-chat-form')),
    labInput: /** @type {HTMLInputElement} */ (el('lab-chat-input')),
    labStream: el('lab-thought-stream'),
    statusDot: el('status-dot'),
    statusText: el('status-text'),
    historyList: el('history-list'),
    historyEmpty: el('history-empty'),
    clearHistoryBtn: /** @type {HTMLButtonElement} */ (el('clear-history-btn')),
    footerRoleLabel: el('footer-role-label'),
    settingsBtn: /** @type {HTMLButtonElement} */ (el('settings-btn')),
    sessionLoggedOut: el('session-logged-out'),
    sessionLoggedIn: el('session-logged-in'),
    sessionUser: el('session-user'),
    sessionCredito: el('session-credito'),
    sessionLoginBtn: /** @type {HTMLButtonElement} */ (el('session-login-btn')),
    sessionLogoutBtn: /** @type {HTMLButtonElement} */ (el('session-logout-btn')),
    loginModal: el('login-modal'),
    loginForm: /** @type {HTMLFormElement} */ (el('login-form')),
    loginEmail: /** @type {HTMLInputElement} */ (el('login-email')),
    loginPassword: /** @type {HTMLInputElement} */ (el('login-password')),
    loginError: el('login-error'),
    loginSubmitBtn: /** @type {HTMLButtonElement} */ (el('login-submit-btn')),
    loginCancelBtn: /** @type {HTMLButtonElement} */ (el('login-cancel-btn')),
    updateBanner: el('update-banner'),
    updateText: el('update-text'),
    updateLink: /** @type {HTMLAnchorElement} */ (el('update-link')),
    updateNowBtn: el('update-now-btn'),
    updateProgressWrap: el('update-progress-wrap'),
    updateProgressBar: el('update-progress-bar'),
    updateProgressText: el('update-progress-text'),
    updateModal: el('update-modal'),
    updateModalVersion: el('update-modal-version'),
    updateConfirmBtn: el('update-confirm-btn'),
    updateCancelBtn: el('update-cancel-btn'),
    sidebarVersion: el('sidebar-version'),
    inferenceModeSelector: el('inference-mode-selector'),
    inferenceModeCloud: () => document.querySelector('input[name="inference-mode"][value="cloud"]'),
    inferenceModeByok: () => document.querySelector('input[name="inference-mode"][value="byok"]'),
    inferenceModeStatus: el('inference-mode-status'),
    paradigmaPlanBtn: /** @type {HTMLButtonElement} */ (el('paradigma-plan-btn')),
    modelSelect: /** @type {HTMLSelectElement} */ (el('model-select')),
    // A-06 · panel de configuración real
    settingsModal: el('settings-modal'),
    settingsCloseBtn: /** @type {HTMLButtonElement} */ (el('settings-close-btn')),
    settingsListoBtn: /** @type {HTMLButtonElement} */ (el('settings-listo-btn')),
    settingsVersion: el('settings-version'),
    settingsBackend: el('settings-backend'),
    settingsOpencode: el('settings-opencode'),
    configResumen: /** @type {HTMLButtonElement} */ (el('config-resumen')),
    configResumenTexto: el('config-resumen-texto'),
    // A-08 · agenda real en Cowork (rol recepción)
    coworkRecepcion: el('cowork-recepcion'),
    agendaFecha: /** @type {HTMLInputElement} */ (el('agenda-fecha')),
    agendaRecargarBtn: /** @type {HTMLButtonElement} */ (el('agenda-recargar-btn')),
    agendaCargando: el('agenda-cargando'),
    agendaError: el('agenda-error'),
    agendaErrorMotivo: el('agenda-error-motivo'),
    agendaVacia: el('agenda-vacia'),
    agendaLista: el('agenda-lista'),
    // A-11 · guía de uso
    guiaBtn: /** @type {HTMLButtonElement} */ (el('guia-btn')),
    guiaModal: el('guia-modal'),
    guiaContenido: el('guia-contenido'),
    guiaCloseBtn: /** @type {HTMLButtonElement} */ (el('guia-close-btn')),
    guiaListoBtn: /** @type {HTMLButtonElement} */ (el('guia-listo-btn')),
  };

  // ─── Arranque ───
  function init() {
    loadFromStorage();
    bindEvents();
    renderHistory();
    updateRoleUI();
    renderMessagesForRole();
    checkConnection();
    setInterval(checkConnection, 20000);
    cargarSesion();
    cargarVersion();
    cargarModelos();
    cargarGuia();
    actualizarResumenConfig();                       // A-06
  }

  function bindEvents() {
    els.modeBtns().forEach((btn) => btn.addEventListener('click', () => switchMode(btn.dataset.mode)));
    els.roleBtns().forEach((btn) => btn.addEventListener('click', () => switchRole(btn.dataset.role)));

    els.chatForm.addEventListener('submit', (e) => {
      e.preventDefault();
      const texto = els.chatInput.value.trim();
      if (!texto) return;
      els.chatInput.value = '';
      autoGrow(els.chatInput);
      enviarMensaje(state.role, texto, { destino: 'chat' });
    });

    els.chatInput.addEventListener('input', () => autoGrow(els.chatInput));
    els.chatInput.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' && !e.shiftKey) {
        e.preventDefault();
        els.chatForm.requestSubmit();
      }
    });

    els.labForm.addEventListener('submit', (e) => {
      e.preventDefault();
      const texto = els.labInput.value.trim();
      if (!texto) return;
      els.labInput.value = '';
      enviarMensaje('laboratorio', texto, { destino: 'lab' });
    });

    els.clearHistoryBtn.addEventListener('click', () => {
      state.conversations = [];
      state.historyByRole = { odontologo: [], recepcion: [], laboratorio: [], marketing: [] };
      saveToStorage();
      renderHistory();
      resetChatView();
      // A-04 · borrar es irreversible y sin confirmación: al menos que quede
      // claro que pasó de verdad.
      eirNotifyDesktop('Historial local borrado.', { severity: 'info' });
    });

    // A-06 · el botón abre el panel real. Antes imprimía "disponible
    // próximamente", frase que ya era falsa: estos ajustes existen.
    els.settingsBtn.addEventListener('click', abrirConfiguracion);
    els.configResumen.addEventListener('click', abrirConfiguracion);
    els.settingsCloseBtn.addEventListener('click', cerrarConfiguracion);
    els.settingsListoBtn.addEventListener('click', cerrarConfiguracion);

    // A-11 · la ayuda se abre desde el botón permanente y se cierra por
    // cualquiera de las dos salidas (la X y el botón «Entendido»).
    // A-08 · la agenda se recarga a mano o al cambiar de día
    els.agendaRecargarBtn.addEventListener('click', cargarAgenda);
    els.agendaFecha.addEventListener('change', cargarAgenda);

    els.guiaBtn.addEventListener('click', () => abrirGuia());
    els.guiaCloseBtn.addEventListener('click', cerrarGuia);
    els.guiaListoBtn.addEventListener('click', cerrarGuia);

    bindMicDictation();

    els.sessionLoginBtn.addEventListener('click', abrirLogin);
    els.loginCancelBtn.addEventListener('click', cerrarLogin);
    els.loginForm.addEventListener('submit', enviarLogin);
    els.sessionLogoutBtn.addEventListener('click', logout);

    els.updateNowBtn.addEventListener('click', abrirConfirmacionActualizar);
    els.updateCancelBtn.addEventListener('click', cerrarConfirmacionActualizar);
    els.updateConfirmBtn.addEventListener('click', iniciarActualizacion);

    // F2/D097 · selector de modo de inferencia: envía la elección real al
    // backend (antes solo cambiaba una variable local que nunca se enviaba).
    async function actualizarModoInferencia() {
      const modo = els.inferenceModeCloud().checked ? 'cloud' : 'byok';
      state.inferenceMode = modo;
      els.inferenceModeStatus.hidden = true;
      actualizarResumenConfig();                     // A-06
      try {
        const resp = await fetch('/api/shell/modo-inferencia', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ modo }),
        });
        const data = await resp.json().catch(() => ({}));
        if (modo === 'byok') {
          const oc = data.opencode || {};
          els.inferenceModeStatus.hidden = false;
          els.inferenceModeStatus.textContent = oc.disponible
            ? 'OpenCode conectado'
            : 'OpenCode no disponible: ' + (oc.motivo || 'desconocido');
          // A-04 · esto vivía solo en la letra chica del sidebar: el doctor
          // cambiaba a BYOK, no veía nada y creía que el chat estaba roto.
          if (oc.disponible) {
            eirNotifyDesktop('OpenCode conectado: ahora usas tus propios modelos.',
                             { severity: 'success' });
          } else {
            eirNotifyDesktop('OpenCode no está disponible (' + (oc.motivo || 'motivo desconocido')
                             + '). El chat en modo BYOK no va a responder hasta que arranque.',
                             { severity: 'warning' });
          }
        }
      } catch (e) {
        if (modo === 'byok') {
          els.inferenceModeStatus.hidden = false;
          els.inferenceModeStatus.textContent = 'No se pudo consultar el backend local';
        }
      }
    }
    els.inferenceModeCloud().addEventListener('change', actualizarModoInferencia);
    els.inferenceModeByok().addEventListener('change', actualizarModoInferencia);

    // M-057/M-061 · alterna build/plan. Solo cambia CÓMO se envía el próximo
    // mensaje (paradigma) — cero efecto sobre lo ya conversado.
    els.paradigmaPlanBtn.addEventListener('click', () => {
      state.paradigmaPlan = !state.paradigmaPlan;
      els.paradigmaPlanBtn.setAttribute('aria-pressed', String(state.paradigmaPlan));
      els.paradigmaPlanBtn.classList.toggle('active', state.paradigmaPlan);
      state.preguntasPlan[state.role] = 0; // M-063 · nuevo ciclo de plan, cuenta limpia
      cargarModelos(); // el catálogo se filtra por paradigma (Modo PLAN/BUILD)
    });

    els.modelSelect.addEventListener('change', async () => {
      try {
        await fetch('/api/shell/modelo', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ modelo: els.modelSelect.value }),
        });
      } catch (e) { /* el select ya refleja la elección local; falla silenciosa de red */ }
      actualizarResumenConfig();                     // A-06
    });
  }

  // 2026-08-03 · selector de modelo del sidebar: pinta el catálogo real del
  // tier de la sesión (filtrado por el paradigma activo, plan o build), y
  // preserva la selección actual si sigue existiendo en el catálogo nuevo.
  async function cargarModelos() {
    if (!els.modelSelect) return;
    const paradigma = state.paradigmaPlan ? 'plan' : 'build';
    const previaSeleccion = els.modelSelect.value;
    try {
      const resp = await fetch(`/api/shell/modelos?paradigma=${paradigma}`);
      const data = await resp.json();
      const modelos = data.modelos || [];
      els.modelSelect.innerHTML = '<option value="">Auto · EIR decide</option>' +
        modelos.map((m) => {
          const etiqueta = m.gratis ? `${m.modelo} (gratis)` : m.modelo;
          return `<option value="${escapeHtml(m.modelo)}">${escapeHtml(etiqueta)}</option>`;
        }).join('');
      if (modelos.some((m) => m.modelo === previaSeleccion)) {
        els.modelSelect.value = previaSeleccion;
      }
    } catch (e) {
      // Sin red o backend caído: el select se queda en "Auto" — nunca finge un catálogo.
    }
  }

  // ─── §UI-2026-08-02 · Dictado por voz (Web Speech API) ───
  // Mismo patrón que btn-mic-chat de la web (atelier_shell.js). No gasta la
  // cuota/API de EIR (no es una llamada a Groq/NVIDIA/Google) — el motor de
  // reconocimiento lo resuelve el navegador/ventana nativa, no nuestro backend.
  //
  // HONESTIDAD (L4): si el motor de la ventana (pywebview/WebView2) no expone
  // SpeechRecognition, el botón se OCULTA. No se finge un dictado que no va a
  // funcionar — se declara la ausencia, como manda el protocolo.
  let _reconocedorVoz = null;
  let _dictando = false;

  function bindMicDictation() {
    if (!els.micBtn) return;
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SR) {
      els.micBtn.hidden = true;
      return;
    }
    _reconocedorVoz = new SR();
    _reconocedorVoz.lang = 'es-CO';
    _reconocedorVoz.continuous = true;
    _reconocedorVoz.interimResults = false;

    _reconocedorVoz.onstart = () => {
      _dictando = true;
      els.micBtn.classList.add('on');
      els.micBtn.title = 'Detener dictado';
    };
    _reconocedorVoz.onend = () => {
      _dictando = false;
      els.micBtn.classList.remove('on');
      els.micBtn.title = 'Dictar por voz (sin gastar la cuota de EIR)';
    };
    _reconocedorVoz.onerror = () => {
      _dictando = false;
      els.micBtn.classList.remove('on');
    };
    _reconocedorVoz.onresult = (ev) => {
      let texto = '';
      for (let i = ev.resultIndex; i < ev.results.length; i++) {
        if (ev.results[i].isFinal) texto += ev.results[i][0].transcript;
      }
      if (!texto) return;
      const previo = els.chatInput.value;
      els.chatInput.value = (previo ? previo.trim() + ' ' : '') + texto.trim();
      autoGrow(els.chatInput);
    };

    els.micBtn.addEventListener('click', () => {
      if (_dictando) { _reconocedorVoz.stop(); return; }
      try { _reconocedorVoz.start(); } catch (_e) { /* ya estaba iniciado */ }
    });
  }

  function autoGrow(textarea) {
    textarea.style.height = '';
    textarea.style.height = Math.min(textarea.scrollHeight, 160) + 'px';
  }

  // ─── Mode / role switching ───
  function switchMode(mode) {
    state.mode = mode;
    els.modeBtns().forEach((btn) => {
      // A-03 · clase + ARIA juntos: la pestaña activa se ve Y se anuncia.
      const activo = btn.dataset.mode === mode;
      btn.classList.toggle('active', activo);
      btn.setAttribute('aria-selected', activo ? 'true' : 'false');
    });

    els.panelChat.hidden = mode !== 'chat';
    els.panelChat.classList.toggle('flex', mode === 'chat');
    els.panelCowork.hidden = mode !== 'cowork';
    els.panelCowork.classList.toggle('flex', mode === 'cowork');
    els.panelAuto.hidden = mode !== 'auto';
    els.panelAuto.classList.toggle('flex', mode === 'auto');

    els.tracePanel.hidden = mode !== 'chat' || !els.traceContent.childElementCount;

    if (mode === 'cowork') updateCoworkVariant();
  }

  function switchRole(role) {
    if (!ROLES[role]) return;
    state.role = role;
    els.roleBtns().forEach((btn) => btn.classList.toggle('active', btn.dataset.role === role));
    updateRoleUI();
    if (state.mode === 'cowork') updateCoworkVariant();
    renderMessagesForRole();
  }

  function updateRoleUI() {
    els.footerRoleLabel.textContent = ROLES[state.role].label.toUpperCase();
  }

  function updateCoworkVariant() {
    const isLab = state.role === 'laboratorio';
    const isRecepcion = state.role === 'recepcion';   // A-08
    els.coworkGeneric.hidden = isLab || isRecepcion;
    els.coworkLab.hidden = !isLab;
    els.coworkLab.classList.toggle('flex', isLab);
    els.coworkRecepcion.hidden = !isRecepcion;
    els.coworkRecepcion.classList.toggle('flex', isRecepcion);
    if (isLab && window.EIR_STL_VIEWER) {
      // retardo para que el layout asiente y el canvas tenga tamaño real
      requestAnimationFrame(() => requestAnimationFrame(() => window.EIR_STL_VIEWER.init()));
    }
    if (isRecepcion) cargarAgenda();
  }

  // ─── A-08 · La agenda real en Cowork ───
  // Tres estados que NO se mezclan: cargando · no se pudo consultar · no hay
  // citas. Confundir los dos últimos le diría al doctor que tiene el día libre
  // cuando en realidad se cayó la sesión.

  function _agendaEstado({ cargando = false, error = '', vacia = false, lista = false }) {
    els.agendaCargando.hidden = !cargando;
    els.agendaError.hidden = !error;
    els.agendaVacia.hidden = !vacia;
    els.agendaLista.hidden = !lista;
    if (error) els.agendaErrorMotivo.textContent = error;
  }

  async function cargarAgenda() {
    const fecha = els.agendaFecha.value || '';
    _agendaEstado({ cargando: true });
    let data;
    try {
      const resp = await fetch('/api/datos/agenda/dia' + (fecha ? `?fecha=${encodeURIComponent(fecha)}` : ''));
      data = await resp.json();
    } catch (e) {
      _agendaEstado({ error: 'No hay conexión con el backend local.' });
      return;
    }
    if (!data.ok) {
      // El backend ya distingue: esto es "no pude preguntar", no "no hay citas".
      _agendaEstado({ error: data.motivo || 'motivo no informado' });
      return;
    }
    const citas = data.citas || [];
    if (!citas.length) {
      _agendaEstado({ vacia: true });
      return;
    }
    els.agendaLista.innerHTML = '';
    citas.forEach((c) => {
      const li = document.createElement('li');
      li.className = 'flex items-center gap-4 rounded-xl border border-outline-variant bg-surface-container-low px-4 py-3';

      const hora = document.createElement('span');
      hora.className = 'font-mono text-body-sm font-bold text-primary shrink-0 w-14';
      hora.textContent = c.hora || '—';

      const centro = document.createElement('div');
      centro.className = 'flex-1 min-w-0';
      const nombre = document.createElement('p');
      nombre.className = 'font-bold text-on-surface text-body-sm truncate';
      nombre.textContent = c.paciente_nombre || 'Sin nombre registrado';
      const motivo = document.createElement('p');
      motivo.className = 'text-[12px] text-on-surface-variant truncate';
      motivo.textContent = c.motivo || 'Sin motivo registrado';
      centro.appendChild(nombre);
      centro.appendChild(motivo);

      const estado = document.createElement('span');
      estado.className = 'font-label-caps text-[10px] px-2 py-0.5 rounded-full bg-primary/10 text-primary shrink-0';
      estado.textContent = c.estado || '—';

      li.appendChild(hora);
      li.appendChild(centro);
      li.appendChild(estado);
      els.agendaLista.appendChild(li);
    });
    _agendaEstado({ lista: true });
  }

  // ─── Mensajería (chat principal) ───
  function resetChatView() {
    els.messages.innerHTML = '';
    els.messages.appendChild(els.welcome);
    els.welcome.hidden = false;
    els.tracePanel.hidden = true;
    els.traceContent.innerHTML = '';
  }

  function renderMessagesForRole() {
    els.messages.innerHTML = '';
    const historial = state.historyByRole[state.role] || [];
    if (!historial.length) {
      els.messages.appendChild(els.welcome);
      els.welcome.hidden = false;
      els.tracePanel.hidden = true;
      return;
    }
    els.welcome.hidden = true;
    historial.forEach((turno) => {
      pintarBurbuja(turno.rol === 'usuario' ? 'usuario' : 'eir', turno.texto, turno.error);
    });
    const ultimo = [...historial].reverse().find((t) => t.pasos);
    if (ultimo && ultimo.pasos.length) {
      pintarTraza(ultimo.pasos);
      els.tracePanel.hidden = false;
    } else {
      els.tracePanel.hidden = true;
    }
    scrollToBottom();
  }

  function pintarBurbuja(quien, texto, esError) {
    if (!els.welcome.hidden) els.welcome.hidden = true;
    const row = document.createElement('div');
    row.className = 'msg-row ' + quien + (esError ? ' error' : '');
    const bubble = document.createElement('div');
    bubble.className = 'msg-bubble';
    if (quien === 'eir') {
      bubble.innerHTML = mdToHtml(texto);
    } else {
      bubble.textContent = texto;
    }
    row.appendChild(bubble);
    els.messages.appendChild(row);
    scrollToBottom();
    return row;
  }

  function pintarTraza(pasos, motivoFin) {
    els.traceContent.innerHTML = '';
    if (!pasos || !pasos.length) {
      // A-10 · el cartel vacío es CORRECTO (diagnóstico: [] es falsy en el
      // runner y cae a r.pasos, vacío porque el loop no usó tools). Lo que
      // faltaba era decir POR QUÉ (L4: honestidad legible, nunca inventar).
      const motivo = motivoFin || '';
      let mensaje;
      if (motivo === 'pregunta_aclaracion') {
        mensaje = 'El agente pidió una aclaración antes de actuar; aún no hay pasos de herramienta.';
      } else if (motivo === 'max_pasos') {
        mensaje = 'Se alcanzó el tope de pasos sin ejecutar herramientas.';
      } else if (motivo === 'timeout') {
        mensaje = 'Se agotó el tiempo de espera sin ejecutar herramientas.';
      } else if (motivo === 'completo' || motivo === 'tool_delegada' || !motivo) {
        mensaje = 'El asistente respondió directo, sin usar herramientas esta vez.';
      } else {
        mensaje = 'Sin pasos de herramienta en esta respuesta (motivo: ' + motivo + ').';
      }
      const p = document.createElement('p');
      p.className = 'text-[12px] text-on-surface-variant';
      p.textContent = mensaje;
      els.traceContent.appendChild(p);
      return;
    }
    pasos.forEach((p) => {
      const item = document.createElement('div');
      item.className = 'paso-item';
      const dot = document.createElement('span');
      dot.className = 'paso-dot material-symbols-outlined fill-icon ' + (p.ok ? 'ok' : 'err');
      dot.textContent = p.ok ? 'check_circle' : 'error';
      const body = document.createElement('div');
      body.className = 'flex-1';
      const nombre = document.createElement('div');
      nombre.className = 'paso-nombre';
      const etiqueta = ETIQUETAS_TOOL[p.herramienta] ? `${ETIQUETAS_TOOL[p.herramienta]} (${p.herramienta})` : (p.herramienta || '?');
      nombre.textContent = etiqueta + (p.ok ? ' · OK' : ' · FAIL (' + (p.motivo || 'sin motivo') + ')');
      body.appendChild(nombre);
      if (p.resumen) {
        const detalle = document.createElement('div');
        detalle.className = 'paso-detalle';
        detalle.textContent = p.resumen;
        body.appendChild(detalle);
      }
      item.appendChild(dot);
      item.appendChild(body);
      els.traceContent.appendChild(item);
    });
  }

  function addSystemNote(texto) {
    const row = document.createElement('div');
    row.style.textAlign = 'center';
    row.style.fontSize = '12px';
    row.style.color = '#42493e';
    row.style.opacity = '0.8';
    row.style.padding = '6px 0';
    row.textContent = texto;
    els.messages.appendChild(row);
    scrollToBottom();
  }

  function scrollToBottom() {
    const viewport = document.getElementById('chat-viewport');
    if (viewport) viewport.scrollTop = viewport.scrollHeight;
  }

  // D106 · motor de notificaciones ligero (toast), equivalente al eirNotify()
  // de la web (static/js/eir_notify.js) — el desktop no comparte bundle con
  // la web, así que se duplica el patrón visual, no el archivo. Mismos
  // colores que ya usa el resto del desktop (#154212 primario, #ba1a1a error).
  const NOTIFY_COLOR = { info: '#3b82f6', success: '#154212', warning: '#8a6d00', error: '#ba1a1a' };
  const NOTIFY_AUTO_MS = { info: 4000, success: 3200, warning: 0, error: 0 };

  function notifyStack() {
    let stack = document.getElementById('eir-notify-stack');
    if (!stack) {
      stack = document.createElement('div');
      stack.id = 'eir-notify-stack';
      stack.setAttribute('aria-live', 'polite');
      stack.style.cssText = 'position:fixed;right:16px;bottom:16px;z-index:9999;'
        + 'display:flex;flex-direction:column;gap:8px;max-width:320px;';
      document.body.appendChild(stack);
    }
    return stack;
  }

  function eirNotifyDesktop(mensaje, opciones) {
    const opts = opciones || {};
    const severidad = NOTIFY_COLOR[opts.severity] ? opts.severity : 'info';
    const duracion = opts.duration !== undefined ? opts.duration : NOTIFY_AUTO_MS[severidad];

    const toast = document.createElement('div');
    toast.style.cssText = 'background:#ffffff;color:#1a1c18;border-left:3px solid '
      + NOTIFY_COLOR[severidad] + ';border-radius:12px;box-shadow:0 8px 24px rgba(0,0,0,.16);'
      + 'padding:10px 14px;font-size:13px;display:flex;align-items:flex-start;gap:10px;';
    const texto = document.createElement('span');
    texto.style.cssText = 'flex:1;line-height:1.4;';
    texto.textContent = mensaje;
    const cerrar = document.createElement('button');
    cerrar.type = 'button';
    cerrar.textContent = '✕';
    cerrar.setAttribute('aria-label', 'Cerrar notificación');
    cerrar.style.cssText = 'background:none;border:none;color:#71796b;cursor:pointer;font-size:12px;padding:0;';
    const quitar = () => { if (toast.parentNode) toast.parentNode.removeChild(toast); };
    cerrar.addEventListener('click', quitar);
    toast.appendChild(texto);
    toast.appendChild(cerrar);
    notifyStack().appendChild(toast);
    if (duracion > 0) setTimeout(quitar, duracion);
    return toast;
  }
  window.eirNotifyDesktop = eirNotifyDesktop;

  // ─── A-04 · Los avisos del estado del sistema ───
  // El motor de arriba existía desde D106 y no lo llamaba nadie. Se conecta
  // aquí, con dos reglas que evitan que el arreglo se vuelva ruido:
  //
  //   1. Se avisa en el CAMBIO, no en cada sondeo. `checkConnection` corre cada
  //      20 s: un toast cada 20 s se ignora igual que uno que no existe.
  //   2. Toast = estado del sistema. Lo conversacional (plan rechazado, acción
  //      rechazada) se queda como nota en el chat. Nada se dice dos veces.
  const avisado = { credito: null, version: null, opencode: null };

  function avisarCredito(s) {
    const c = s && s.credito_hoy;
    if (c === undefined || c === null) return;
    const nivel = c <= 0 ? 'agotado' : (c <= 3 ? 'bajo' : 'ok');
    if (nivel === avisado.credito) return;          // ya se dijo
    avisado.credito = nivel;
    if (nivel === 'agotado') {
      eirNotifyDesktop('Se agotó tu crédito de nube por hoy. Puedes seguir con BYOK (OpenCode) o esperar al reinicio diario.',
                       { severity: 'error' });
    } else if (nivel === 'bajo') {
      eirNotifyDesktop('Te quedan ' + c + ' consultas de nube para hoy.',
                       { severity: 'warning' });
    }
  }

  // ─── A-06 · Panel de configuración ───
  // Los controles vinieron de la barra lateral; no se copiaron. En el sidebar
  // quedó un resumen de solo lectura: mostrar el estado no es duplicar el
  // control, y así no hay dos sitios donde cambiar lo mismo.

  function _textoResumenConfig() {
    const byok = els.inferenceModeByok();
    const motor = byok && byok.checked ? 'BYOK' : 'Nube';
    const sel = els.modelSelect;
    const modelo = sel && sel.value
      ? (sel.options[sel.selectedIndex] || {}).text || sel.value
      : 'Auto';
    return motor + ' · ' + modelo;
  }

  function actualizarResumenConfig() {
    if (els.configResumenTexto) els.configResumenTexto.textContent = _textoResumenConfig();
  }

  async function abrirConfiguracion() {
    els.settingsModal.classList.remove('hidden');
    els.settingsModal.classList.add('flex');
    els.settingsModal.setAttribute('aria-hidden', 'false');
    // Diagnóstico real, leído en el momento de abrir: nada precalculado que
    // pueda estar viejo.
    els.settingsVersion.textContent = (els.sidebarVersion.textContent || '—').trim();
    els.settingsBackend.textContent = state.connection === 'online'
      ? 'activo' : 'no responde';
    try {
      const r = await fetch('/api/opencode/estado', { cache: 'no-cache' });
      const oc = await r.json().catch(() => ({}));
      els.settingsOpencode.textContent = oc.disponible
        ? 'disponible'
        : 'no disponible (' + (oc.motivo || 'sin motivo') + ')';
    } catch (e) {
      els.settingsOpencode.textContent = 'no se pudo consultar';
    }
  }

  function cerrarConfiguracion() {
    els.settingsModal.classList.add('hidden');
    els.settingsModal.classList.remove('flex');
    els.settingsModal.setAttribute('aria-hidden', 'true');
    actualizarResumenConfig();
  }

  // ─── A-05 · La espera dice lo que está pasando, sin inventarlo ───
  // Antes: '…pensando', fijo del principio al fin. No mentía, pero tampoco
  // informaba — a los 30 segundos el doctor no sabe si el motor sigue vivo.
  //
  // LA LÍNEA que no se cruza: el cliente sabe CUÁNDO mandó la consulta y
  // CUÁNTO lleva esperando. No sabe en qué paso interno va el agente
  // (/api/shell/conversar responde una sola vez, no es streaming). Decir
  // "analizando tu caso" sería fabricar una traza — el mismo pecado que A-10
  // arregló en el panel de abajo. Por eso las fases hablan del tiempo, nunca
  // del razonamiento del modelo.
  const ESPERA_FASES = [
    { ms: 0, texto: 'Preparando la consulta…' },
    { ms: 700, texto: 'Consultando el motor…' },
    { ms: 8000, texto: 'El motor sigue trabajando…' },
    { ms: 25000, texto: 'Todavía sin respuesta. Puede tardar si el modelo está ocupado.' },
  ];

  function iniciarEspera(row, destino) {
    const nodo = row && (destino === 'chat'
      ? row.querySelector('.msg-bubble')
      : row.querySelector('p:last-of-type'));
    if (!nodo) return { detener() {} };
    const prefijo = destino === 'chat' ? '' : '[EIR] ';
    const escribir = (t) => { nodo.textContent = prefijo + t; };
    escribir(ESPERA_FASES[0].texto);
    const timers = ESPERA_FASES.slice(1)
      .map((f) => setTimeout(() => escribir(f.texto), f.ms));
    return { detener() { timers.forEach((t) => clearTimeout(t)); } };
  }

  /**
   * @param {string} rol
   * @param {string} mensaje
   * @param {{ destino: string, tokenAprobacion?: string, paradigma?: string, plan?: any, tokenPlan?: string }} opciones
   */
  async function enviarMensaje(rol, mensaje, { destino, tokenAprobacion, paradigma, plan, tokenPlan }) {
    // FIX · core/contexto_chat._limpiar() exige la clave `content` (no `text`);
    // con `text` cada turno se descartaba en silencio y el chat no tenía
    // memoria real entre mensajes, en NINGÚN paradigma ni cliente.
    // §M-064 · Lo que escribió la APP no se le devuelve al modelo como si lo
    // hubiera dicho él. Pasó de verdad: tras un fallo de nube, el turno
    // siguiente recibió "No se ejecutó ninguna herramienta." con role
    // "assistant", y el modelo se disculpó y se puso a razonar sobre una frase
    // que nunca escribió. Envenenar el historial con texto propio es peor que
    // perder ese turno: contamina toda la conversación que sigue.
    const historialPrevio = (state.historyByRole[rol] || [])
      .filter((t) => !t.sistema && !t.error)
      .slice(-10)
      .map((t) => ({ role: t.rol === 'usuario' ? 'user' : 'assistant', content: t.texto }));

    let esperaRow = null;
    if (destino === 'chat') {
      pintarBurbuja('usuario', mensaje);
      esperaRow = pintarBurbuja('eir', '…');
    } else {
      pintarLabEntry('usuario', mensaje);
      esperaRow = pintarLabEntry('eir', '…');
    }
    const espera = iniciarEspera(esperaRow, destino);   // A-05

    // M-057/M-061 · si no viene explícito (reintento tras aprobar un plan),
    // usa el paradigma que el doctor eligió con el botón "Modo plan".
    const paradigmaFinal = paradigma || (state.paradigmaPlan ? 'plan' : 'build');

    let resultado = null;
    let error = null;
    try {
      const resp = await fetch('/api/shell/conversar', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          rol, mensaje, historial: historialPrevio,
          token_aprobacion: tokenAprobacion || '',
          paradigma: paradigmaFinal,
          plan: plan || null,
          token_plan: tokenPlan || '',
          preguntas_hechas: state.preguntasPlan[rol] || 0,
        }),
      });
      const data = await resp.json().catch(() => ({}));
      if (!resp.ok) {
        error = data.error ? `${data.error}${data.detalle ? ': ' + data.detalle : ''}` : `HTTP ${resp.status}`;
      } else {
        resultado = data.resultado || {};
      }
    } catch (e) {
      error = 'backend no disponible (' + (e instanceof Error ? e.message : String(e)) + ')';
    }

    // A-05 · primero se paran los temporizadores y después se quita la
    // burbuja: si no, un timer tardío escribiría sobre un nodo ya retirado.
    // Está en el camino común, así que cubre igual el éxito y el error.
    espera.detener();
    if (esperaRow && esperaRow.remove) esperaRow.remove();

    const registro = { rol: 'usuario', texto: mensaje };
    state.historyByRole[rol] = state.historyByRole[rol] || [];
    state.historyByRole[rol].push(registro);

    if (error) {
      const texto = 'No pude completar la consulta: ' + error + '. Modo offline: solo quedan disponibles las tools locales.';
      if (destino === 'chat') pintarBurbuja('eir', texto, true);
      else pintarLabEntry('eir', texto, true);
      state.historyByRole[rol].push({ rol: 'eir', texto, error: true });
    } else {
      if (resultado.credito_restante_hoy !== undefined) {
        state.sesion.credito_hoy = resultado.credito_restante_hoy;
        pintarSesion(state.sesion);
      }
      const texto = resultado.resumen || '(sin resumen; motivo_fin: ' + (resultado.motivo_fin || 'desconocido') + ')';
      const pasos = resultado.pasos || [];
      // §M-064 · Los avisos que escribe la app (sesión vencida, límite diario,
      // nube caída) llevan este prefijo a propósito, en `cliente_cloud` y en
      // `cable_local`. Es la marca que los distingue de una respuesta del
      // modelo — si esa convención cambia, hay que cambiarla acá también.
      const esAvisoDeLaApp = typeof texto === 'string' && texto.startsWith('[EIR ·');
      if (destino === 'chat') {
        pintarBurbuja('eir', texto);
        pintarTraza(pasos, resultado.motivo_fin || '');
        // §M-064 · Solo se muestra si hubo algo que trazar. Antes se mostraba
        // SIEMPRE, y con cero pasos `pintarTraza` dibuja un placeholder que
        // ocupa alto real: el panel quedaba anclado sobre el composer y lo
        // dejaba apeñuscado. `renderMessagesForRole` ya tomaba la decisión
        // contraria con cero pasos — por eso volver a tocar la pestaña del rol
        // "arreglaba" el layout. Un solo estado, una sola regla.
        els.tracePanel.hidden = pasos.length === 0;
      } else {
        pintarLabEntry('eir', texto);
      }
      state.historyByRole[rol].push({ rol: 'eir', texto, pasos, sistema: esAvisoDeLaApp });
      registrarConversacion(rol, mensaje);

      // M-063 · wizard de preguntas: el LLM pidió aclarar antes de presentar
      // el plan. Se cuenta para el tope; el doctor responde en el MISMO
      // input, como cualquier mensaje — no hace falta UI nueva.
      if (resultado.motivo_fin === 'pregunta_aclaracion') {
        state.preguntasPlan[rol] = (state.preguntasPlan[rol] || 0) + 1;
      }
    }

    saveToStorage();
    renderHistory();

    // M-057/M-061 · el modelo propuso un PLAN completo (paradigma=plan) y
    // espera aprobación antes de que "auto" ejecute nada.
    if (!error && resultado && resultado.aprobacion_pendiente
        && resultado.aprobacion_pendiente.tipo === 'plan' && !tokenPlan) {
      state.preguntasPlan[rol] = 0; // M-063 · el wizard terminó: plan en mano
      const token = await pedirAprobacionPlan(resultado.plan, resultado.aprobacion_pendiente);
      if (token) {
        await enviarMensaje(rol, mensaje, {
          destino, paradigma: 'auto', plan: resultado.plan, tokenPlan: token,
        });
      } else {
        addSystemNote('Plan rechazado: no se ejecutó ningún paso.');
      }
      return;
    }

    // M-055 · un paso quedó esperando permiso humano. Se le muestra al doctor
    // lo que se va a ejecutar; si aprueba, se reintenta el MISMO mensaje con el
    // token. Si rechaza, no se reintenta nada.
    if (!error && resultado && resultado.aprobacion_pendiente
        && resultado.aprobacion_pendiente.tipo !== 'plan' && !tokenAprobacion) {
      const token = await pedirAprobacion(resultado.aprobacion_pendiente);
      if (token) {
        await enviarMensaje(rol, mensaje, { destino, tokenAprobacion: token });
      } else {
        addSystemNote('Acción rechazada: no se ejecutó nada.');
      }
    }
  }

  // ─── Panel Laboratorio (Cowork) ───
  function pintarLabEntry(quien, texto, esError) {
    const empty = els.labStream.querySelector('p');
    if (empty) empty.remove();
    const wrap = document.createElement('div');
    wrap.className = 'flex gap-3';
    const dot = document.createElement('div');
    dot.className = 'mt-1.5 w-2.5 h-2.5 rounded-full shrink-0';
    dot.style.background = quien === 'usuario' ? '#605f53' : (esError ? '#ba1a1a' : '#154212');
    const body = document.createElement('div');
    body.className = 'space-y-1';
    const time = document.createElement('p');
    time.className = 'font-tech-log text-[11px] text-outline';
    time.textContent = new Date().toLocaleTimeString('es-CO', { hour12: false });
    const text = document.createElement('p');
    text.className = 'text-body-sm font-semibold text-on-surface';
    text.textContent = (quien === 'usuario' ? '[Doctor] ' : '[EIR] ') + texto;
    body.appendChild(time);
    body.appendChild(text);
    wrap.appendChild(dot);
    wrap.appendChild(body);
    els.labStream.appendChild(wrap);
    els.labStream.scrollTop = els.labStream.scrollHeight;
    return wrap;
  }

  // ─── Historial / persistencia local ───
  function registrarConversacion(rol, primerMensaje) {
    const existente = state.conversations.find((c) => c.role === rol && c.pinned !== false);
    if (existente) {
      existente.timestamp = Date.now();
      return;
    }
    state.conversations.unshift({
      id: rol + '-' + Date.now(),
      role: rol,
      title: primerMensaje.slice(0, 48),
      timestamp: Date.now(),
    });
    if (state.conversations.length > 30) state.conversations.pop();
  }

  function renderHistory() {
    els.historyList.innerHTML = '';
    if (!state.conversations.length) {
      els.historyEmpty.hidden = false;
      return;
    }
    els.historyEmpty.hidden = true;
    state.conversations.forEach((c) => {
      const li = document.createElement('li');
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'history-item' + (c.role === state.role ? ' active' : '');
      btn.innerHTML =
        '<span class="h-title"></span>' +
        '<span class="h-meta"><span class="h-role"></span><span class="h-time"></span></span>';
      btn.querySelector('.h-title').textContent = c.title || '(sin título)';
      btn.querySelector('.h-role').textContent = ROLES[c.role] ? ROLES[c.role].label.toUpperCase() : c.role;
      btn.querySelector('.h-time').textContent = formatTime(c.timestamp);
      btn.addEventListener('click', () => {
        switchMode('chat');
        switchRole(c.role);
      });
      li.appendChild(btn);
      els.historyList.appendChild(li);
    });
  }

  function formatTime(ts) {
    const diff = Date.now() - ts;
    if (diff < 60000) return 'ahora';
    if (diff < 3600000) return Math.floor(diff / 60000) + 'm';
    if (diff < 86400000) return Math.floor(diff / 3600000) + 'h';
    return new Date(ts).toLocaleDateString('es-CO', { day: '2-digit', month: '2-digit' });
  }

  function saveToStorage() {
    try {
      localStorage.setItem('eir_desktop_v1_state', JSON.stringify({
        conversations: state.conversations,
        historyByRole: state.historyByRole,
      }));
    } catch (e) { /* almacenamiento no disponible: se sigue sin persistencia */ }
  }

  function loadFromStorage() {
    try {
      const raw = localStorage.getItem('eir_desktop_v1_state');
      if (!raw) return;
      const data = JSON.parse(raw);
      if (data.conversations) state.conversations = data.conversations;
      if (data.historyByRole) state.historyByRole = Object.assign(state.historyByRole, data.historyByRole);
    } catch (e) { /* datos corruptos: se ignora y se arranca limpio */ }
  }

  // ─── Sesión cloud EIR (M-052) — el token nunca toca este webview ───
  function pintarSesion(s) {
    const ok = s && s.autenticado === true;
    els.sessionLoggedOut.hidden = ok;
    els.sessionLoggedIn.hidden = !ok;
    if (ok) {
      els.sessionUser.textContent = (s.nombre || s.email || 'Sesión EIR DR.');
      els.sessionCredito.textContent = s.credito_hoy !== undefined
        ? 'Crédito restante hoy: ' + s.credito_hoy
        : (s.tier ? 'Cuenta: ' + s.tier : 'Cuenta EIR DR.');
      avisarCredito(s);                              // A-04
    } else {
      els.sessionUser.textContent = '—';
      els.sessionCredito.textContent = '';
    }
  }

  async function cargarSesion() {
    try {
      const resp = await fetch('/api/sesion', { cache: 'no-cache' });
      const data = await resp.json().catch(() => ({}));
      state.sesion = data || { autenticado: false };
    } catch (e) {
      state.sesion = { autenticado: false };
    }
    pintarSesion(state.sesion);
  }

  function abrirLogin() {
    els.loginError.hidden = true;
    els.loginModal.classList.remove('hidden');
    els.loginModal.classList.add('flex');
    els.loginEmail.focus();
  }

  function cerrarLogin() {
    els.loginModal.classList.add('hidden');
    els.loginModal.classList.remove('flex');
  }

  // ─── A-11 · Guía de uso ───
  // El contenido NO vive aquí: se lee de /api/shell/guia (core_desktop/guia.py),
  // que es estático y funciona sin conexión. Así el JS no puede desfasarse del
  // catálogo ni prometer una función que la app no tiene.

  const GUIA_VISTA_KEY = 'eir_guia_vista';

  async function cargarGuia() {
    try {
      const resp = await fetch('/api/shell/guia');
      if (!resp.ok) return;
      const data = await resp.json();
      pintarGuia(data.secciones || []);
      // Primera vez: se abre sola. Después, solo si el usuario la pide —
      // una guía que reaparece en cada arranque deja de leerse.
      if (!localStorage.getItem(GUIA_VISTA_KEY)) abrirGuia();
    } catch (e) {
      // Sin guía cargada el botón sigue existiendo; al pulsarlo se ve el
      // aviso honesto de pintarGuia([]) en vez de un modal en blanco.
      pintarGuia([]);
    }
  }

  function pintarGuia(secciones) {
    els.guiaContenido.innerHTML = '';
    if (!secciones.length) {
      const p = document.createElement('p');
      p.className = 'text-[12px] text-on-surface-variant';
      p.textContent = 'No se pudo cargar la guía en este arranque. Reinicia la aplicación para volver a intentarlo.';
      els.guiaContenido.appendChild(p);
      return;
    }
    secciones.forEach((sec, i) => {
      const det = document.createElement('details');
      det.className = 'border border-outline-variant rounded-xl overflow-hidden bg-surface-container-low';
      if (i === 0) det.open = true;   // la primera abierta: no recibe al usuario con seis cajas cerradas

      const sum = document.createElement('summary');
      sum.className = 'px-4 py-3 cursor-pointer select-none font-bold text-on-surface text-body-sm';
      sum.textContent = sec.titulo;
      det.appendChild(sum);

      const cuerpo = document.createElement('div');
      cuerpo.className = 'px-4 pb-4 flex flex-col gap-3';

      if (sec.resumen) {
        const r = document.createElement('p');
        r.className = 'text-[12px] text-on-surface-variant leading-snug';
        r.textContent = sec.resumen;
        cuerpo.appendChild(r);
      }

      (sec.puntos || []).forEach((punto) => {
        const wrap = document.createElement('div');
        const t = document.createElement('p');
        t.className = 'font-label-caps text-[10px] text-primary font-bold tracking-wide';
        t.textContent = punto.titulo;
        const d = document.createElement('p');
        d.className = 'text-[12px] text-on-surface leading-snug mt-0.5';
        d.textContent = punto.detalle;
        wrap.appendChild(t);
        wrap.appendChild(d);
        cuerpo.appendChild(wrap);
      });

      det.appendChild(cuerpo);
      els.guiaContenido.appendChild(det);
    });
  }

  function abrirGuia() {
    els.guiaModal.classList.remove('hidden');
    els.guiaModal.classList.add('flex');
    els.guiaModal.setAttribute('aria-hidden', 'false');
  }

  function cerrarGuia() {
    els.guiaModal.classList.add('hidden');
    els.guiaModal.classList.remove('flex');
    els.guiaModal.setAttribute('aria-hidden', 'true');
    localStorage.setItem(GUIA_VISTA_KEY, new Date().toISOString());
  }

  async function enviarLogin(e) {
    e.preventDefault();
    els.loginError.hidden = true;
    els.loginSubmitBtn.disabled = true;
    try {
      const resp = await fetch('/api/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email: els.loginEmail.value.trim(), password: els.loginPassword.value }),
      });
      const data = await resp.json().catch(() => ({}));
      if (!resp.ok || !data.ok) {
        els.loginError.textContent = data.error || 'No se pudo iniciar sesión';
        els.loginError.hidden = false;
      } else {
        els.loginPassword.value = '';
        cerrarLogin();
        await cargarSesion();
      }
    } catch (err) {
      els.loginError.textContent = 'Backend local no disponible';
      els.loginError.hidden = false;
    } finally {
      els.loginSubmitBtn.disabled = false;
    }
  }

  // ─── Aprobación humana de acciones de alto riesgo (M-055 · HITL) ───
  function pedirAprobacion(solicitud) {
    // Devuelve el token si el doctor aprueba, o null si rechaza. Nada se
    // ejecuta mientras esta promesa no resuelva con un token.
    return new Promise((resolve) => {
      const modal = document.getElementById('approval-modal');
      const detalle = document.getElementById('approval-detail');
      const razones = document.getElementById('approval-reasons');
      const badge = document.getElementById('approval-risk');
      const errorEl = document.getElementById('approval-error');
      const btnOk = /** @type {HTMLButtonElement} */ (document.getElementById('approval-approve-btn'));
      const btnNo = /** @type {HTMLButtonElement} */ (document.getElementById('approval-reject-btn'));
      if (!modal) { resolve(null); return; }

      const riesgo = solicitud.riesgo || {};
      detalle.textContent = solicitud.resumen || solicitud.tool || '(sin detalle)';
      badge.textContent = 'riesgo ' + (riesgo.nivel || 'alto');
      razones.innerHTML = '';
      (riesgo.razones || []).forEach((r) => {
        const li = document.createElement('li');
        li.textContent = r;
        razones.appendChild(li);
      });
      errorEl.hidden = true;
      modal.classList.remove('hidden');
      modal.classList.add('flex');

      function cerrar(valor) {
        modal.classList.add('hidden');
        modal.classList.remove('flex');
        btnOk.removeEventListener('click', onOk);
        btnNo.removeEventListener('click', onNo);
        resolve(valor);
      }

      async function onOk() {
        btnOk.disabled = true;
        try {
          const resp = await fetch('/api/shell/aprobar', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
              token: solicitud.token, tool: solicitud.tool, args: solicitud.args || {},
            }),
          });
          const data = await resp.json().catch(() => ({}));
          if (!resp.ok || !data.aprobado) {
            // Fail-closed: si el backend no confirma, no se aprueba nada.
            errorEl.textContent = 'No se pudo aprobar: ' + (data.motivo || data.error || ('HTTP ' + resp.status));
            errorEl.hidden = false;
            return;
          }
          cerrar(solicitud.token);
        } catch (e) {
          errorEl.textContent = 'Backend local no disponible';
          errorEl.hidden = false;
        } finally {
          btnOk.disabled = false;
        }
      }

      function onNo() { cerrar(null); }

      btnOk.addEventListener('click', onOk);
      btnNo.addEventListener('click', onNo);
    });
  }

  // ─── Aprobación de un PLAN completo (M-057/M-061) ───
  // Distinto de pedirAprobacion(): aquí se listan todos los pasos propuestos
  // y el "tool" firmado por el backend es literalmente "_plan" (ver
  // core/modo_plan.py::crear_solicitud_plan). Devuelve el token si el doctor
  // aprueba, o null si rechaza.
  function pedirAprobacionPlan(plan, solicitud) {
    return new Promise((resolve) => {
      const modal = document.getElementById('plan-modal');
      const pesoTotal = document.getElementById('plan-peso-total');
      const pasosEl = document.getElementById('plan-pasos');
      const errorEl = document.getElementById('plan-error');
      const btnOk = /** @type {HTMLButtonElement} */ (document.getElementById('plan-approve-btn'));
      const btnNo = /** @type {HTMLButtonElement} */ (document.getElementById('plan-reject-btn'));
      if (!modal || !plan) { resolve(null); return; }

      const pasos = plan.pasos || [];
      pesoTotal.textContent = String(plan.peso_total ?? '—');
      pasosEl.innerHTML = '';
      pasos.forEach((p) => {
        const li = document.createElement('li');
        li.textContent = `${p.tool} (peso ${p.peso}) — ${p.justificacion || 'sin justificación'}`;
        pasosEl.appendChild(li);
      });
      errorEl.hidden = true;
      modal.classList.remove('hidden');
      modal.classList.add('flex');

      function cerrar(valor) {
        modal.classList.add('hidden');
        modal.classList.remove('flex');
        btnOk.removeEventListener('click', onOk);
        btnNo.removeEventListener('click', onNo);
        resolve(valor);
      }

      async function onOk() {
        btnOk.disabled = true;
        try {
          // Reconstruye EXACTAMENTE la forma reducida que el backend firmó
          // (core/modo_plan.py::_reducir): tool/args/justificacion, sin peso.
          const pasosReducidos = pasos.map((p) => ({
            tool: p.tool, args: p.args || {}, justificacion: p.justificacion || '',
          }));
          const resp = await fetch('/api/shell/aprobar', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
              token: solicitud.token, tool: '_plan', args: { pasos: pasosReducidos },
            }),
          });
          const data = await resp.json().catch(() => ({}));
          if (!resp.ok || !data.aprobado) {
            errorEl.textContent = 'No se pudo aprobar: ' + (data.motivo || data.error || ('HTTP ' + resp.status));
            errorEl.hidden = false;
            return;
          }
          cerrar(solicitud.token);
        } catch (e) {
          errorEl.textContent = 'Backend local no disponible';
          errorEl.hidden = false;
        } finally {
          btnOk.disabled = false;
        }
      }

      function onNo() { cerrar(null); }

      btnOk.addEventListener('click', onOk);
      btnNo.addEventListener('click', onNo);
    });
  }

  async function logout() {
    try { await fetch('/api/logout', { method: 'POST' }); } catch (e) { /* local */ }
    state.sesion = { autenticado: false };
    avisado.credito = null;          // A-04 · la próxima sesión vuelve a avisar
    await cargarSesion();
    eirNotifyDesktop('Sesión cerrada. La inferencia en la nube queda desactivada.',
                     { severity: 'info' });
  }

  // ─── Señal de versión / auto-update (M-052 · D078) ───
  async function cargarVersion() {
    try {
      const resp = await fetch('/api/version', { cache: 'no-cache' });
      const v = await resp.json().catch(() => ({}));
      if (v && v.ok) {
        els.sidebarVersion.textContent = 'v' + v.actual;
        // D097 · el intento anterior de auto-update pudo fallar sin que hubiera
        // ninguna app viva para avisar en el momento (el .bat corre desacoplado
        // y sin consola). Este es el primer arranque después: si hay un aviso
        // pendiente, se muestra una sola vez y se prioriza sobre el banner normal.
        if (v.actualizacion_fallo_previa) {
          const f = v.actualizacion_fallo_previa;
          // A-04 · el .bat corre sin ninguna app viva para avisar; este es el
          // único momento en que el doctor puede enterarse de que falló.
          eirNotifyDesktop('La actualización anterior no se completó. Sigues en la versión '
                           + v.actual + '.', { severity: 'error' });
          els.updateText.textContent = 'La actualización anterior falló (' + f.detalle + '). Sigues en v' + v.actual + '.';
          els.updateLink.hidden = true;
          els.updateNowBtn.hidden = true;
          els.updateBanner.hidden = false;
          return;
        }
        if (v.hay_actualizacion) {
          state.update.version = v.disponible || '';
          // A-04 · una sola vez por versión: el banner ya está en el sidebar,
          // el toast solo sirve para que no pase desapercibido la primera vez.
          if (avisado.version !== v.disponible) {
            avisado.version = v.disponible;
            eirNotifyDesktop('Hay una versión nueva disponible: v' + v.disponible + '.',
                             { severity: 'info' });
          }
          els.updateText.textContent = 'Nueva versión · v' + v.disponible + ' (tienes v' + v.actual + ')';
          els.updateLink.href = v.url_windows || '#';
          // D078 · el botón "Actualizar ahora" solo se muestra si el release
          // trae el kill-switch encendido (L10; v.auto_update).
          els.updateNowBtn.hidden = !(v.auto_update === true);
          els.updateBanner.hidden = false;
          if (state.update.fase === 'aplicando') pintarProgresoUpdate(100, 'Actualización lista, reiniciando…');
        } else {
          els.updateBanner.hidden = true;
        }
      } else {
        els.updateBanner.hidden = true;
      }
    } catch (e) {
      els.updateBanner.hidden = true;
    }
  }

  // ─── Auto-update (D078): confirmación → descarga → reinicio ───
  function abrirConfirmacionActualizar() {
    els.updateModalVersion.textContent = 'v' + (state.update.version || '');
    els.updateModal.classList.remove('hidden');
    els.updateModal.classList.add('flex');
  }

  function cerrarConfirmacionActualizar() {
    els.updateModal.classList.add('hidden');
    els.updateModal.classList.remove('flex');
  }

  function pintarProgresoUpdate(pct, texto) {
    els.updateProgressWrap.hidden = false;
    els.updateProgressBar.style.width = Math.max(0, Math.min(100, pct)) + '%';
    if (texto) els.updateProgressText.textContent = texto;
  }

  async function iniciarActualizacion() {
    els.updateConfirmBtn.disabled = true;
    els.updateCancelBtn.disabled = true;
    cerrarConfirmacionActualizar();
    els.updateNowBtn.hidden = true;
    try {
      const resp = await fetch('/api/shell/actualizar', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
      });
      const data = await resp.json().catch(() => ({}));
      if (!resp.ok || !data.ok) {
        pintarProgresoUpdate(0, 'No se pudo iniciar: ' + (data.error || ('HTTP ' + resp.status)));
        els.updateNowBtn.hidden = false;
        return;
      }
      state.update.fase = data.fase || 'descargando';
      pintarProgresoUpdate(data.progreso || 0, data.fase === 'aplicando' ? 'Actualización lista, reiniciando…' : 'Descargando…');
      pollProgreso();
    } catch (e) {
      pintarProgresoUpdate(0, 'Backend local no disponible');
      els.updateNowBtn.hidden = false;
    } finally {
      els.updateConfirmBtn.disabled = false;
      els.updateCancelBtn.disabled = false;
    }
  }

  function pollProgreso() {
    if (state.update.pollTimer) return;
    state.update.pollTimer = setInterval(async () => {
      try {
        const resp = await fetch('/api/shell/actualizar/progreso', { cache: 'no-cache' });
        const d = await resp.json().catch(() => ({}));
        state.update.fase = d.fase || state.update.fase;
        if (d.fase === 'error') {
          pintarProgresoUpdate(0, 'Falló: ' + (d.detalle || 'error desconocido'));
          els.updateNowBtn.hidden = false;
          stopPoll();
          return;
        }
        pintarProgresoUpdate(d.progreso || 0, d.fase === 'aplicando' ? 'Actualización lista, reiniciando…' : 'Descargando…');
        if (d.fase === 'aplicando') stopPoll();
      } catch (e) { /* el backend se cerrará al reiniciar; no bloquear */ }
    }, 1000);
  }

  function stopPoll() {
    if (state.update.pollTimer) {
      clearInterval(state.update.pollTimer);
      state.update.pollTimer = null;
    }
  }

  // M-059/M-061 · motivos estables de OpenCodeServerManager.estado() → texto
  // en español para el doctor (pywebview no tiene consola visible: este
  // panel es el único lugar donde puede enterarse de por qué BYOK no responde).
  const MOTIVOS_OPENCODE = {
    opencode_no_instalado: 'OpenCode no está instalado',
    timeout_arranque: 'OpenCode tardó demasiado en arrancar',
    proceso_crasheo: 'OpenCode se cerró inesperadamente',
    fallo_persistente: 'OpenCode no pudo arrancar tras varios intentos',
    error_arranque: 'Error al iniciar OpenCode',
    error_interno: 'No se pudo consultar el estado de OpenCode',
  };

  async function checkOpencodeEstado() {
    // Diagnóstico honesto, no crítico: si falla o el endpoint no existe en
    // esta versión del backend, el status genérico de /health ya pintado
    // por checkConnection() se queda tal cual (no se sobreescribe con nada).
    try {
      const resp = await fetch('/api/opencode/estado', { cache: 'no-cache' });
      const d = await resp.json().catch(() => null);
      if (!d) return;
      if (d.disponible === false && d.motivo) {
        els.statusText.textContent = MOTIVOS_OPENCODE[d.motivo] || ('OpenCode: ' + d.motivo);
      }
    } catch (e) { /* silencioso a propósito: es un dato adicional, no crítico */ }
  }

  // ─── Estado de conexión (honesto, sin inventar "Pro"/tiers) ───
  async function checkConnection() {
    // A-04 · el estado ANTERIOR, para avisar solo en el cambio: esto corre
    // cada 20 segundos.
    const previo = state.connection;
    try {
      const resp = await fetch('/health', { cache: 'no-cache' });
      if (resp.ok) {
        state.connection = 'online';
        els.statusDot.classList.remove('offline');
        els.statusDot.classList.add('online');
        els.statusText.textContent = 'Backend local activo';
        if (previo === 'offline') {
          eirNotifyDesktop('El backend local volvió a responder.', { severity: 'success' });
        }
        await checkOpencodeEstado();
        return;
      }
      throw new Error('health check fallo');
    } catch (e) {
      state.connection = 'offline';
      els.statusDot.classList.remove('online');
      els.statusDot.classList.add('offline');
      els.statusText.textContent = 'Backend no responde';
      if (previo !== 'offline') {
        eirNotifyDesktop('El backend local dejó de responder. La app sigue mostrando lo que ya tenía guardado.',
                         { severity: 'error' });
      }
    }
  }

  document.addEventListener('DOMContentLoaded', init);
})();
