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
   * Mapa de elementos del DOM. Cada propiedad que necesita
   * .value/.disabled/.href/.requestSubmit() lleva su subtipo real anotado en
   * SU PROPIA LINEA, abajo; el resto queda como HTMLElement.
   *
   * M-075 · Aca vivia un `@type {{...}}` que declaraba el objeto entero. Se
   * quito porque llevaba 36 propiedades de atraso: cada mision agregaba un
   * elemento al literal y nadie tocaba la anotacion, asi que el candado de
   * tipos reportaba 87 errores sobre codigo que en runtime funciona bien.
   * El tipo ahora se INFIERE del literal, y un tipo inferido no se puede
   * desactualizar. Cero cambio de runtime: esto era un comentario.
   */
  const els = {
    modeBtns: () => /** @type {HTMLElement[]} */ (Array.from(document.querySelectorAll('.mode-btn'))),
    roleBtns: () => /** @type {HTMLElement[]} */ (Array.from(document.querySelectorAll('.role-btn'))),
    panelChat: el('panel-chat'),
    panelCowork: el('panel-cowork'),
    panelAuto: el('panel-auto'),
    coworkGeneric: el('cowork-generic'),
    coworkLab: el('cowork-lab'),
    // M-076 · panel de datos generico (lo llena COWORK_POR_ROL)
    coworkDatos: el('cowork-datos'),
    cdTitulo: el('cd-titulo'),
    cdSub: el('cd-sub'),
    cdBloques: el('cd-bloques'),
    cdRecargarBtn: /** @type {HTMLButtonElement} */ (el('cd-recargar-btn')),
    cdExtraRecepcion: el('cd-extra-recepcion'),
    cdExtraLab: el('cd-extra-lab'),
    cdExtraAuto: el('cd-extra-auto'),
    // A-09 · Recetas (instrucción guardada + rol que la ejecuta)
    recetasRolLabel: el('recetas-rol-label'),
    recetasRecargarBtn: /** @type {HTMLButtonElement} */ (el('recetas-recargar-btn')),
    recetasCargando: el('recetas-cargando'),
    recetasError: el('recetas-error'),
    recetasErrorMotivo: el('recetas-error-motivo'),
    recetasApagado: el('recetas-apagado'),
    recetasCuerpo: el('recetas-cuerpo'),
    recetasVacio: el('recetas-vacio'),
    recetasListaWrap: el('recetas-lista-wrap'),
    recetasLista: el('recetas-lista'),
    recetasForm: /** @type {HTMLFormElement} */ (el('recetas-form')),
    recetasNombre: /** @type {HTMLInputElement} */ (el('recetas-nombre')),
    recetasInstruccion: /** @type {HTMLTextAreaElement} */ (el('recetas-instruccion')),
    recetasFormError: el('recetas-form-error'),
    recetasGuardarBtn: /** @type {HTMLButtonElement} */ (el('recetas-guardar-btn')),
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
    updateConfirmBtn: /** @type {HTMLButtonElement} */ (el('update-confirm-btn')),
    updateCancelBtn: /** @type {HTMLButtonElement} */ (el('update-cancel-btn')),
    sidebarVersion: el('sidebar-version'),
    inferenceModeSelector: el('inference-mode-selector'),
    inferenceModeCloud: () => /** @type {HTMLInputElement} */ (document.querySelector('input[name="inference-mode"][value="cloud"]')),
    inferenceModeByok: () => /** @type {HTMLInputElement} */ (document.querySelector('input[name="inference-mode"][value="byok"]')),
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
    els.cdRecargarBtn.addEventListener('click', cargarPanelDatos);
    // A-09 · recetas
    els.recetasRecargarBtn.addEventListener('click', cargarRecetas);
    els.recetasForm.addEventListener('submit', onGuardarReceta);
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
    // M-076 - el panel de Automatizaciones deja de ser un cartel: muestra las
    // automatizaciones REALES de la cuenta. La regla no cambia — EIR prepara,
    // el clic lo da el doctor — pero ahora se ve lo que hay preparado.
    if (mode === 'auto') {
      cargarAutomatizaciones();
      cargarRecetas();          // A-09 · recetas del rol activo
    }
  }

  function switchRole(role) {
    if (!ROLES[role]) return;
    state.role = role;
    els.roleBtns().forEach((btn) => btn.classList.toggle('active', btn.dataset.role === role));
    updateRoleUI();
    if (state.mode === 'cowork') updateCoworkVariant();
    // A-09 · las recetas son por rol: cambiar de rol con el panel abierto
    // tiene que refrescar la lista, no dejar la del rol anterior a la vista.
    if (state.mode === 'auto') cargarRecetas();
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
    // M-076 - el panel de datos generico atiende a los roles declarados en
    // COWORK_POR_ROL. El cartel 'Fase 2' solo queda para los que todavia no
    // tienen lecturas: es honesto mientras sea cierto.
    const tieneDatos = !!COWORK_POR_ROL[state.role];
    els.coworkDatos.hidden = !tieneDatos;
    els.coworkDatos.classList.toggle('flex', tieneDatos);
    els.coworkGeneric.hidden = isLab || isRecepcion || tieneDatos;
    // El atributo hidden NO tapa un elemento con display:flex de una clase.
    // cowork-generic nace con `flex` fija y nadie se la quitaba nunca, asi que
    // el cartel "Fase 2" se pintaba ENCIMA del panel real: en la captura del
    // Soberano, Recepcion mostraba la agenda de verdad Y el cartel a la vez.
    // Los otros paneles ya lo resolvian con este mismo toggle; este se colo.
    els.coworkGeneric.classList.toggle('flex', !(isLab || isRecepcion || tieneDatos));
    if (tieneDatos) cargarPanelDatos();
    cargarBloquesExtra();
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


  // ─── §M-076 · Los paneles Cowork con datos reales ───
  //
  // Hasta hoy, 3 de los 4 roles mostraban un cartel que decía "Fase 2, esto es
  // un adelanto visual". El puente de datos (`cliente_datos_med.py`) YA existía
  // y llegaba a UNA sola lectura. No había que construir el producto otra vez:
  // había que enchufarlo. Es la familia F1 a escala de panel.
  //
  // Cada bloque hereda los CUATRO estados de la agenda (A-08), y por la misma
  // razón: "no pude preguntar" y "no hay nada" no son lo mismo. Confundirlos le
  // diría al doctor que no tiene trabajo pendiente cuando se le cayó la sesión.
  //
  // Las filas se arman con createElement + textContent, NUNCA con innerHTML:
  // por acá viajan nombres de pacientes y diagnósticos.

  const COWORK_POR_ROL = {
    odontologo: {
      titulo: 'Odontólogo · Tu trabajo abierto',
      sub: 'Lo que falta por cerrar, traído de tu cuenta. Para editar una historia EIR te lleva a la web: no hay dos sitios que puedan cerrarla.',
      bloques: [
        {
          titulo: 'Historias sin cerrar',
          lectura: 'historias',
          lista: (d) => (d.historias || []).filter((h) => !h.cerrada),
          vacio: 'No tienes historias abiertas. Están todas cerradas.',
          fila: (h) => ({
            izq: String(h.id || '').slice(0, 8) || '—',
            titulo: h.diagnostico || 'Sin diagnóstico registrado',
            sub: 'Última actualización: ' + String(h.actualizado_en || '—').slice(0, 10),
            chip: 'abierta',
          }),
        },
        {
          titulo: 'Próximos controles de ortodoncia',
          lectura: 'ortodoncia',
          lista: (d) => d.proximos_controles || [],
          vacio: 'No hay controles de ortodoncia agendados.',
          fila: (c) => ({
            izq: String(c.proxima_cita || '—').slice(5),
            titulo: 'Historia ' + String(c.hc_id || '').slice(0, 8),
            sub: 'Control programado para ' + (c.proxima_cita || '—'),
            chip: 'control',
          }),
        },
      ],
    },
    // ─── §M-084 · Los tres roles que veían el cartel "Fase 2" ───
    //
    // No es que la Fase 2 no se activó: se activó POR ROL. `laboratorio` y
    // `recepcion` tienen panel propio, `odontologo` este genérico, y `marketing`
    // nunca tuvo. `auxiliar` y `gerencia` tampoco, porque nacieron en M-083 — ese
    // hueco lo agrandé yo al sumarlos sin panel.
    //
    // Ninguno agrega una lectura nueva: todas ya están en la LISTA BLANCA de
    // `/api/datos/<nombre>`, que no se toca.

    marketing: {
      titulo: 'Marketing · El pulso, sin la ficha',
      sub: 'Cuánta gente hay para recontactar y cuántas solicitudes entraron. Cifras, nunca nombres: el material publicitario no toca datos de un paciente (Ley 1581, y la frontera de rol de M-083 deja lo clínico fuera de marketing).',
      bloques: [
        {
          titulo: 'Pacientes por recontactar',
          lectura: 'recall',
          // Se devuelve UNA fila con el conteo, nunca los registros. La fila que
          // se pinta solo lleva un número: no hay forma de que un nombre llegue a
          // la pantalla aunque el backend lo mande.
          lista: (d) => {
            const n = (d.candidatos || d.recall || []).length;
            return n ? [{ n }] : [];
          },
          vacio: 'Nadie pendiente de recontacto hoy.',
          fila: (x) => ({
            izq: String(x.n),
            titulo: x.n === 1 ? 'una persona por recontactar' : x.n + ' personas por recontactar',
            sub: 'El mensaje listo y a quién va, en tu cuenta web.',
            chip: 'total',
          }),
        },
        {
          titulo: 'Solicitudes del portal',
          lectura: 'solicitudes',
          lista: (d) => {
            const n = (d.solicitudes || []).length;
            return n ? [{ n }] : [];
          },
          vacio: 'Sin solicitudes nuevas por el portal.',
          fila: (x) => ({
            izq: String(x.n),
            titulo: x.n === 1 ? 'una solicitud de valoración' : x.n + ' solicitudes de valoración',
            sub: 'Quién y cómo contactarlo, en tu cuenta web.',
            chip: 'total',
          }),
        },
      ],
    },

    auxiliar: {
      titulo: 'Auxiliar · Lo que hay que alistar',
      sub: 'La agenda de hoy por hora y procedimiento — que es lo que define qué bandeja se arma. El nombre del paciente está en el panel del consultorio; acá no hace falta.',
      bloques: [
        {
          titulo: 'Citas de hoy',
          lectura: 'agenda/dia',
          lista: (d) => d.citas || [],
          vacio: 'No hay citas agendadas para hoy.',
          // `paciente_nombre` viene en el dato y NO se usa, a propósito.
          fila: (c) => ({
            izq: c.hora || '—',
            titulo: c.motivo || 'Sin motivo registrado',
            sub: 'Alistar según el procedimiento',
            chip: 'cita',
          }),
        },
      ],
    },

    gerencia: {
      titulo: 'Gerencia · Cómo va el consultorio',
      sub: 'Agregados, no fichas. Es el único rol de solo lectura: mira y no toca, y una decisión con efecto la toma una persona.',
      bloques: [
        {
          titulo: 'Historias pendientes de cerrar',
          lectura: 'historias',
          lista: (d) => {
            const n = (d.historias || []).filter((h) => !h.cerrada).length;
            return n ? [{ n }] : [];
          },
          vacio: 'No hay historias abiertas. Están todas cerradas.',
          fila: (x) => ({
            izq: String(x.n),
            titulo: x.n === 1 ? 'una historia sin cerrar' : x.n + ' historias sin cerrar',
            sub: 'Una historia abierta es una glosa esperando (Res. 1995/1999).',
            chip: 'abiertas',
          }),
        },
        {
          titulo: 'Órdenes de laboratorio en curso',
          lectura: 'ordenes',
          // `ordenes` trae `paciente_nombre`; acá solo se cuenta por estado.
          lista: (d) => {
            const abiertas = (d.ordenes || []).filter((o) => o.estado !== 'entregado');
            return abiertas.length ? [{ n: abiertas.length }] : [];
          },
          vacio: 'No hay órdenes de laboratorio en curso.',
          fila: (x) => ({
            izq: String(x.n),
            titulo: x.n === 1 ? 'una orden sin entregar' : x.n + ' órdenes sin entregar',
            sub: 'El detalle de cada una, en el rol Laboratorio.',
            chip: 'en curso',
          }),
        },
      ],
    },
  };

  /** Un bloque del panel: cabecera + los cuatro estados. Devuelve sus nodos. */
  function _construirBloque(cfg) {
    const caja = document.createElement('section');

    const h = document.createElement('h2');
    h.className = 'text-title-md font-bold text-on-surface mb-3';
    h.textContent = cfg.titulo;
    caja.appendChild(h);

    const cargando = document.createElement('div');
    cargando.className = 'flex items-center gap-3 text-on-surface-variant text-body-sm py-6';
    cargando.textContent = 'Consultando…';

    const error = document.createElement('div');
    error.className = 'rounded-xl border border-error/30 bg-error/5 px-4 py-3';
    error.hidden = true;
    const errorTitulo = document.createElement('p');
    errorTitulo.className = 'font-bold text-on-surface text-body-sm';
    errorTitulo.textContent = 'No pude consultar este dato';
    const errorMotivo = document.createElement('p');
    errorMotivo.className = 'text-[12px] text-on-surface-variant mt-0.5';
    error.appendChild(errorTitulo);
    error.appendChild(errorMotivo);

    const vacio = document.createElement('div');
    vacio.className = 'text-on-surface-variant text-body-sm py-6';
    vacio.hidden = true;

    const lista = document.createElement('ul');
    lista.className = 'flex flex-col gap-2';
    lista.hidden = true;

    caja.appendChild(cargando);
    caja.appendChild(error);
    caja.appendChild(vacio);
    caja.appendChild(lista);
    return { caja, cargando, error, errorMotivo, vacio, lista };
  }

  /** Pinta una fila. Sin innerHTML: por acá viajan datos de paciente. */
  function _pintarFilaDatos(datos) {
    const li = document.createElement('li');
    li.className = 'flex items-center gap-4 rounded-xl border border-outline-variant bg-surface-container-low px-4 py-3';

    const izq = document.createElement('span');
    izq.className = 'font-mono text-body-sm font-bold text-primary shrink-0 w-16 truncate';
    izq.textContent = datos.izq;

    const centro = document.createElement('div');
    centro.className = 'flex-1 min-w-0';
    const titulo = document.createElement('p');
    titulo.className = 'font-bold text-on-surface text-body-sm truncate';
    titulo.textContent = datos.titulo;
    const sub = document.createElement('p');
    sub.className = 'text-[12px] text-on-surface-variant truncate';
    sub.textContent = datos.sub;
    centro.appendChild(titulo);
    centro.appendChild(sub);

    const chip = document.createElement('span');
    chip.className = 'font-label-caps text-[10px] px-2 py-0.5 rounded-full bg-primary/10 text-primary shrink-0';
    chip.textContent = datos.chip;

    li.appendChild(izq);
    li.appendChild(centro);
    li.appendChild(chip);
    return li;
  }

  async function _cargarBloque(cfg, nodos) {
    nodos.cargando.hidden = false;
    nodos.error.hidden = true;
    nodos.vacio.hidden = true;
    nodos.lista.hidden = true;

    let data;
    try {
      const resp = await fetch('/api/datos/' + cfg.lectura);
      data = await resp.json();
    } catch (e) {
      nodos.cargando.hidden = true;
      nodos.errorMotivo.textContent = 'No hay conexión con el backend local.';
      nodos.error.hidden = false;
      return;
    }
    nodos.cargando.hidden = true;

    if (!data || !data.ok) {
      // El backend ya distinguió: esto es "no pude preguntar", no "no hay nada".
      nodos.errorMotivo.textContent = (data && data.motivo) || 'motivo no informado';
      nodos.error.hidden = false;
      return;
    }

    const filas = cfg.lista(data) || [];
    if (!filas.length) {
      // Se preguntó y no hay nada. Es un dato, no un error.
      nodos.vacio.textContent = cfg.vacio;
      nodos.vacio.hidden = false;
      return;
    }

    nodos.lista.textContent = '';
    filas.forEach((f) => nodos.lista.appendChild(_pintarFilaDatos(cfg.fila(f))));
    nodos.lista.hidden = false;
  }

  function cargarPanelDatos() {
    const cfg = COWORK_POR_ROL[state.role];
    if (!cfg) return;
    els.cdTitulo.textContent = cfg.titulo;
    els.cdSub.textContent = cfg.sub;
    els.cdBloques.textContent = '';
    cfg.bloques.forEach((b) => {
      const nodos = _construirBloque(b);
      els.cdBloques.appendChild(nodos.caja);
      _cargarBloque(b, nodos);
    });
  }



  // §M-076 · Bloques que se suman a un panel que YA existe, en vez de
  // reemplazarlo. Recepción tiene su agenda y Laboratorio su visor 3D: lo que
  // les faltaba era el resto de su trabajo, no otra pantalla.
  const BLOQUES_EXTRA = {
    recepcion: [
      {
        titulo: 'Solicitudes de valoración',
        lectura: 'solicitudes',
        lista: (d) => d.solicitudes || [],
        vacio: 'Nadie ha pedido una valoración por el portal.',
        fila: (s) => ({
          izq: String(s.creado_en || s.fecha || '—').slice(5, 10),
          titulo: s.nombre || 'Sin nombre',
          sub: s.motivo || s.mensaje || 'Sin motivo registrado',
          chip: s.estado || 'nueva',
        }),
      },
      {
        titulo: 'A quién recontactar',
        lectura: 'recall',
        lista: (d) => d.candidatos || [],
        vacio: 'No hay pacientes por recontactar hoy.',
        fila: (c) => ({
          izq: String(c.tipo || '—').slice(0, 8),
          titulo: c.paciente_nombre || c.nombre || 'Sin nombre',
          sub: c.razon || c.motivo || 'Sin razón registrada',
          chip: c.tipo || 'recall',
        }),
      },
    ],
    laboratorio: [
      {
        titulo: 'Órdenes de laboratorio',
        lectura: 'ordenes',
        lista: (d) => (d.ordenes || []).filter((o) => o.estado !== 'entregado'),
        vacio: 'No hay órdenes pendientes. Están todas entregadas.',
        fila: (o) => ({
          izq: String(o.diente_fdi || '—'),
          titulo: o.trabajo || 'Sin trabajo registrado',
          sub: (o.material || 'sin material') + ' · entrega ' + (o.fecha_entrega || 'sin fecha'),
          chip: o.estado || 'recibido',
        }),
      },
    ],
  };

  /** Pinta una lista de bloques dentro de un contenedor. */
  function _pintarBloquesEn(contenedor, bloques) {
    if (!contenedor) return;
    contenedor.textContent = '';
    bloques.forEach((b) => {
      const nodos = _construirBloque(b);
      contenedor.appendChild(nodos.caja);
      _cargarBloque(b, nodos);
    });
  }

  /** Los bloques extra del rol actual, si tiene. */
  function cargarBloquesExtra() {
    const contenedor = state.role === 'recepcion' ? els.cdExtraRecepcion
      : state.role === 'laboratorio' ? els.cdExtraLab
        : null;
    const bloques = BLOQUES_EXTRA[state.role];
    if (contenedor && bloques) _pintarBloquesEn(contenedor, bloques);
  }



  // §M-076 · Las automatizaciones REALES de la cuenta.
  //
  // El panel decía "no hay motor de recetas en el escritorio" — y era cierto,
  // sigue siéndolo. Pero también decía que el recall y las solicitudes del
  // portal viven "en tu cuenta web, no en esta app", y eso ya no tiene por qué
  // ser verdad: el puente de datos las alcanza igual que a la agenda.
  //
  // Lo que NO cambia, y por eso el texto de arriba se queda: EIR prepara, el
  // clic lo da el doctor. Acá se muestra lo preparado; nadie le escribe a un
  // paciente desde esta pantalla.
  const BLOQUES_AUTOMATIZACIONES = [
    {
      titulo: 'Recall · a quién recontactar',
      lectura: 'recall',
      lista: (d) => d.candidatos || [],
      vacio: 'Hoy no hay pacientes por recontactar. Es un dato de tu cuenta, no un error.',
      fila: (c) => ({
        izq: String(c.tipo || '—').slice(0, 8),
        titulo: c.paciente_nombre || c.nombre || 'Sin nombre',
        sub: c.razon || c.motivo || 'Sin razón registrada',
        chip: 'preparado',
      }),
    },
    {
      titulo: 'Portal · quién pidió una valoración',
      lectura: 'solicitudes',
      lista: (d) => d.solicitudes || [],
      vacio: 'Nadie ha pedido una valoración por el portal.',
      fila: (s) => ({
        izq: String(s.creado_en || s.fecha || '—').slice(5, 10),
        titulo: s.nombre || 'Sin nombre',
        sub: s.motivo || s.mensaje || 'Sin motivo registrado',
        chip: s.estado || 'nueva',
      }),
    },
  ];

  function cargarAutomatizaciones() {
    _pintarBloquesEn(els.cdExtraAuto, BLOQUES_AUTOMATIZACIONES);
  }


  // §A-09 · Recetas: instrucción guardada + rol que la ejecuta.
  //
  // El almacén y las rutas los construye otro agente en paralelo
  // (core_desktop/recetas.py, routes_desktop.py). Este bloque codifica
  // exactamente contra ESE contrato, no contra uno inventado:
  //   GET    /api/shell/recetas               -> {ok, habilitado, recetas}
  //   POST   /api/shell/recetas                {nombre, instruccion, rol} -> {ok, receta}
  //   DELETE /api/shell/recetas/<id>           -> {ok}
  //   POST   /api/shell/recetas/<id>/disparar  {rol} -> {ok, rol_efectivo, rol_guardado, aviso, resultado}
  //
  // `habilitado` nace en falso (L10): apagado es una decisión válida del
  // Soberano, no una falla. Cinco ramas que NUNCA se pisan entre sí (A-08):
  // cargando · error ("no pude preguntar") · apagado (decisión, no error) ·
  // vacío ("no hay nada") · con datos. Confundir cualquiera de las tres
  // últimas le mentiría al doctor sobre por qué no ve nada en pantalla.
  //
  // Las filas se arman con createElement + textContent, JAMÁS innerHTML: acá
  // viaja el nombre y la instrucción que el propio doctor escribió.

  function _recetasEstado({ cargando = false, error = '', apagado = false, cuerpo = false } = {}) {
    els.recetasCargando.hidden = !cargando;
    els.recetasError.hidden = !error;
    if (error) els.recetasErrorMotivo.textContent = error;
    els.recetasApagado.hidden = !apagado;
    els.recetasCuerpo.hidden = !cuerpo;
  }

  async function cargarRecetas() {
    els.recetasRolLabel.textContent = (ROLES[state.role] || {}).label || state.role;
    _recetasEstado({ cargando: true });

    let data;
    try {
      const resp = await fetch('/api/shell/recetas');
      data = await resp.json();
    } catch (e) {
      _recetasEstado({ error: 'No hay conexión con el backend local.' });
      return;
    }

    if (!data || !data.ok) {
      // El backend ya distingue esto de "apagado" y de "vacío": si llega acá
      // es porque algo se rompió, nunca porque el interruptor está en 0.
      _recetasEstado({ error: (data && (data.detalle || data.error)) || 'motivo no informado' });
      return;
    }

    if (!data.habilitado) {
      // Apagado es un DATO, no un error: el Soberano no encendió el
      // interruptor todavía. El texto de arriba del panel sigue siendo cierto.
      _recetasEstado({ apagado: true });
      return;
    }

    // El GET trae TODAS las recetas del doctor; el filtro por rol activo es
    // del frontend porque la ruta no toma parámetro de rol (ver contrato).
    const propias = (data.recetas || []).filter((r) => r.rol === state.role);
    _recetasEstado({ cuerpo: true });

    els.recetasVacio.hidden = !!propias.length;
    els.recetasListaWrap.hidden = !propias.length;
    els.recetasLista.textContent = '';
    propias.forEach((r) => els.recetasLista.appendChild(_construirFilaReceta(r)));
  }

  /** Una fila de receta: nombre + instrucción + Disparar/Borrar + su salida. */
  function _construirFilaReceta(receta) {
    const li = document.createElement('li');
    li.className = 'rounded-lg border border-outline-variant bg-white px-3 py-2.5 flex flex-col gap-2';

    const fila = document.createElement('div');
    fila.className = 'flex items-start gap-2';

    const centro = document.createElement('div');
    centro.className = 'flex-1 min-w-0';
    const nombre = document.createElement('p');
    nombre.className = 'font-bold text-on-surface text-[12px] truncate';
    nombre.textContent = receta.nombre;
    const instruccion = document.createElement('p');
    instruccion.className = 'text-[11px] text-on-surface-variant mt-0.5 whitespace-pre-wrap break-all';
    instruccion.textContent = receta.instruccion;
    centro.appendChild(nombre);
    centro.appendChild(instruccion);

    const acciones = document.createElement('div');
    acciones.className = 'flex items-center gap-1 shrink-0';

    const dispararBtn = document.createElement('button');
    dispararBtn.type = 'button';
    dispararBtn.className = 'btn-primary text-[11px] px-2 py-1.5';
    dispararBtn.textContent = 'Disparar';

    const borrarBtn = document.createElement('button');
    borrarBtn.type = 'button';
    borrarBtn.className = 'text-on-surface-variant hover:text-error transition-colors p-1';
    borrarBtn.setAttribute('aria-label', 'Borrar receta: ' + receta.nombre);
    borrarBtn.title = 'Borrar receta';
    const borrarIcono = document.createElement('span');
    borrarIcono.className = 'material-symbols-outlined text-[16px]';
    borrarIcono.setAttribute('aria-hidden', 'true');
    borrarIcono.textContent = 'delete';
    borrarBtn.appendChild(borrarIcono);

    acciones.appendChild(dispararBtn);
    acciones.appendChild(borrarBtn);
    fila.appendChild(centro);
    fila.appendChild(acciones);
    li.appendChild(fila);

    // Zona de aviso/resultado tras disparar. Nace oculta (el wrapper exterior
    // no carga clase de layout: mismo cuidado de hidden-vs-flex de arriba).
    const salidaWrap = document.createElement('div');
    salidaWrap.hidden = true;
    const salida = document.createElement('div');
    salida.className = 'border-t border-outline-variant pt-1 flex flex-col gap-1';
    salidaWrap.appendChild(salida);
    li.appendChild(salidaWrap);

    dispararBtn.addEventListener('click', () => _dispararReceta(receta, dispararBtn, salidaWrap, salida));
    borrarBtn.addEventListener('click', () => _borrarReceta(receta, li));

    return li;
  }

  async function _dispararReceta(receta, btn, salidaWrap, salida) {
    btn.disabled = true;
    const textoOriginal = btn.textContent;
    btn.textContent = 'Disparando…';
    salida.textContent = '';
    salidaWrap.hidden = true;

    let data;
    try {
      const resp = await fetch('/api/shell/recetas/' + encodeURIComponent(receta.id) + '/disparar', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        // Siempre el rol ACTIVO, nunca el guardado en la receta (M-083/D139):
        // correr con el guardado sería una escalada de privilegios a un clic.
        body: JSON.stringify({ rol: state.role }),
      });
      data = await resp.json().catch(() => ({}));
    } catch (e) {
      btn.disabled = false;
      btn.textContent = textoOriginal;
      eirNotifyDesktop('No hay conexión con el backend local: no se pudo disparar la receta.',
                       { severity: 'error' });
      return;
    }
    btn.disabled = false;
    btn.textContent = textoOriginal;

    if (!data || !data.ok) {
      const motivo = (data && (data.detalle || data.error)) || 'motivo no informado';
      eirNotifyDesktop('No se pudo disparar "' + receta.nombre + '": ' + motivo, { severity: 'error' });
      return;
    }

    // El aviso (rol activo distinto del guardado) va ANTES que el resultado:
    // el doctor tiene que saber con qué rol corrió antes de leer qué hizo.
    if (data.aviso) {
      const avisoEl = document.createElement('p');
      avisoEl.className = 'text-[11px] text-on-surface font-bold';
      avisoEl.textContent = data.aviso;
      salida.appendChild(avisoEl);
    }

    // `resultado` es EXACTAMENTE lo que devuelve runner.ejecutar_local() —el
    // mismo camino que /api/shell/conversar (ver routes_desktop.py). Se lee
    // igual que ahí (resultado.resumen / motivo_fin), nunca se inventa un
    // campo nuevo. Si pide aprobación humana (HITL), esta fila no abre ese
    // flujo — no es su alcance— y lo dice en vez de fingir que no pasó nada.
    const resultado = data.resultado || {};
    const resultadoEl = document.createElement('p');
    resultadoEl.className = 'text-[11px] text-on-surface-variant whitespace-pre-wrap';
    if (resultado.aprobacion_pendiente) {
      const rolLbl = (ROLES[data.rol_efectivo] || {}).label || data.rol_efectivo;
      resultadoEl.textContent = 'Esta receta necesita tu aprobación antes de seguir. '
        + 'Escribila en el chat de "' + rolLbl + '" para aprobarla paso a paso.';
    } else {
      resultadoEl.textContent = resultado.resumen
        || ('(sin resumen; motivo_fin: ' + (resultado.motivo_fin || 'desconocido') + ')');
    }
    salida.appendChild(resultadoEl);
    salidaWrap.hidden = false;
  }

  async function _borrarReceta(receta, li) {
    // A-04/CEN-F11-03 · nunca confirm() nativo. El escritorio es autocontenido
    // y no carga static/js/eir_confirmar.js del proyecto principal, así que
    // `eirConfirmarDesktop` (abajo) replica el mismo contrato con los tokens
    // visuales del escritorio: promesa true/false, Escape, foco atrapado,
    // foco devuelto, y el foco arranca en "Cancelar" por ser irreversible.
    const ok = await eirConfirmarDesktop(
      '¿Borrar la receta "' + receta.nombre + '"? Esta acción no se puede deshacer.',
      { peligro: true, aceptar: 'Borrar', cancelar: 'Cancelar' }
    );
    if (!ok) return;

    let data;
    try {
      const resp = await fetch('/api/shell/recetas/' + encodeURIComponent(receta.id), { method: 'DELETE' });
      data = await resp.json().catch(() => ({}));
    } catch (e) {
      eirNotifyDesktop('No hay conexión con el backend local: no se pudo borrar la receta.',
                       { severity: 'error' });
      return;
    }
    if (!data || !data.ok) {
      eirNotifyDesktop('No se pudo borrar la receta: ' + ((data && data.error) || 'motivo no informado'),
                       { severity: 'error' });
      return;
    }
    eirNotifyDesktop('Receta borrada.', { severity: 'info' });
    // Se vuelve a consultar en vez de solo quitar el <li>: la fuente de
    // verdad es el disco, no el DOM que ya se pintó.
    cargarRecetas();
  }

  async function onGuardarReceta(ev) {
    ev.preventDefault();
    els.recetasFormError.hidden = true;
    const nombre = els.recetasNombre.value.trim();
    const instruccion = els.recetasInstruccion.value.trim();
    if (!nombre || !instruccion) {
      els.recetasFormError.textContent = 'Completa el nombre y la instrucción.';
      els.recetasFormError.hidden = false;
      return;
    }

    els.recetasGuardarBtn.disabled = true;
    let data;
    try {
      const resp = await fetch('/api/shell/recetas', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ nombre, instruccion, rol: state.role }),
      });
      data = await resp.json().catch(() => ({}));
    } catch (e) {
      els.recetasGuardarBtn.disabled = false;
      els.recetasFormError.textContent = 'No hay conexión con el backend local.';
      els.recetasFormError.hidden = false;
      return;
    }
    els.recetasGuardarBtn.disabled = false;

    if (!data || !data.ok) {
      els.recetasFormError.textContent = (data && (data.detalle || data.error)) || 'No se pudo guardar la receta.';
      els.recetasFormError.hidden = false;
      return;
    }

    els.recetasForm.reset();
    eirNotifyDesktop('Receta guardada.', { severity: 'success' });
    cargarRecetas();
  }

  /**
   * A-09 · Confirmación propia, sin `confirm()` nativo (CEN-F11-03).
   *
   * Mismo contrato que la versión web (`static/js/eir_confirmar.js`, §M-071):
   * devuelve una promesa true/false, cierra con Escape, atrapa el foco entre
   * los dos botones, devuelve el foco a quien abrió el diálogo, y arranca el
   * foco en "Cancelar" cuando la acción es peligrosa — un Enter distraído no
   * puede ser un borrado. No se reusa el archivo original porque
   * desktop_app.js declara arriba que es autocontenido (cero dependencia de
   * /static/ del proyecto principal); esto usa los tokens del escritorio
   * (bg-black/50, btn-primary/btn-ghost, bg-error) en vez de esa hoja aparte.
   */
  function eirConfirmarDesktop(mensaje, opts) {
    opts = opts || {};
    return new Promise((resolver) => {
      const previo = /** @type {HTMLElement | null} */ (document.activeElement);

      const velo = document.createElement('div');
      velo.className = 'fixed inset-0 z-50 flex items-center justify-center bg-black/50';

      const caja = document.createElement('div');
      caja.className = 'bg-surface-container-lowest border border-outline-variant rounded-2xl p-6 w-[340px] soft-shadow';
      caja.setAttribute('role', 'alertdialog');
      caja.setAttribute('aria-modal', 'true');

      const h = document.createElement('h3');
      h.className = 'text-headline-sm font-bold text-on-surface mb-1';
      h.textContent = opts.titulo || (opts.peligro ? 'Confirmar acción' : '¿Continuar?');

      const p = document.createElement('p');
      p.className = 'text-[12px] text-on-surface-variant mb-4 leading-snug';
      // textContent, no innerHTML: acá puede viajar el nombre de una receta.
      p.textContent = String(mensaje == null ? '' : mensaje);

      const filaBtns = document.createElement('div');
      filaBtns.className = 'flex gap-2';
      const aceptar = document.createElement('button');
      aceptar.type = 'button';
      aceptar.className = 'flex-1 text-[12px] px-3 py-2.5 rounded-lg font-bold transition-colors '
        + (opts.peligro ? 'bg-error text-on-primary hover:opacity-90' : 'btn-primary');
      aceptar.textContent = opts.aceptar || 'Aceptar';
      const cancelar = document.createElement('button');
      cancelar.type = 'button';
      cancelar.className = 'btn-ghost flex-1 text-[12px] px-3 py-2.5';
      cancelar.textContent = opts.cancelar || 'Cancelar';
      filaBtns.appendChild(aceptar);
      filaBtns.appendChild(cancelar);

      caja.appendChild(h);
      caja.appendChild(p);
      caja.appendChild(filaBtns);
      velo.appendChild(caja);

      let cerrado = false;
      function cerrar(valor) {
        if (cerrado) return;
        cerrado = true;
        document.removeEventListener('keydown', teclado, true);
        if (velo.parentNode) velo.parentNode.removeChild(velo);
        try { if (previo && previo.focus) previo.focus(); } catch (e) { /* no pasa nada */ }
        resolver(valor);
      }
      function teclado(ev) {
        if (ev.key === 'Escape') { ev.preventDefault(); cerrar(false); return; }
        if (ev.key !== 'Tab') return;
        const focos = [aceptar, cancelar];
        const i = focos.indexOf(/** @type {HTMLButtonElement} */ (document.activeElement));
        ev.preventDefault();
        const siguiente = ev.shiftKey ? (i <= 0 ? focos.length - 1 : i - 1) : (i === focos.length - 1 ? 0 : i + 1);
        focos[siguiente].focus();
      }
      aceptar.addEventListener('click', () => cerrar(true));
      cancelar.addEventListener('click', () => cerrar(false));
      velo.addEventListener('mousedown', (ev) => { if (ev.target === velo) cerrar(false); });
      document.addEventListener('keydown', teclado, true);

      document.body.appendChild(velo);
      (opts.peligro ? cancelar : aceptar).focus();
    });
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

  /** §M-079 · Cuando EIR dice "eso vive en la web", que se pueda ir.
   *
   * El prompt le prohibe ejecutar lo que no esta en su lista y le dice donde
   * vive el resto. Eso es correcto y deliberado. Lo que faltaba era el paso
   * siguiente: el doctor leia "eso vive en la web" y no tenia como llegar.
   *
   * Las rutas las decide el SERVIDOR, cruzando lo que el modelo escribio con
   * lo que el catalogo declara. Aca no se inventa ninguna: si la lista viene
   * vacia, no se pinta nada.
   *
   * target="_blank" es el patron que el escritorio ya usa para salir al
   * navegador del sistema (pywebview): el mismo del enlace de registro y del
   * boton de descarga. NUNCA se abre dentro del webview local.
   */
  function pintarEnlaces(row, enlaces) {
    if (!row || !Array.isArray(enlaces) || !enlaces.length) return;
    const caja = document.createElement('div');
    caja.className = 'msg-enlaces';
    enlaces.forEach((e) => {
      const url = e && typeof e.url === 'string' ? e.url : '';
      // Solo https, y solo lo que el servidor compuso. Un `javascript:` o un
      // `file://` colado en la respuesta no se convierte en un clic.
      if (url.indexOf('https://') !== 0) return;
      const a = document.createElement('a');
      a.className = 'msg-enlace';
      a.href = url;
      a.target = '_blank';
      a.rel = 'noopener';
      a.textContent = 'Abrir ' + (e.titulo || url) + ' en la web';
      caja.appendChild(a);
    });
    if (caja.childNodes.length) row.appendChild(caja);
  }

  /**
   * §M-085 · Los archivos que una tool del SERVIDOR produjo en este turno.
   *
   * Llegan como REFERENCIA (id + tipo + tamaño + url), nunca como bytes: la
   * imagen vive en el almacén de EIR Cloud y este escritorio está en otro
   * computador. Meter el binario en la respuesta habría metido ~60 KB de
   * base64 en el contexto del modelo, repetidos en cada turno siguiente.
   *
   * `createElement` + `textContent`, jamás `innerHTML`: por aquí viajan
   * nombres de archivo que compone el servidor, y un `<img onerror=...>` en un
   * `filename` sería una inyección. La regla ya está escrita en este archivo y
   * aquí se cumple igual.
   */
  function pintarArtefactos(row, artefactos) {
    if (!row || !Array.isArray(artefactos) || !artefactos.length) return;
    const caja = document.createElement("div");
    caja.className = "msg-artefactos";
    artefactos.forEach((a) => {
      const url = a && typeof a.url === "string" ? a.url : "";
      // Misma guarda que los enlaces: solo https, y solo lo que el servidor
      // compuso. Un `javascript:` colado en la respuesta no se vuelve un clic.
      if (url.indexOf("https://") !== 0) return;

      const bloque = document.createElement("div");
      bloque.className = "artefacto";

      if (a.kind === "image") {
        const img = document.createElement("img");
        img.className = "artefacto-img";
        img.src = url;
        img.alt = a.filename || "imagen generada";
        img.loading = "lazy";
        bloque.appendChild(img);
      }

      const pie = document.createElement("a");
      pie.className = "artefacto-pie";
      pie.href = url;
      pie.target = "_blank";
      pie.rel = "noopener";
      const kb = Number(a.size_bytes) > 0
        ? " · " + Math.round(Number(a.size_bytes) / 1024) + " KB" : "";
      pie.textContent = (a.filename || "archivo") + kb + " · abrir";
      bloque.appendChild(pie);

      caja.appendChild(bloque);
    });
    if (caja.childNodes.length) row.appendChild(caja);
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
    // §M-079 · el orbe se construye UNA sola vez y sobrevive a los cambios
    // de fase. Recrearlo en cada fase reiniciaria la onda, y el doctor veria
    // un parpadeo justo cuando lo que le estamos diciendo es "sigo vivo".
    nodo.textContent = '';
    nodo.setAttribute('aria-live', 'polite');
    const linea = document.createElement('span');
    linea.className = 'espera-linea';
    const orbe = document.createElement('span');
    orbe.className = 'espera-orbe agent-pulse';
    orbe.setAttribute('aria-hidden', 'true');   // decorativo: el texto ya narra
    const texto = document.createElement('span');
    texto.className = 'espera-texto';
    linea.appendChild(orbe);
    linea.appendChild(texto);
    nodo.appendChild(linea);
    const escribir = (t) => { texto.textContent = prefijo + t; };
    escribir(ESPERA_FASES[0].texto);
    const timers = ESPERA_FASES.slice(1)
      .map((f) => setTimeout(() => escribir(f.texto), f.ms));
    return { detener() { timers.forEach((t) => clearTimeout(t)); } };
  }

  /**
   * @param {string} rol
   * @param {string} mensaje
   * @param {{ destino: string, tokenAprobacion?: string, aprobado?: any, paradigma?: string, plan?: any, tokenPlan?: string }} opciones
   */
  async function enviarMensaje(rol, mensaje, { destino, tokenAprobacion, aprobado, paradigma, plan, tokenPlan }) {
    // §M-071 · `aprobado` es la solicitud que el doctor acaba de aceptar.
    // Se normaliza a objeto vacio para que el cuerpo del POST no reviente en el
    // turno normal, donde no hay nada aprobado.
    aprobado = aprobado || {};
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
          // §M-071 · qué fue exactamente lo que el doctor aprobó. Sin esto, el
          // reintento depende de que el modelo vuelva a pedir la MISMA tool con
          // los MISMOS argumentos; para una escritura clinica "casi siempre" no
          // alcanza. El token igual esta firmado sobre estos valores, asi que
          // mandarlos no autoriza nada extra: los hace explicitos.
          herramienta_aprobada: aprobado.tool || '',
          argumentos_aprobados: aprobado.args || null,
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
        const _burbuja = pintarBurbuja('eir', texto);
        pintarEnlaces(_burbuja, resultado.enlaces);
        // §M-085 · sobre la MISMA burbuja: la imagen pertenece a esa respuesta,
        // no es un mensaje aparte que el doctor tenga que relacionar.
        pintarArtefactos(_burbuja, resultado.artefactos);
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
        await enviarMensaje(rol, mensaje, {
          destino, tokenAprobacion: token, aprobado: resultado.aprobacion_pendiente,
        });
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
      // §M-086 · `shrink-0` NO es cosmético: sin él la guía no se puede leer.
      //
      // `#guia-contenido` es `flex flex-col` con `overflow-y-auto`, así que uno
      // espera que scrollee cuando el contenido no cabe. No lo hacía: estos
      // `<details>` son ítems flex y su `flex-shrink` por defecto es 1, así que
      // el navegador prefiere APLASTARLOS antes que desbordar el contenedor. Y
      // como cada tarjeta lleva `overflow-hidden` (para que el fondo del
      // `summary` respete la esquina redonda), la tarjeta aplastada recorta su
      // propio texto.
      //
      // Lo que el Soberano veía: la sección abierta cortada a media frase y las
      // de abajo convertidas en rebanadas de 3px.
      //
      // Con los ítems a su altura natural, el contenido total supera el alto del
      // panel y el `overflow-y-auto` que ya estaba ahí empieza a funcionar.
      det.className = 'shrink-0 border border-outline-variant rounded-xl overflow-hidden bg-surface-container-low';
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
        // M-084 - Desde el checkout no hay instalacion que actualizar: hay
        // fuente. Antes esto comparaba el 1.0.0 del repo privado contra el
        // 1.1.9 publicado y ofrecia "Descargar" — o sea, DEGRADAR al codigo
        // que se esta desarrollando. Se dice lo que pasa, en vez de callar:
        // el que corre desde fuente merece saber por que no hay banner.
        if (v.desde_fuente) {
          els.updateText.textContent = 'Estás corriendo desde el código fuente (v' +
                                       v.actual + '). No hay nada que actualizar.';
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
