# Portal de Comunicaciones GFAC

Portal web de la Gerencia de Facturación a Clientes para comunicar cambios, anuncios y proyectos desde un solo lugar. Cada comunicación queda registrada con su tipo, audiencia, medios, fecha, autor y quién la vio, lo que sirve como evidencia del requisito 7.4 de ISO 9001.

**Tecnología:** Django 5 (Python), HTML, CSS y JavaScript sin frameworks. Base de datos SQLite para el piloto.

## Cómo levantarlo

```bash
python -m venv .venv
.venv\Scripts\activate            # en Windows  (source .venv/bin/activate en Mac/Linux)
pip install -r requirements.txt
python manage.py migrate
python manage.py cargar_matriz --demo
python manage.py runserver
```

Luego se abre http://127.0.0.1:8000 y aparece la pantalla «Inicia sesión».

Sin `--demo` se carga solo la matriz y las plantillas de WhatsApp, sin personas ni comunicados de ejemplo.

## Matriz oficial (Excel)

La matriz no se edita a mano en el portal. Cuando se aprueba una nueva versión (una vez al año), el Superusuario la sube desde la pestaña «Matriz de comunicación» con «Subir nueva versión», y el portal toma sus temas, medios, versión y fecha. También se puede cargar por consola:

Si el Excel de la matriz (`GFAC-MAT-*.xlsx`) está en la carpeta del proyecto, `cargar_matriz` lo importa solo. Para importar una versión nueva:

```bash
python manage.py importar_matriz "GFAC-MAT-003 Matriz de Comunicación v2.xlsx"
```

Se leen el código, la versión, la fecha, los 22 temas con sus textos oficiales, la nota y la leyenda de los 9 medios. Cada tema se reconoce por palabras clave, así que la nueva versión actualiza las mismas filas sin duplicarlas y conserva el nombre corto que usa el portal y sus plantillas de WhatsApp. De los 9 medios, el portal usa 1 (WhatsApp), 4 (Correo) y 6 u 8 (Landing en SharePoint). El botón «Descargar matriz oficial» entrega el mismo Excel importado.

## Personas de la gerencia (Excel de puestos)

Si el Excel de puestos (`Puestos*.xlsx`) está en la carpeta del proyecto o en la de arriba, `cargar_matriz` lo importa solo. Para una versión nueva:

```bash
python manage.py importar_personas "..\Puestos Claro_Diciembre 2026.xlsx"
```

Se leen las columnas CC, Nombre, Unidad Organizativa y Posición (y Correo, si se agrega). Los nombres se pasan a mayúscula inicial, la unidad organizativa se vuelve el área y las posiciones que empiezan con «Gerente» o «Jefe» quedan como jefaturas, que reciben lo marcado «Solo jefaturas». Quien ya no figura en el Excel queda inactivo, sin borrar su histórico. El código CC sirve para reconocer la cuenta de red de cada persona cuando el portal está en modo `windows`.

El correo de cada persona se arma con su código: `C28134@claro.com.pe` (dominio en `PORTAL_DOMINIO_CORREO`). Si el Excel trae una columna «Correo», se usa esa.

## Reconocer a cada persona por la IP de su laptop

Cada laptop tiene IP fija, así que el portal reconoce a la persona por la IP desde la que entra y no le pregunta nada. La IP de cada persona se registra de tres formas:

1. En el Excel de puestos, con una columna «IP».
2. En «Administrar matriz y personas» > Destinatarios, en la columna IP (se edita desde la lista).
3. Sola: la primera vez que alguien con IP sin registrar abre un comunicado, elige su nombre de la lista y el portal guarda esa IP para esa persona.

Al pie de cada página se ve la IP del equipo y a nombre de quién está, lo que sirve para recoger las IP. Si el portal se publica detrás de un proxy, hay que poner `PORTAL_IP_DESDE_PROXY=1` para leer la IP real.

## Quién puede administrar

«Administrar matriz y personas» solo aparece y solo abre desde la IP registrada de las administradoras: Alessandra López (C28134) y Karina Pérez (C28171), definidas en `PORTAL_ADMIN_CODIGOS`. Su IP no se registra sola: se pone en el Excel o en la administración, para que nadie pueda hacerse pasar por ellas. Desde la misma máquina donde corre el portal (127.0.0.1) siempre se puede entrar, para la primera configuración.

