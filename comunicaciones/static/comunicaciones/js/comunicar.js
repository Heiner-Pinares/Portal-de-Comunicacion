/* Pestaña «Comunicar»: matriz, grupos, medios, plantilla de WhatsApp, flyer y validación. */
(function () {
  'use strict';

  var MATRIZ = JSON.parse(document.getElementById('matriz-data').textContent);
  var DESTINOS_TEAMS = JSON.parse(document.getElementById('destinos-teams-data').textContent);
  var MAX_MB = 10;
  var MARCA_ENLACE = '[enlace al comunicado en la Landing Page]';

  var form = document.getElementById('form-comunicar');
  var $ = function (sel, raiz) { return (raiz || document).querySelector(sel); };
  var $$ = function (sel, raiz) { return Array.prototype.slice.call((raiz || document).querySelectorAll(sel)); };

  var tarjetasMedio = $$('.medio', form);
  var tarjetaTeams = $('.medio[data-codigo="TEAMS"]', form);
  var pasoWa = $('#paso-whatsapp');
  var textoWa = form.elements.mensaje_whatsapp;
  var burbuja = $('#wa-burbuja');
  var pendientesWa = $('#wa-pendientes');
  var panelPlantilla = $('#wa-plantilla');
  var selectPlantilla = $('#wa-plantilla-select');
  var btnUsar = $('#wa-usar');
  var ultimoTextoAuto = null;
  var panelIa = $('#wa-ia');
  var consultaIa = $('#wa-ia-consulta');
  var enviarIa = $('#wa-ia-enviar');
  var estadoIa = $('#wa-ia-estado');
  var resultadoIa = $('#wa-ia-resultado');
  var respuestaIa = $('#wa-ia-respuesta');
  var textoAntesIa = '';
  var iaOcupada = false;
  var filasDestinatario = $$('.destinatario-fila', form);
  var buscarDestinatario = $('#buscar-destinatario');
  var listaDestinatarios = $('#lista-destinatarios');
  var panelAdicionales = $('#destinatarios-adicionales');
  var contenidoAdicionales = $('#contenido-destinatarios-adicionales');
  var listaAdicionales = $('#lista-destinatarios-adicionales');
  var vacioAdicionales = $('#destinatarios-adicionales-vacio');
  var alternarAdicionales = $('#alternar-destinatarios');
  var panelCrearGrupo = $('#crear-grupo');
  var listaGrupos = $('#lista-grupos');
  var buscarMiembro = $('#buscar-miembro');

  function tipoId() { var r = $('input[name="tipo"]:checked', form); return r ? r.value : null; }
  function tipo() { var id = tipoId(); return id ? MATRIZ[id] : null; }
  function grupoRadio() { return $('input[name="grupo_destinatarios"]:checked', form); }
  function grupoId() { var r = grupoRadio(); return r ? r.value : ''; }
  function grupoNombre() {
    var r = grupoRadio();
    var nombre = r ? $('strong', r.closest('.grupo-destino')) : null;
    return nombre ? nombre.textContent.trim() : '';
  }
  function encabezadoGrupo() { return '📢 ' + (grupoNombre() || 'Equipo Facturación'); }
  function perteneceAlGrupo(fila) {
    return Boolean(grupoId()) && (fila.dataset.grupos || ',').indexOf(',' + grupoId() + ',') !== -1;
  }
  function waMarcado() {
    var t = tarjetasMedio.filter(function (x) { return x.dataset.codigo === 'WHATSAPP'; })[0];
    return Boolean(t && t.querySelector('input').checked);
  }
  function correoMarcado() {
    var t = tarjetasMedio.filter(function (x) { return x.dataset.codigo === 'CORREO'; })[0];
    return Boolean(t && t.querySelector('input').checked);
  }

  function rolDe(fila) {
    var marcado = $('input[type="radio"]:checked', fila);
    return marcado ? marcado.value : 'OMITIR';
  }

  function marcarRol(fila, rol) {
    var opcion = $('input[type="radio"][value="' + rol + '"]', fila);
    if (opcion && !opcion.disabled) opcion.checked = true;
  }

  function filtrarDestinatarios() {
    var termino = (buscarDestinatario ? buscarDestinatario.value : '').trim().toLowerCase();
    var visibles = 0;
    filasDestinatario.forEach(function (fila) {
      if (fila.dataset.principal === '1') {
        fila.hidden = false;
        return;
      }
      var seleccionada = rolDe(fila) !== 'OMITIR';
      var coincide = Boolean(termino) && fila.dataset.busqueda.indexOf(termino) !== -1;
      fila.hidden = !seleccionada && !coincide;
      if (!fila.hidden) visibles += 1;
    });
    if (vacioAdicionales) {
      vacioAdicionales.hidden = visibles > 0;
      vacioAdicionales.textContent = termino
        ? 'No se encontraron otros colaboradores con esa búsqueda.'
        : 'Busca a una persona para agregarla como «Para» o «CC».';
    }
  }

  function resumirDestinatarios() {
    var para = 0; var cc = 0; var principales = 0; var adicionales = 0;
    filasDestinatario.forEach(function (fila) {
      if (fila.dataset.principal === '1' && fila.dataset.correo === '1') principales += 1;
      if (rolDe(fila) === 'PARA') para += 1;
      if (rolDe(fila) === 'CC') cc += 1;
      if (fila.dataset.principal !== '1' && rolDe(fila) !== 'OMITIR') adicionales += 1;
    });
    var resumen = $('#resumen-destinatarios');
    if (resumen) {
      var predefinidos = principales + ' integrante' + (principales === 1 ? '' : 's') + ' del grupo';
      resumen.textContent = predefinidos
        + (adicionales ? ' · ' + adicionales + ' adicional' + (adicionales === 1 ? '' : 'es') : '')
        + ' · ' + para + ' directo' + (para === 1 ? '' : 's') + ' · ' + cc + ' en copia';
    }
    $('#destinatarios-correo').classList.toggle('destinatarios-correo--inactivo', !correoMarcado());
  }

  function reubicarDestinatarios() {
    var hayAdicionales = false;
    filasDestinatario.forEach(function (fila) {
      var principal = perteneceAlGrupo(fila);
      fila.dataset.principal = principal ? '1' : '0';
      fila.classList.toggle('destinatario-fila--adicional', !principal);
      if (principal) listaDestinatarios.appendChild(fila);
      else {
        listaAdicionales.appendChild(fila);
        hayAdicionales = true;
      }
    });
    panelAdicionales.hidden = !hayAdicionales;
    filtrarDestinatarios();
  }

  function aplicarGrupoDestinatarios(reiniciarOpcionales) {
    filasDestinatario.forEach(function (fila) {
      var principal = perteneceAlGrupo(fila);
      if (reiniciarOpcionales) {
        marcarRol(fila, principal && fila.dataset.correo === '1' ? 'PARA' : 'OMITIR');
      }
    });
    reubicarDestinatarios();
    resumirDestinatarios();
  }

  /* ---------- Matriz: medios permitidos ---------- */
  function aplicarTipo(conservar) {
    var t = tipo();
    var permitidos = t ? t.medios.map(String) : [];
    $('#titulo-medios').textContent = t ? 'Medios para «' + t.tema + '»' : 'Medios';
    $('#ayuda-medios').hidden = Boolean(t);

    tarjetasMedio.forEach(function (tarjeta) {
      if (tarjeta === tarjetaTeams) return;
      var check = tarjeta.querySelector('input');
      var ok = permitidos.indexOf(tarjeta.dataset.medio) !== -1;
      check.disabled = !ok;
      tarjeta.classList.toggle('medio--off', Boolean(t) && !ok);
      tarjeta.classList.toggle('medio--espera', !t);
      if (!ok) check.checked = false;
      else if (!conservar) check.checked = true;
    });

    aplicarGrupoDestinatarios(!conservar);
    prepararPlantillas();
    refrescar();
  }

  /* ---------- Plantillas de WhatsApp ---------- */
  function plantillaElegida() {
    var t = tipo();
    if (!t || !t.plantillas.length) return null;
    return t.plantillas[Number(selectPlantilla.value) || 0];
  }

  function conEncabezado(texto) {
    var lineas = texto.split('\n');
    var enc = encabezadoGrupo();
    if (/^📢/.test(lineas[0])) lineas[0] = enc;
    return lineas.join('\n');
  }

  function prepararPlantillas() {
    var t = tipo();
    var hay = Boolean(t && t.plantillas.length);
    panelPlantilla.hidden = !hay;
    selectPlantilla.innerHTML = '';
    if (!hay) return;
    t.plantillas.forEach(function (p, i) {
      var o = document.createElement('option');
      o.value = i; o.textContent = p.nombre;
      selectPlantilla.appendChild(o);
    });
    selectPlantilla.hidden = t.plantillas.length < 2;
    $('#wa-plantilla-texto').textContent = t.plantillas.length > 1
      ? 'Hay ' + t.plantillas.length + ' plantillas sugeridas para «' + t.tema + '». Elige la que corresponda.'
      : 'Hay una plantilla sugerida para «' + t.tema + '».';
    // Si el texto está vacío o es la plantilla anterior sin cambios, se reemplaza solo.
    if (!textoWa.value.trim() || textoWa.value === ultimoTextoAuto) usarPlantilla();
    actualizarBotonPlantilla();
  }

  function usarPlantilla() {
    var p = plantillaElegida();
    if (!p) return;
    textoWa.value = conEncabezado(p.texto);
    ultimoTextoAuto = textoWa.value;
    refrescarWa();
    actualizarBotonPlantilla();
  }

  function actualizarBotonPlantilla() {
    var vacio = !textoWa.value.trim();
    var esLaMisma = textoWa.value === ultimoTextoAuto;
    btnUsar.textContent = vacio ? 'Usar plantilla sugerida' : esLaMisma ? 'Plantilla aplicada' : 'Reemplazar por la plantilla';
    btnUsar.disabled = esLaMisma && !vacio;
  }

  btnUsar.addEventListener('click', usarPlantilla);
  selectPlantilla.addEventListener('change', usarPlantilla);
  textoWa.addEventListener('input', function () { refrescarWa(); actualizarBotonPlantilla(); });

  /* ---------- Sugerencia corporativa con IA ---------- */
  function contextoParaIa() {
    var t = tipo();
    return {
      tipo: t ? t.tema : '',
      audiencia: grupoNombre(),
      titulo: form.elements.titulo.value.trim(),
      subtitulo: form.elements.subtitulo.value.trim(),
      mensaje: form.elements.mensaje.value.trim(),
      whatsapp: textoWa.value.trim()
    };
  }

  function mostrarEstadoIa(texto, error) {
    if (!estadoIa) return;
    estadoIa.textContent = texto || '';
    estadoIa.classList.toggle('wa-ia__estado--error', Boolean(error));
  }

  function marcarIaOcupada(ocupada) {
    iaOcupada = ocupada;
    if (!panelIa) return;
    panelIa.classList.toggle('wa-ia--ocupada', ocupada);
    enviarIa.disabled = ocupada;
    consultaIa.disabled = ocupada;
    enviarIa.textContent = ocupada ? 'Consultando…' : 'Enviar a la IA';
  }

  async function solicitarSugerenciaIa() {
    var consulta = consultaIa.value.trim();
    if (!consulta || iaOcupada) {
      if (!consulta) mostrarEstadoIa('Escribe una indicación para la IA.', true);
      return;
    }
    marcarIaOcupada(true);
    mostrarEstadoIa('La IA está preparando una alternativa…', false);
    try {
      var csrf = $('input[name="csrfmiddlewaretoken"]', form).value;
      var response = await fetch(panelIa.dataset.url, {
        method: 'POST',
        credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf },
        body: JSON.stringify({ consulta: consulta, contexto: contextoParaIa() })
      });
      var data;
      try { data = await response.json(); }
      catch (e) { data = { success: false, error: 'El servidor devolvió una respuesta no válida.' }; }
      if (!response.ok || !data.success) throw new Error(data.error || 'No se pudo obtener la sugerencia.');
      textoAntesIa = textoWa.value;
      respuestaIa.textContent = data.respuesta;
      resultadoIa.hidden = false;
      mostrarEstadoIa('Sugerencia lista. Revísala antes de aplicarla.', false);
    } catch (error) {
      mostrarEstadoIa(error.message || 'No se pudo obtener la sugerencia.', true);
    } finally {
      marcarIaOcupada(false);
      consultaIa.focus();
    }
  }

  if (panelIa) {
    enviarIa.addEventListener('click', solicitarSugerenciaIa);
    consultaIa.addEventListener('keydown', function (event) {
      if (event.key === 'Enter') { event.preventDefault(); solicitarSugerenciaIa(); }
    });
    $$('.wa-ia__atajos button', panelIa).forEach(function (button) {
      button.addEventListener('click', function () { consultaIa.value = button.textContent; consultaIa.focus(); });
    });
    $('#wa-ia-usar').addEventListener('click', function () {
      if (!respuestaIa.textContent.trim()) return;
      textoWa.value = respuestaIa.textContent.trim();
      ultimoTextoAuto = null;
      refrescarWa();
      actualizarBotonPlantilla();
      mostrarEstadoIa('La sugerencia de IA se aplicó al mensaje editable.', false);
    });
    $('#wa-ia-restaurar').addEventListener('click', function () {
      if (textoAntesIa) {
        textoWa.value = textoAntesIa;
        ultimoTextoAuto = textoAntesIa;
        refrescarWa();
        actualizarBotonPlantilla();
        mostrarEstadoIa('Se restauró el texto que tenías antes de usar la IA.', false);
      } else usarPlantilla();
    });
    $('#wa-ia-copiar').addEventListener('click', async function (event) {
      var button = event.currentTarget;
      try {
        await navigator.clipboard.writeText(respuestaIa.textContent);
        button.textContent = 'Copiado';
      } catch (e) {
        button.textContent = 'No se pudo copiar';
      }
      setTimeout(function () { button.textContent = 'Copiar'; }, 1500);
    });
  }

  function escapar(s) {
    return s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
  }

  function refrescarWa() {
    var texto = textoWa.value.trim();
    if (!texto) {
      var titulo = form.elements.titulo.value.trim() || 'Título del comunicado';
      var msj = form.elements.mensaje.value.trim() || 'Mensaje del comunicado';
      texto = encabezadoGrupo() + '\n*' + titulo + '*\n\n' + msj + '\n\n🔗 ' + MARCA_ENLACE;
    }
    var html = escapar(texto.replace(MARCA_ENLACE, '🔗enlace🔗'))
      .replace(/\*([^*\n]+)\*/g, '<b>$1</b>')
      .replace(/\[([^\]\n]+)\]/g, '<mark>[$1]</mark>')
      .replace('🔗enlace🔗', '<u>enlace al comunicado</u>');
    burbuja.innerHTML = html;

    var faltan = (textoWa.value.replace(MARCA_ENLACE, '').match(/\[[^\]\n]+\]/g) || []).length;
    pendientesWa.hidden = !textoWa.value.trim();
    pendientesWa.classList.toggle('wa-pendientes--ok', faltan === 0);
    pendientesWa.textContent = faltan === 0 ? 'Listo: no quedan campos por completar'
      : 'Quedan ' + faltan + ' campo' + (faltan === 1 ? '' : 's') + ' entre corchetes por completar';
  }

  /* ---------- Resumen y visibilidad ---------- */
  function actualizarTeams() {
    if (!tarjetaTeams) return;
    var check = $('input', tarjetaTeams);
    var destino = DESTINOS_TEAMS[grupoId()];
    check.disabled = !tipoId() || !destino;
    if (check.disabled) check.checked = false;
    tarjetaTeams.classList.toggle('medio--off', check.disabled);
    $('#destino-teams').textContent = destino ? 'Publica en «' + destino + '» al lanzar.' : '';
    $('.medio__no', tarjetaTeams).textContent = !grupoId() ? 'Elige un grupo para ver su destino de Teams.'
      : !destino ? 'Este grupo no tiene un canal o chat de Teams configurado.'
      : 'Elige el tipo de comunicación para activar Teams.';
  }

  function refrescar() {
    actualizarTeams();
    tarjetasMedio.forEach(function (t) { t.classList.toggle('medio--marcado', t.querySelector('input').checked); });
    pasoWa.hidden = !waMarcado();
    var nombres = $$('input[name="medios"]:checked', form).map(function (c) { return c.dataset.largo; });
    var resumen = $('#resumen');
    var para = grupoNombre() || 'Sin grupo seleccionado';
    if (!tipoId()) resumen.textContent = 'Elige un tipo de comunicación';
    else if (!nombres.length) resumen.textContent = 'Marca al menos un medio';
    else resumen.innerHTML = 'Para: <strong>' + para + '</strong> · por: <strong>' + nombres.join(' · ') + '</strong>';
    refrescarWa();
    flyerObligatorio();
  }

  $$('input[name="tipo"]', form).forEach(function (r) {
    r.addEventListener('change', function () { aplicarTipo(false); limpiar('#paso-tipo'); });
  });
  function alCambiarGrupo() {
      if (tarjetaTeams) $('input', tarjetaTeams).checked = false;
      if (textoWa.value.trim()) {
        var nuevo = conEncabezado(textoWa.value);
        if (textoWa.value === ultimoTextoAuto) ultimoTextoAuto = nuevo;
        textoWa.value = nuevo;
      }
      aplicarGrupoDestinatarios(true);
      refrescar();
  }
  $$('input[name="grupo_destinatarios"]', form).forEach(function (r) { r.addEventListener('change', alCambiarGrupo); });

  /* ---------- Creación de grupos (solo administración) ---------- */
  if (panelCrearGrupo) {
    var nombreGrupo = $('#grupo-nombre');
    var estadoGrupo = $('#grupo-estado');
    var guardarGrupo = $('#guardar-grupo');
    var miembrosGrupo = $$('.crear-grupo__persona', panelCrearGrupo);
    $('#abrir-grupo').addEventListener('click', function () {
      panelCrearGrupo.hidden = false;
      nombreGrupo.focus();
    });
    $('#cerrar-grupo').addEventListener('click', function () { panelCrearGrupo.hidden = true; });
    buscarMiembro.addEventListener('input', function () {
      var termino = buscarMiembro.value.trim().toLowerCase();
      miembrosGrupo.forEach(function (fila) {
        fila.hidden = Boolean(termino) && fila.dataset.busqueda.indexOf(termino) === -1;
      });
    });
    guardarGrupo.addEventListener('click', async function () {
      var nombre = nombreGrupo.value.trim();
      var ids = $$('.crear-grupo__persona input:checked', panelCrearGrupo).map(function (c) { return c.value; });
      estadoGrupo.classList.remove('error');
      if (!nombre) { estadoGrupo.textContent = 'Escribe un nombre para el grupo.'; estadoGrupo.classList.add('error'); return; }
      if (!ids.length) { estadoGrupo.textContent = 'Selecciona al menos un colaborador.'; estadoGrupo.classList.add('error'); return; }
      guardarGrupo.disabled = true;
      guardarGrupo.textContent = 'Guardando…';
      try {
        var response = await fetch(panelCrearGrupo.dataset.url, {
          method: 'POST', credentials: 'same-origin',
          headers: { 'Content-Type': 'application/json', 'X-CSRFToken': $('input[name="csrfmiddlewaretoken"]', form).value },
          body: JSON.stringify({ nombre: nombre, miembros: ids })
        });
        var data = await response.json();
        if (!response.ok || !data.ok) throw new Error(data.error || 'No se pudo guardar el grupo.');
        var etiqueta = document.createElement('label');
        etiqueta.className = 'grupo-destino';
        var radio = document.createElement('input');
        radio.type = 'radio'; radio.name = 'grupo_destinatarios'; radio.value = String(data.grupo.id); radio.checked = true;
        var marca = document.createElement('span'); marca.className = 'grupo-destino__marca'; marca.setAttribute('aria-hidden', 'true');
        var contenido = document.createElement('span');
        var titulo = document.createElement('strong'); titulo.textContent = data.grupo.nombre;
        var detalle = document.createElement('small'); detalle.textContent = data.grupo.total + ' integrante' + (data.grupo.total === 1 ? '' : 's');
        contenido.appendChild(titulo); contenido.appendChild(detalle);
        etiqueta.appendChild(radio); etiqueta.appendChild(marca); etiqueta.appendChild(contenido);
        var vacio = $('#grupos-vacio'); if (vacio) vacio.remove();
        listaGrupos.appendChild(etiqueta);
        data.grupo.miembros.forEach(function (id) {
          var fila = $('.destinatario-fila input[name="destino_' + id + '"]', form);
          if (!fila) return;
          var contenedor = fila.closest('.destinatario-fila');
          contenedor.dataset.grupos = (contenedor.dataset.grupos || ',') + data.grupo.id + ',';
        });
        radio.addEventListener('change', alCambiarGrupo);
        alCambiarGrupo();
        nombreGrupo.value = ''; buscarMiembro.value = '';
        miembrosGrupo.forEach(function (fila) { fila.hidden = false; $('input', fila).checked = false; });
        estadoGrupo.textContent = 'Grupo guardado y seleccionado.';
        setTimeout(function () { panelCrearGrupo.hidden = true; estadoGrupo.textContent = ''; }, 900);
      } catch (error) {
        estadoGrupo.textContent = error.message || 'No se pudo guardar el grupo.';
        estadoGrupo.classList.add('error');
      } finally {
        guardarGrupo.disabled = false;
        guardarGrupo.textContent = 'Guardar grupo';
      }
    });
  }
  function flyerObligatorio() {
    var req = $('#flyer-req');
    if (req) req.textContent = $('.medio[data-codigo="LANDING"] input:checked', form)
      ? '(obligatorio para la Landing · PNG o JPG)' : '(opcional · PNG o JPG)';
  }
  $$('input[name="medios"]', form).forEach(function (c) {
    c.addEventListener('change', function () {
      refrescar();
      limpiar('#paso-medios');
      if (c.checked && waMarcado() && !textoWa.value.trim()) usarPlantilla();
    });
  });
  filasDestinatario.forEach(function (fila) {
    $$('input[type="radio"]', fila).forEach(function (r) {
      r.addEventListener('change', function () {
        filtrarDestinatarios();
        resumirDestinatarios();
      });
    });
  });
  if (buscarDestinatario) buscarDestinatario.addEventListener('input', filtrarDestinatarios);
  if (alternarAdicionales) {
    alternarAdicionales.addEventListener('click', function () {
      var abierto = alternarAdicionales.getAttribute('aria-expanded') === 'true';
      alternarAdicionales.setAttribute('aria-expanded', abierto ? 'false' : 'true');
      contenidoAdicionales.hidden = abierto;
      if (!abierto && buscarDestinatario) buscarDestinatario.focus();
    });
  }
  ['titulo', 'mensaje'].forEach(function (n) { form.elements[n].addEventListener('input', refrescarWa); });

  // Al volver del servidor con errores se respeta lo que ya estaba marcado.
  aplicarTipo($('input[name="medios"]:checked', form) !== null);
  if (textoWa.value.trim()) ultimoTextoAuto = null;
  actualizarBotonPlantilla();

  /* ---------- Flyer ---------- */
  var inputFlyer = $('#input-flyer');
  var zona = $('#zona-flyer');
  var preview = $('#preview-flyer');

  function verFlyer(conImagen) {
    preview.hidden = !conImagen;
    $('#texto-flyer').hidden = conImagen;
    $('#boton-flyer').hidden = conImagen;
    $('#quitar-flyer').hidden = !conImagen;
    zona.classList.toggle('flyer--con-imagen', conImagen);
  }

  function quitarFlyer() { inputFlyer.value = ''; preview.removeAttribute('src'); verFlyer(false); }

  inputFlyer.addEventListener('change', function () {
    var a = inputFlyer.files[0];
    limpiar('#paso-mensaje');
    if (!a) return quitarFlyer();
    if (!/^image\/(png|jpeg)$/.test(a.type) || !/\.(png|jpe?g)$/i.test(a.name)) { avisar(zona, 'El flyer debe ser PNG o JPG. Si usaste la plantilla, en PowerPoint ve a Archivo › Exportar y elige PNG o JPG.'); return quitarFlyer(); }
    if (a.size > MAX_MB * 1024 * 1024) { avisar(zona, 'El flyer no puede pasar de ' + MAX_MB + ' MB.'); return quitarFlyer(); }
    preview.src = URL.createObjectURL(a);
    verFlyer(true);
  });
  $('#quitar-flyer').addEventListener('click', function (e) { e.preventDefault(); quitarFlyer(); });
  ['dragenter', 'dragover'].forEach(function (ev) {
    zona.addEventListener(ev, function (e) { e.preventDefault(); zona.classList.add('flyer--arrastre'); });
  });
  ['dragleave', 'drop'].forEach(function (ev) {
    zona.addEventListener(ev, function () { zona.classList.remove('flyer--arrastre'); });
  });
  zona.addEventListener('drop', function (e) {
    e.preventDefault();
    if (e.dataTransfer.files.length) { inputFlyer.files = e.dataTransfer.files; inputFlyer.dispatchEvent(new Event('change')); }
  });

  var flyerTitulo = $('#flyer-con-titulo');
  flyerTitulo.addEventListener('click', function () {
    var p = new URLSearchParams();
    var chip = $('input[name="tipo"]:checked', form);
    // Sin subtítulo, el flyer lleva el tipo de comunicación
    var subtitulo = form.elements.subtitulo.value.trim() || (chip ? chip.nextElementSibling.textContent.trim() : '');
    var datos = {
      titulo: form.elements.titulo.value.trim(),
      subtitulo: subtitulo,
      cuerpo: form.elements.mensaje.value.trim(),
      frase: form.elements.frase_motivadora.value.trim()
    };
    Object.keys(datos).forEach(function (k) { if (datos[k]) p.set(k, datos[k]); });
    // Aunque falte todo, se pide la versión prellenada para que no salgan las palabras guía
    if (!p.toString()) p.set('prellenar', '1');
    flyerTitulo.href = flyerTitulo.dataset.base + '?' + p.toString();
  });

  $$('.color').forEach(function (b) {
    b.addEventListener('click', function () {
      var hex = b.dataset.hex;
      var listo = function () {
        var original = b.lastChild.textContent;
        b.classList.add('color--copiado'); b.lastChild.textContent = 'Copiado';
        setTimeout(function () { b.classList.remove('color--copiado'); b.lastChild.textContent = original; }, 1400);
      };
      if (navigator.clipboard) navigator.clipboard.writeText(hex).then(listo, listo); else listo();
    });
  });

  /* ---------- Recordar nombre y área en este navegador ---------- */
  var RECORDAR = { lanzado_por_nombre: 'gfac_nombre', area: 'gfac_area' };
  Object.keys(RECORDAR).forEach(function (n) {
    var campo = form.elements[n];
    try {
      var guardado = localStorage.getItem(RECORDAR[n]);
      if (guardado && !campo.value) campo.value = guardado;
    } catch (e) { /* sin almacenamiento disponible */ }
  });

  /* ---------- Validación ---------- */
  function avisar(despues, texto) {
    var p = document.createElement('p');
    p.className = 'error error--js';
    p.textContent = texto;
    despues.insertAdjacentElement('afterend', p);
  }
  function limpiar(sel) { $$(sel + ' .error--js').forEach(function (e) { e.remove(); }); }

  ['titulo', 'mensaje', 'area', 'lanzado_por_nombre'].forEach(function (n) {
    form.elements[n].addEventListener('input', function () {
      var s = form.elements[n].nextElementSibling;
      if (s && s.classList.contains('error--js')) s.remove();
    });
  });

  form.addEventListener('submit', function (e) {
    $$('.error--js', form).forEach(function (x) { x.remove(); });
    var problemas = [];
    if (!tipoId()) problemas.push([$$('#paso-tipo .chips').pop(), 'Elige el tipo de comunicación.']);
    if (!grupoId()) problemas.push([listaGrupos, 'Elige un grupo de destinatarios.']);
    if (!$('input[name="medios"]:checked', form)) problemas.push([$('#medios'), 'Elige al menos un medio.']);
    if (correoMarcado() && !$('.destinatario-fila input[value="PARA"]:checked', form))
      problemas.push([$('#lista-destinatarios'), 'Selecciona al menos una persona en «Para».']);
    if ($('.medio[data-codigo="LANDING"] input:checked', form) && !inputFlyer.files.length)
      problemas.push([zona, 'Para publicar en la Landing (SharePoint) sube el flyer en PNG o JPG.']);
    var textos = { titulo: 'Escribe un título.', mensaje: 'Escribe el mensaje.', area: 'Indica qué área comunica.',
      lanzado_por_nombre: 'Escribe tu nombre: queda como evidencia de quién lo lanzó.' };
    Object.keys(textos).forEach(function (n) {
      if (!form.elements[n].value.trim()) problemas.push([form.elements[n], textos[n]]);
    });
    if (problemas.length) {
      e.preventDefault();
      problemas.forEach(function (p) { avisar(p[0], p[1]); });
      problemas[0][0].scrollIntoView({ behavior: 'smooth', block: 'center' });
      return;
    }
    Object.keys(RECORDAR).forEach(function (n) {
      try { localStorage.setItem(RECORDAR[n], form.elements[n].value); } catch (err) { /* sin almacenamiento */ }
    });
    var btn = $('#btn-lanzar');
    btn.disabled = true;
    btn.textContent = 'Lanzando…';
  });
})();
