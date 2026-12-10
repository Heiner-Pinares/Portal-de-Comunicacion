# Sugerencias de WhatsApp con IA corporativa

El portal reutiliza el flujo **API - Asistente IA Corporativo** de Power Automate y AI Builder empleado por 4DX. La llamada sale exclusivamente desde Django. El navegador utiliza un endpoint interno autenticado y nunca recibe la URL firmada.

## Experiencia en el portal

En «Mensaje para WhatsApp» se mantienen dos alternativas separadas:

- **Plantilla habitual:** conserva las plantillas existentes de la matriz.
- **Sugerencia con IA:** permite escribir una indicación, recibir una alternativa y decidir si se aplica al mensaje editable.

La IA recibe el tipo, la audiencia, el título, el subtítulo, el mensaje principal y el texto actual de WhatsApp. Su respuesta no se aplica automáticamente: la persona debe pulsar «Usar esta sugerencia».

## Configuración en Windows

En la misma ventana administrativa usada para publicar el portal:

```powershell
Set-Item Env:AI_ASSISTANT_ENABLED "true"
Set-Item Env:POWER_AUTOMATE_URL "PEGA_AQUI_LA_URL_HTTPS_FIRMADA_DEL_FLUJO_4DX"
Set-Item Env:AI_REQUEST_TIMEOUT "90"
Set-Item Env:AI_MAX_INPUT_LENGTH "1000"
Set-Item Env:AI_MAX_CONTEXT_LENGTH "12000"
Set-Item Env:AI_MAX_RESPONSE_LENGTH "4000"
Set-Item Env:AI_RATE_LIMIT_REQUESTS "10"
Set-Item Env:AI_RATE_LIMIT_WINDOW "300"
Set-Item Env:AI_MAX_CONCURRENT_REQUESTS "2"
Set-Item Env:AI_DUPLICATE_CACHE_SECONDS "15"
Set-Item Env:AI_ASSISTANT_ALLOWED_GROUPS ""
```

Después ejecuta nuevamente `scripts\publicar_portal_windows.ps1` con los mismos parámetros de la publicación actual. El publicador mueve la URL a:

```text
C:\ProgramData\PortalComunicacionesGFAC\secrets\power_automate_url.txt
```

El archivo queda limitado a la cuenta del servicio, `SYSTEM` y administradores. La URL no se almacena en Git, HTML, JavaScript ni logs.

`AI_ASSISTANT_ALLOWED_GROUPS` vacío permite el uso a todos los usuarios autenticados. Para limitarlo, utiliza nombres exactos de grupos Django separados por comas.

## Seguridad y operación

- `POST /api/ia/whatsapp/` exige sesión autenticada y CSRF.
- El backend agrega las reglas de redacción y envía a Power Automate un único campo `pregunta`, igual que 4DX.
- La respuesta se inserta mediante `textContent`; no se interpreta HTML generado por la IA.
- Hay límites de longitud, frecuencia, concurrencia y deduplicación temporal.
- Los logs registran el identificador interno del usuario, latencia y errores técnicos; no registran consultas, respuestas ni la URL firmada.
- Una falla de IA no borra ni modifica la plantilla habitual y no impide lanzar la comunicación.

La persona que redacta debe revisar siempre el contenido antes de aplicarlo. No se deben incluir contraseñas, credenciales ni datos personales en la consulta.

## Desactivar

```powershell
Set-Item Env:AI_ASSISTANT_ENABLED "false"
```

Vuelve a publicar o actualiza la configuración protegida y reinicia el portal. La barra de IA desaparecerá y las plantillas habituales continuarán funcionando.

## Pruebas

Las pruebas no consumen el flujo real porque sustituyen la llamada externa:

```powershell
.\.venv\Scripts\python.exe manage.py test comunicaciones.test_ia_whatsapp
.\.venv\Scripts\python.exe manage.py test
```