Para probar desde otras laptops con tu PC como servidor:

```bash
set DJANGO_ALLOWED_HOSTS=*
python manage.py runserver 0.0.0.0:8000
```

y desde las otras laptops se entra a `http://<IP de tu laptop>:8000`. Puede que el firewall de Windows pida permiso para Python.

## Inicio de sesión y usuarios

En producción los colaboradores ingresan con su código corporativo (`C27826` o `E12345`) y su contraseña de Windows. El portal hace un bind NTLM directamente contra Active Directory. Actualmente usa LDAP 389 en modo `plano`, igual que 4DX, y mantiene disponibles LDAPS o StartTLS para cuando TI renueve los certificados. La contraseña vive únicamente durante esa petición: no se guarda en la base de datos, sesión o logs, no se copia como contraseña local y no vuelve al navegador.

La tabla local sigue siendo `auth.User`, enlazada uno a uno con `Destinatario`. Conserva nombre, código, correo, cargo, área, estado y rol para las autorizaciones y la trazabilidad. Al iniciar correctamente, el perfil se sincroniza desde AD y la contraseña local queda inutilizable. El rol `AD_DEFAULT_ROLE` (por defecto `Consulta`) utiliza un grupo estándar de Django y no concede acceso administrativo.

El **Superusuario** es un perfil local de contingencia, separado de las personas y el único que ve «Usuarios» y puede subir la matriz. Se crea con:

```bash
python manage.py crear_superusuario
```

El comando pide la contraseña dos veces (mínimo 8 caracteres) y crea `superusuario`. Cuando AD está habilitado, el backend local acepta únicamente cuentas superusuario; las contraseñas locales antiguas de colaboradores no autentican.

En la barra superior aparece el primer nombre y el primer apellido de quien inició sesión, con su puesto (Practicante, Analista, Especialista, Coordinador, Jefe o Gerente) tomado de su posición.

La pestaña **Usuarios** lista nombre, correo, código, organización, jefatura, rol y estado. Con AD habilitado no muestra ni restablece contraseñas: esas operaciones corresponden a TI. Si la persona ya recibió comunicaciones, al eliminarla se desactiva para conservar el histórico.

### Configuración LDAP/NTLM

Configure estas variables en la cuenta que ejecuta el portal:

```dotenv
PORTAL_ACCESO=login
DJANGO_SECURE_COOKIES=true
DJANGO_TRUST_X_FORWARDED_PROTO=true
AD_ENABLED=true
AD_HOST=claro.pe
AD_NETBIOS_DOMAIN=CLARO
AD_BASE_DN=dc=claro,dc=pe
AD_MODE=plano
AD_PORT=389
AD_CA_CERT_FILE=
AD_CONNECT_TIMEOUT=5
AD_RECEIVE_TIMEOUT=10
AD_USERNAME_REGEX=^[CE][0-9]{5}$
AD_ALLOWED_EMAIL_DOMAINS=claro.com.pe
AD_DEFAULT_ROLE=Consulta
AD_SYNC_PROFILE=true
AD_RATE_LIMIT_ATTEMPTS=5
AD_RATE_LIMIT_WINDOW_SECONDS=300
PORTAL_ADMIN_CODIGOS=C27826
```

Para una prueba en la ventana actual de PowerShell:

```powershell
$PortalHost = hostname
Set-Item -Path Env:PORTAL_ACCESO -Value "login"
Set-Item -Path Env:DJANGO_ALLOWED_HOSTS -Value ("localhost,127.0.0.1,{0}" -f $PortalHost)
Set-Item -Path Env:PORTAL_PUBLIC_URL -Value ("https://{0}" -f $PortalHost)
Set-Item -Path Env:DJANGO_SECURE_COOKIES -Value "true"
Set-Item -Path Env:DJANGO_TRUST_X_FORWARDED_PROTO -Value "true"
Set-Item -Path Env:AD_ENABLED -Value "true"
Set-Item -Path Env:AD_HOST -Value "claro.pe"
Set-Item -Path Env:AD_NETBIOS_DOMAIN -Value "CLARO"
Set-Item -Path Env:AD_BASE_DN -Value "dc=claro,dc=pe"
Set-Item -Path Env:AD_MODE -Value "plano"
Set-Item -Path Env:AD_PORT -Value "389"
Remove-Item -Path Env:AD_CA_CERT_FILE -ErrorAction SilentlyContinue
Set-Item -Path Env:AD_CONNECT_TIMEOUT -Value "5"
Set-Item -Path Env:AD_RECEIVE_TIMEOUT -Value "10"
Set-Item -Path Env:AD_USERNAME_REGEX -Value '^[CE][0-9]{5}$'
Set-Item -Path Env:AD_ALLOWED_EMAIL_DOMAINS -Value "claro.com.pe"
Set-Item -Path Env:AD_DEFAULT_ROLE -Value "Consulta"
Set-Item -Path Env:AD_SYNC_PROFILE -Value "true"
Set-Item -Path Env:AD_RATE_LIMIT_ATTEMPTS -Value "5"
Set-Item -Path Env:AD_RATE_LIMIT_WINDOW_SECONDS -Value "300"
Set-Item -Path Env:PORTAL_ADMIN_CODIGOS -Value "C27826"
```

