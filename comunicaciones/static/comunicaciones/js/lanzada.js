/* «Comunicación lanzada»: copia el mensaje con formato de WhatsApp y registra el envío. */
(function () {
  'use strict';

  var plano = document.getElementById('wa-plano');
  var burbuja = document.getElementById('wa-burbuja');
  var botonCopiar = document.getElementById('copiar-wa');
  var estado = document.getElementById('wa-estado');
  var form = document.getElementById('form-wa');

  // Vista previa: *texto* en negrita, como lo muestra WhatsApp
  if (burbuja) {
    burbuja.innerHTML = burbuja.innerHTML.replace(/\*([^*\n]+)\*/g, '<b>$1</b>');
  }

  // El portal puede estar en http dentro de la red: ahí el navegador no deja usar navigator.clipboard,
  // así que se usa el método clásico como respaldo.
  function copiar(texto) {
    if (navigator.clipboard && window.isSecureContext) {
      return navigator.clipboard.writeText(texto);
    }
    return new Promise(function (ok, error) {
      var area = document.createElement('textarea');
      area.value = texto;
      area.setAttribute('readonly', '');
      area.style.position = 'fixed';
      area.style.opacity = '0';
      document.body.appendChild(area);
      area.select();
      try { document.execCommand('copy') ? ok() : error(); } catch (e) { error(e); }
      document.body.removeChild(area);
    });
  }

  if (botonCopiar && plano) {
    botonCopiar.addEventListener('click', function () {
      copiar(plano.value).then(function () {
        botonCopiar.textContent = 'Copiado';
        estado.textContent = 'Listo. Pégalo en el grupo de WhatsApp y luego pulsa «Ya lo envié al grupo».';
        setTimeout(function () { botonCopiar.textContent = 'Copiar de nuevo'; }, 1800);
      }, function () {
        // Si el navegador no deja copiar, se selecciona el texto para copiarlo con Ctrl+C
        plano.hidden = false;
        plano.focus();
        plano.select();
        estado.textContent = 'Tu navegador no permitió copiar solo. El texto quedó seleccionado: usa Ctrl+C.';
      });
    });
  }

  if (form) {
    form.addEventListener('submit', function (e) {
      e.preventDefault();
      var boton = form.querySelector('button');
      boton.disabled = true;
      fetch(form.action, {
        method: 'POST', body: new FormData(form), credentials: 'same-origin',
        headers: { 'X-Requested-With': 'fetch' }
      })
        .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); })
        .then(function (d) {
          var item = document.getElementById('envio-whatsapp');
          item.className = 'envio envio--enviado';
          item.querySelector('.envio__icono').textContent = '✓';
          item.querySelector('.envio__detalle').textContent = 'Enviado · ' + d.fecha;
          if (botonCopiar) botonCopiar.remove();
          document.getElementById('texto-wa').remove();
        })
        .catch(function () { boton.disabled = false; boton.textContent = 'Reintentar'; });
    });
  }

  // SharePoint: «Ya lo subí» marca la landing como publicada
  var formSp = document.getElementById('form-sp');
  if (formSp) {
    formSp.addEventListener('submit', function (e) {
      e.preventDefault();
      var boton = formSp.querySelector('button');
      boton.disabled = true;
      fetch(formSp.action, {
        method: 'POST', body: new FormData(formSp), credentials: 'same-origin',
        headers: { 'X-Requested-With': 'fetch' }
      })
        .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); })
        .then(function (d) {
          var item = document.getElementById('envio-landing');
          item.className = 'envio envio--enviado';
          item.querySelector('.envio__icono').textContent = '✓';
          item.querySelector('.envio__detalle').textContent = 'Subido a SharePoint · ' + d.fecha;
          document.getElementById('pasos-sp').remove();
        })
        .catch(function () { boton.disabled = false; boton.textContent = 'Reintentar'; });
    });
  }
})();