Los códigos de `PORTAL_ADMIN_CODIGOS` administran usuarios, matriz y Django después de autenticarse correctamente contra AD. Conservan una contraseña local inutilizable; retirar un código de la variable revoca sus permisos en la siguiente petición.

`AD_MODE=plano` replica el mecanismo actualmente usado por 4DX: bind NTLM contra `claro.pe` por el puerto 389. El script permite publicarlo y muestra una advertencia porque ese tramo no usa TLS. También se aceptan `plain` y `ldap` como alias para facilitar la compatibilidad.

Cuando TI renueve los certificados, cambie a `AD_MODE=ldaps`, `AD_PORT=636` o a `AD_MODE=starttls`, `AD_PORT=389`. `AD_CA_CERT_FILE` puede quedar vacío si Python confía en la CA; de lo contrario indique la ruta absoluta al certificado CA en PEM. Nunca desactive la validación TLS para esos dos modos.

La publicación recomendada termina HTTPS en un proxy corporativo: LDAP protege o valida el tramo entre el portal y AD, pero no el tramo entre el navegador y Waitress. Para una excepción temporal en la red interna, el publicador permite HTTP únicamente con `-AllowInternalHttp` y muestra una advertencia explícita. No se debe exponer esa URL a Internet. La prueba `probar_ad` por consola puede ejecutarse antes de configurar el proxy porque no pasa por el navegador.

Instale la dependencia y pruebe una cuenta real; la contraseña se solicita oculta:

```powershell
.\.venv\Scripts\pip.exe install -r requirements.txt
.\.venv\Scripts\python.exe manage.py check
.\.venv\Scripts\python.exe manage.py probar_ad C27826
```

Al publicar con `AD_ENABLED=true`, el script ejecuta `preparar_autenticacion_ad`: cambia el nombre local de cada colaborador a su código, invalida sus contraseñas locales antiguas y conserva el superusuario de contingencia. No requiere migración de base de datos.

## Otros modos de acceso

`PORTAL_ACCESO=login` es el modo requerido para LDAP/NTLM. Con `PORTAL_ACCESO=libre` se entra sin credenciales y con `PORTAL_ACCESO=windows` IIS entrega automáticamente la cuenta de red; estos modos no usan el formulario LDAP.

## Acceso sin usuario ni contraseña (modo libre)

Mientras dure la prueba, `PORTAL_ACCESO_LIBRE=1` (valor por defecto) deja entrar a todos con un usuario interno del portal. Por eso el formulario pide «Tu nombre», que queda como evidencia de quién lanzó cada comunicación y el navegador recuerda para la próxima vez.

## Identificar a las personas por su cuenta de Windows

Con `PORTAL_ACCESO=windows` nadie escribe su nombre: el portal toma la cuenta con la que la persona ya inició sesión en su PC (por ejemplo `CLARO\alopez`). Si esa cuenta coincide con el inicio del correo de una persona cargada en la administración (`alopez@claro.com.pe`), se muestra su nombre completo. Las cuentas de `PORTAL_ADMINS` entran como administradoras.

Esto necesita que TI publique el portal en un servidor IIS de la red:

1. Instalar Python, el proyecto y `wfastcgi` en el servidor, y configurar el sitio con el controlador FastCGI de `wfastcgi` (este pasa la cuenta en `REMOTE_USER`).
2. En el sitio de IIS, en «Autenticación», habilitar **Autenticación de Windows** y deshabilitar **Autenticación anónima**.
3. Definir las variables `PORTAL_ACCESO=windows` y `PORTAL_ADMINS=cuenta1,cuenta2`.
4. Agregar la dirección del portal a la zona «Intranet local» de los navegadores (por directiva de grupo), para que no aparezca ninguna ventana de credenciales.

Con `runserver` en tu PC no llega ninguna cuenta, así que el portal sigue en modo libre y pide el nombre una vez.

No se usa la dirección IP para identificar a las personas: en la red corporativa cambia con el tiempo, se comparte por VPN o proxy y corresponde a un equipo, no a una persona.

## WhatsApp

El portal no abre WhatsApp, porque en la red corporativa puede estar bloqueado. Al lanzar, el botón «Copiar mensaje» copia el texto con el formato de WhatsApp (el título entre asteriscos para la negrita y los emojis de la plantilla). La persona lo pega en el grupo y pulsa «Ya lo envié al grupo», que deja el envío registrado con fecha y hora. El enlace del mensaje termina en `?o=wa`, así se sabe quién llegó desde WhatsApp.

## Correo corporativo seguro (SSH + sendmail)

En «¿Para quién es?» se muestran las personas activas cargadas en el portal, con su cargo, área y correo. Para cada una se elige **Para**, **CC** o **No enviar**. El navegador solo envía identificadores de personas: el servidor vuelve a consultar las direcciones en la base de datos, valida su formato, elimina duplicados y evita repetir en CC una dirección que ya está en Para.

El mensaje incluye texto plano, HTML compatible con Outlook, `Date`, `Message-ID`, un código `COM-000001` y enlace basado en `PORTAL_PUBLIC_URL`. Cuando hay flyer, aparece dentro del cuerpo del correo con un resumen breve debajo. Se entrega ejecutando `sendmail -i` en el servidor corporativo mediante Paramiko. Solo se considera aceptado cuando sendmail devuelve código 0; esto no confirma la entrega final en Outlook.

El correo queda desactivado inicialmente. En PowerShell como administrador, desde la carpeta del portal:

```powershell
.\.venv\Scripts\pip.exe install -r requirements.txt
whoami
# Si el portal se ejecutara con esta misma cuenta, omita -ServiceAccount:
powershell.exe -NoProfile -ExecutionPolicy Bypass -File ".\scripts\configurar_correo_windows.ps1"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File ".\scripts\preparar_identidad_correo_windows.ps1" -SshHost "172.19.30.62" -ExpectedFingerprint "SHA256:HUELLA_APROBADA_POR_INFRAESTRUCTURA"
```

Si el portal se ejecutará con otra cuenta, use exactamente el valor real entregado por `whoami` bajo esa cuenta, por ejemplo `-ServiceAccount "CLARO\C12345"`. `DOMINIO\CuentaServicio` es solo una descripción y no debe copiarse literalmente.

Configure las variables en el entorno de la cuenta que ejecuta el portal:

```dotenv
CORREO_ENABLED=False
CORREO_SSH_HOST=172.19.30.62
CORREO_SSH_PORT=22
CORREO_SSH_USER=usr_mds
CORREO_SSH_PASSWORD_FILE=secrets/correo_ssh_password.txt
CORREO_SSH_TIMEOUT=10
CORREO_SSH_KNOWN_HOSTS=secrets/correo_known_hosts
CORREO_REMITENTE_NOMBRE=Portal de Comunicaciones GFAC
CORREO_REMITENTE_EMAIL=portal-comunicaciones-gfac@claro.com.pe
PORTAL_PUBLIC_URL=https://portal-gfac.claro.pe
```

Confirme con Infraestructura el remitente y la huella SHA256. No habilite `CORREO_ENABLED=True` hasta terminar una prueba controlada. El script de publicación se detiene si el correo está habilitado y falta el secreto o `known_hosts`.

## Publicación permanente en Windows (puerto 8007)

El despliegue utiliza el WSGI real `portal_gfac.wsgi:application`, Waitress con 8 hilos y la tarea programada exclusiva `PortalComunicacionesGFAC-Inicio`. No utiliza `runserver` ni comparte carpetas, tareas o logs con otros portales.

Las rutas de ejecución son:

```text
C:\ProgramData\PortalComunicacionesGFAC\staticfiles
C:\ProgramData\PortalComunicacionesGFAC\logs
C:\ProgramData\PortalComunicacionesGFAC\config
C:\ProgramData\PortalComunicacionesGFAC\secrets
```

Antes de la primera publicación, abra PowerShell **como administrador**, ubíquese en el proyecto y confirme que 8007 está libre:

```powershell
Get-NetTCPConnection -LocalPort 8007 -State Listen -ErrorAction SilentlyContinue
```

Si no devuelve filas, publique usando la cuenta real que ejecutará la tarea. El script solicitará su contraseña de Windows de forma oculta y la entregará directamente al Programador de tareas:

```powershell
$ServiceAccount = whoami
$PublicUrl = "http://LIMDOCFACTV02:8007"

powershell.exe -NoProfile -ExecutionPolicy Bypass `
  -File ".\scripts\publicar_portal_windows.ps1" `
  -ServiceAccount $ServiceAccount `
  -PublicUrl $PublicUrl `
  -Port 8007 `
  -AllowInternalHttp
```

El publicador valida `.venv`, dependencias, SQLite, `manage.py check`, `check --deploy`, migraciones pendientes, permisos, `collectstatic`, correo, AD y disponibilidad del puerto antes de registrar la tarea. Autoriza en `ALLOWED_HOSTS` el hostname, el host de `PublicUrl` y las IPv4 activas del servidor, por lo que se puede acceder mediante `LIMDOCFACTV02` o `172.19.194.219`. También crea una regla de Firewall de dominio limitada a `LocalSubnet`; use `-SkipFirewallRule` solo si Infraestructura administra esa regla por otro medio.

Para HTTPS detrás de un proxy corporativo existente, use una URL `https://` y sustituya `-AllowInternalHttp` por `-BehindHttpsProxy`. El script no crea certificados ni simula HTTPS.

### Administración

Los únicos comandos admitidos son:

```powershell
.\scripts\portal.cmd start
.\scripts\portal.cmd stop
.\scripts\portal.cmd restart
.\scripts\portal.cmd status
.\scripts\portal.cmd logs
```

`status` muestra nombre y estado de la tarea, último inicio, último resultado, puerto 8007, estado del puerto, PID y ruta de logs. `stop` detiene la tarea y no se vuelve a levantar hasta recibir `start`. La tarea ignora ejecuciones simultáneas y, si Waitress cae inesperadamente, espera un minuto antes de reiniciarlo.

Cada ejecución genera un log distinto en `C:\ProgramData\PortalComunicacionesGFAC\logs`. Se conservan como máximo 50 archivos y se eliminan los que superen 30 días. `portal.cmd logs` muestra las últimas 150 líneas del más reciente.

### Actualización segura

```powershell
.\scripts\portal.cmd stop
git pull
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

powershell.exe -NoProfile -ExecutionPolicy Bypass `
  -File ".\scripts\publicar_portal_windows.ps1" `
  -ServiceAccount (whoami) `
  -PublicUrl "http://LIMDOCFACTV02:8007" `
  -Port 8007 `
  -AllowInternalHttp
```

Volver a ejecutar el publicador actualiza la tarea existente sin duplicarla. Si informa migraciones pendientes, ejecute primero `.\.venv\Scripts\python.exe manage.py migrate` y repita la publicación.

### Solución de problemas

- **Permisos:** ejecute el publicador como administrador con la misma cuenta de servicio. El script corrige exclusivamente los permisos del proyecto y de `C:\ProgramData\PortalComunicacionesGFAC`.
- **Puerto ocupado:** ejecute `Get-NetTCPConnection -LocalPort 8007 -State Listen` y revise `OwningProcess`. El script nunca detiene procesos de otros portales.
- **Tarea en `Ready`:** consulte `.\scripts\portal.cmd logs` y el campo `Ultimo resultado` de `.\scripts\portal.cmd status`. Una tarea detenida manualmente permanece en `Ready` hasta `start`.
- **Proceso caído:** revise el log más reciente. Task Scheduler reintenta después de un minuto, evitando ciclos agresivos.
- **Archivos sin estilos:** vuelva a ejecutar el publicador; este corre `collectstatic` en la carpeta exclusiva de ProgramData. Luego use `Ctrl+F5`.
- **HTTP interno:** funciona únicamente dentro de la red autorizada, pero no cifra las credenciales entre navegador y servidor. Solicite un proxy HTTPS corporativo para el uso definitivo.

La URL interna resultante es `http://LIMDOCFACTV02:8007`.

La trazabilidad usa el envío ya existente y registra `CORREO_INICIADO`, `CORREO_ACEPTADO`, `CORREO_FALLIDO` o `CORREO_INCIERTO`. Un resultado incierto no se reenvía automáticamente y un fallo no elimina la comunicación creada.

## Quién lo vio y quién revisó el flyer

Cada navegador recibe un identificador anónimo (cookie). Al abrir un comunicado se registra una vista por persona con: por dónde llegó (portal, correo o el enlace del mensaje de WhatsApp, que lleva `?o=wa`), cuántas veces lo abrió, la primera y la última vez, y si pulsó «Ver flyer completo». La primera vez el portal pide el nombre en un recuadro «¿Quién eres?» y lo recuerda en ese navegador; quien lanzó la comunicación no suma vistas. Todo esto aparece en el detalle de cada comunicación, en las tarjetas del histórico y en el Excel.

La lista «Destinatarios del correo» se llena con las personas activas cargadas en la administración. Con acceso libre, lo marcado «Solo jefaturas» lo ve cualquiera que entre al portal. Para el despliegue real se usa `PORTAL_ACCESO=login`; no se debe publicar en modo `libre`.

Para correr las pruebas: `python manage.py test comunicaciones`.

## Pantallas

| Pestaña | Qué hace |
|---|---|
| **Comunicar** | Cinco pasos: tipo, para quién, medios, mensaje y mensaje de WhatsApp. El tipo activa los medios de la matriz y sugiere la audiencia. |
| **Histórico** | Tarjetas o tabla con filtros por tipo, audiencia, área y mes. Aviso de urgentes arriba. Exportación a Excel. |
| **Detalle** | Quién la recibió y quién la vio, con recordatorio por correo a los pendientes y exportación a Excel. |
| **Matriz de comunicación** | La GFAC-MAT-003 en modo lectura, con filtro por categoría y descarga en Excel. |
| **Administrar** (`/admin`) | Edición de la matriz, las plantillas de WhatsApp, las áreas y las personas. Solo para administradores. |

## Apoyos para difundir

* **Plantillas de WhatsApp:** cada tipo que la matriz difunde por WhatsApp trae su texto sugerido, tomado del documento de plantillas. El encabezado cambia solo según la audiencia («📢 Equipo Facturación» o «📢 Jefaturas GFAC»). El portal cuenta los campos entre corchetes que faltan completar y reemplaza el enlace a la Landing al lanzar. Las plantillas se editan desde `/admin`.
* **Sugerencia con IA:** opcionalmente reutiliza el flujo corporativo de Power Automate/AI Builder de 4DX. La plantilla habitual permanece visible; una barra permite pedir una alternativa y aplicarla solo después de revisarla. La URL firmada se conserva únicamente en el servidor. Consulta [ASISTENTE_IA.md](ASISTENTE_IA.md).
* **Plantilla de flyer:** se descarga en PowerPoint en blanco o con el título, el mes y el cuerpo ya escritos. Es opcional, se puede subir ese flyer exportado como imagen o uno propio.
* **Colores sugeridos:** rojo #D52C21, azul #109ADA, amarillo #FECA00, rosado #FF67B9, negro y blanco. Un clic copia el código.

## Enviar a Microsoft Teams con Flujos de trabajo

En **Comunicar → Medios**, Microsoft Teams se puede elegir cuando el grupo tiene asignado un canal o chat. La tarjeta muestra el título, el mensaje y, si se adjuntó, una copia del flyer ajustada al tamaño de Teams. **Ver comunicado** abre el detalle con el flyer original.

1. En Teams, abre **Flujos de trabajo** desde el canal o chat de destino. Elige la plantilla que publica en un canal o chat cuando se recibe una solicitud de webhook. Selecciona el destino, usa **Cualquiera/Anyone** en el desencadenador para que el servidor se autentique con la URL firmada, guarda y copia la URL. Sigue la [guía de Microsoft](https://support.microsoft.com/en-gb/workflows/send-messages-in-teams-using-incoming-webhooks?nochrome=true).
2. En el panel de administración del portal, abre **Grupos de destinatarios** y selecciona el grupo. Su ID está en la dirección de edición, por ejemplo `/grupodestinatarios/12/change/` indica el ID `12`. Usa un canal o chat cuya audiencia corresponda a ese grupo.
3. En PowerShell como administrador, desde la carpeta del portal, ejecuta el siguiente comando con el ID real y el nombre visible del destino. Pega la URL únicamente en la solicitud oculta del script. Puedes repetirlo con otros grupos o con una nueva URL para el mismo grupo.

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File ".\scripts\configurar_teams_windows.ps1" -GrupoId 12 -Destino "GFAC / Comunicaciones"
```

4. Lanza un comunicado de prueba seleccionando **Microsoft Teams**. Si Power Automate acepta la solicitud, abre el canal o chat y comprueba que llegó la tarjeta. Al pulsar **Ya está publicado en Teams** en el portal, queda registrada la confirmación. Si el flujo aceptó la solicitud pero la tarjeta no apareció, revisa el historial de ejecuciones antes de repetir el envío.

Para actualizar una instalación existente, carga su configuración persistente de Windows antes de ejecutar `manage.py migrate` y `manage.py collectstatic --noinput`. Luego ejecuta `portal.cmd restart`.

### Enviar el flyer en su resolución original

Este modo publica el título, el mensaje y la imagen como una publicación de Teams con contenido alojado por Teams. El portal entrega los bytes originales del PNG o JPG de hasta **4 MB** y el cliente de Teams ajusta el tamaño de la vista al espacio disponible. Se usa un flujo separado para que puedas probarlo con un grupo de prueba.

1. En Power Automate crea un flujo con el desencadenador **Cuando se recibe una solicitud HTTP**. Para la integración por URL firmada, elige **Cualquiera** si la organización permite esa opción. Puedes usar este esquema del cuerpo:

   ```json
   {
     "type": "object",
     "required": ["body"],
     "properties": {
       "body": { "type": "object" },
       "hostedContents": { "type": "array" }
     }
   }
   ```

2. Agrega la acción **Enviar una solicitud HTTP de Microsoft Graph** del conector **Microsoft Teams**. Usa una conexión corporativa con permiso para publicar en el destino. Elige método **POST**, tipo de contenido **application/json** y, en **Cuerpo → Expresión**, escribe `string(triggerBody())`. En **URI** usa un destino fijo:

   - Para un canal, `https://graph.microsoft.com/v1.0/teams/{idEquipo}/channels/{idCanal}/messages`. Puedes obtener estos IDs con las acciones **Listar equipos unidos** y **Listar canales** del conector.
   - Para un chat, `https://graph.microsoft.com/v1.0/me/chats/{idChat}/messages`. Usa el ID de **Listar chats** de la misma conexión.

3. Guarda el flujo y copia la URL firmada del desencadenador. Configura el ID real del grupo en Windows y pega la URL cuando el script la pida:

   ```powershell
   powershell.exe -NoProfile -ExecutionPolicy Bypass -File ".\scripts\configurar_teams_windows.ps1" -GrupoId 12 -Destino "GFAC / Canal de pruebas" -Modo original
   ```

4. Lanza un comunicado de prueba con el flyer adjunto. Comprueba que la acción de Graph se complete en el historial de ejecuciones y que Teams muestre la imagen. La [documentación de Graph](https://learn.microsoft.com/en-us/graph/api/chatmessage-post?view=graph-rest-1.0#example-6-send-inline-images-along-with-the-message) describe el envío como imagen alojada en el mensaje.

## Biblioteca de SharePoint (landing)

**Sin configurar nada (modo manual):** al lanzar, la pantalla «Comunicación lanzada» muestra tres pasos para la landing: «Descargar archivo» (el flyer con el nombre `AAAA-MM-DD Tipo - Título`), «Abrir carpeta de SharePoint» (Soporte › 7.4 Comunicación › Divulgación del Portal de Comunicaciones, se cambia con `SHAREPOINT_CARPETA_URL`) y «Ya lo subí», que la marca como publicada.

**Automático (cuando la carpeta esté sincronizada con OneDrive en la PC del portal):**

1. En el sitio de SharePoint crea una biblioteca de documentos (por ejemplo «Comunicaciones GFAC»).
2. En la biblioteca pulsa **Sincronizar**. Aparece una carpeta en el Explorador de Windows.
3. Antes de `runserver`, indica esa carpeta (en la misma ventana de comandos):

```
set SHAREPOINT_CARPETA=C:\Users\aless\Claro\Gestión de Calidad Gerencia Facturación - Comunicaciones GFAC
python manage.py runserver
```

Cada comunicación con el medio Landing deja su flyer en esa carpeta con el nombre `AAAA-MM-DD Tipo - Título`. Si no tiene flyer, deja un acceso directo al comunicado (cuenta como vista desde la landing). El portal tiene que correr en la PC donde está sincronizada la carpeta.

## Qué está simulado en el piloto

| Medio | En el piloto | Para producción |
|---|---|---|
| Landing (SharePoint) | Manual: el portal prepara el archivo, se sube a la carpeta y se confirma con «Ya lo subí». Con `SHAREPOINT_CARPETA` se copia solo a la carpeta sincronizada con OneDrive | Microsoft Graph (`/sites/{id}/pages`, `promotionKind = newsPost`) cuando TI registre la app en Entra ID con permiso `Sites.ReadWrite.All` |
| Correo | Desactivado hasta preparar la identidad SSH y realizar una prueba controlada | HTML corporativo entregado por `sendmail` remoto mediante SSH con clave de host verificada |
| WhatsApp | Copia el mensaje con formato de WhatsApp; «Ya lo envié al grupo» lo registra | Igual: WhatsApp no permite publicar en grupos de forma automática |
| «Lo vio» | Se marca al abrir el comunicado en el portal o desde el enlace personal del correo | Igual. Con inicio de sesión de Microsoft 365 (por ejemplo `django-auth-adfs`) queda ligado a la cuenta corporativa |

## Variables de entorno (producción)

`PORTAL_ACCESO=login`, `DJANGO_SECRET_KEY`, `DJANGO_DEBUG=0`, `DJANGO_ALLOWED_HOSTS`, `DJANGO_SECURE_COOKIES`, `DJANGO_TRUST_X_FORWARDED_PROTO`, `AD_ENABLED`, `AD_HOST`, `AD_NETBIOS_DOMAIN`, `AD_BASE_DN`, `AD_MODE`, `AD_PORT`, `AD_CA_CERT_FILE`, `AD_CONNECT_TIMEOUT`, `AD_RECEIVE_TIMEOUT`, `AD_USERNAME_REGEX`, `AD_ALLOWED_EMAIL_DOMAINS`, `AD_DEFAULT_ROLE`, `AD_SYNC_PROFILE`, `AD_RATE_LIMIT_ATTEMPTS`, `AD_RATE_LIMIT_WINDOW_SECONDS`, `AI_ASSISTANT_ENABLED`, `POWER_AUTOMATE_URL`, `AI_REQUEST_TIMEOUT`, `AI_MAX_INPUT_LENGTH`, `AI_MAX_CONTEXT_LENGTH`, `AI_MAX_RESPONSE_LENGTH`, `AI_RATE_LIMIT_REQUESTS`, `AI_RATE_LIMIT_WINDOW`, `AI_MAX_CONCURRENT_REQUESTS`, `AI_DUPLICATE_CACHE_SECONDS`, `AI_ASSISTANT_ALLOWED_GROUPS`, `CORREO_ENABLED`, `CORREO_SSH_HOST`, `CORREO_SSH_USER`, `CORREO_SSH_PASSWORD_FILE`, `CORREO_SSH_KNOWN_HOSTS`, `CORREO_REMITENTE_EMAIL`, `PORTAL_PUBLIC_URL`, `SHAREPOINT_MODO`, `SHAREPOINT_SITE_URL`.

## Estructura

```
portal_gfac/                 configuración del proyecto
comunicaciones/
  models.py                  Medio, TipoComunicacion (matriz), DatosMatriz, PlantillaWhatsApp, Area,
                             Destinatario, Comunicacion, Envio, Recepcion
  servicios.py               envíos por medio, seguimiento, texto de WhatsApp y flyer prellenado
  ia_whatsapp.py             cliente seguro del flujo corporativo para sugerencias de WhatsApp
  vistas_ia.py               endpoint interno autenticado de la IA
  importar.py                lectura del Excel oficial de la matriz
  middleware.py              acceso libre sin usuario ni contraseña
  views.py · urls.py         pantallas y descargas
  exportar.py                Excel del histórico, del detalle y de la matriz
  datos/plantillas_whatsapp.json
  management/commands/       cargar_matriz.py e importar_matriz.py
  templates/ · static/       HTML, CSS, JavaScript, plantilla del flyer
  tests.py                   pruebas del flujo completo
```
