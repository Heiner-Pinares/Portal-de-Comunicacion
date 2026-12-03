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

Cada persona del Excel de puestos recibe una cuenta al importarlo:

* **Usuario:** `nombre.apellido`, con el primer nombre y el primer apellido sin tildes (`alessandra.lopez`). Si dos personas coinciden, la segunda lleva la inicial de su segundo apellido (`carlos.farfanc`). No distingue mayúsculas.
* **Contraseña:** su código C en mayúscula (`C28134`). Si alguien la olvida o se cambia, el Superusuario la restablece desde Usuarios.
* **Rol:** todas las personas son Usuario. El **Superusuario** es un perfil aparte, que no corresponde a ninguna persona; es el único que ve la pestaña «Usuarios» y la opción de subir la matriz. Se crea una sola vez con:

```bash
python manage.py crear_superusuario
```

El comando pide la contraseña dos veces (mínimo 8 caracteres) y crea el usuario `superusuario`. Si se vuelve a ejecutar, cambia su contraseña.

En la barra superior aparece el primer nombre y el primer apellido de quien inició sesión, con su puesto (Practicante, Analista, Especialista, Coordinador, Jefe o Gerente) tomado de su posición.

La pestaña **Usuarios** (solo Superusuario) lista nombre, correo y usuario, organización (posición, área, gerencia y dirección), jefatura, rol y estado, con búsqueda y filtro por rol. Desde ahí se crean, editan y eliminan usuarios, y se restablece la contraseña a su código C. Si la persona ya recibió comunicaciones, al eliminarla se desactiva para conservar la evidencia del histórico. La jefatura se asigna sola al importar (el jefe de su área; los jefes reportan al gerente) y se puede cambiar a mano.

Volver a importar el Excel actualiza los datos, pero no cambia usuarios, contraseñas ni jefaturas ya asignadas.

## Otros modos de acceso

`PORTAL_ACCESO=login` es el modo por defecto. Con `PORTAL_ACCESO=libre` se entra sin usuario ni contraseña, como en la etapa de prueba. Con `PORTAL_ACCESO=windows` la cuenta de red llega sola desde un servidor IIS (sección siguiente).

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

El mensaje incluye texto plano, HTML compatible con Outlook, `Date`, `Message-ID`, un código `COM-000001`, enlace basado en `PORTAL_PUBLIC_URL` y el flyer adjunto cuando existe. Se entrega ejecutando `sendmail -i` en el servidor corporativo mediante Paramiko. Solo se considera aceptado cuando sendmail devuelve código 0; esto no confirma la entrega final en Outlook.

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

Confirme con Infraestructura el remitente y la huella SHA256. No habilite `CORREO_ENABLED=True` hasta terminar una prueba controlada. El script de publicación se detiene si el correo está habilitado y falta el secreto o `known_hosts`:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File ".\scripts\publicar_portal_windows.ps1" -Port 8000
```

Waitress publica también el CSS, JavaScript y las imágenes mediante WhiteNoise. Si el portal aparece sin estilos después de actualizarlo, vuelva a ejecutar `\.venv\Scripts\pip.exe install -r requirements.txt`, reinicie el proceso y fuerce la recarga del navegador con `Ctrl+F5`.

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
* **Plantilla de flyer:** se descarga en PowerPoint en blanco o con el título, el mes y el cuerpo ya escritos. Es opcional, se puede subir ese flyer exportado como imagen o uno propio.
* **Colores sugeridos:** rojo #D52C21, azul #109ADA, amarillo #FECA00, rosado #FF67B9, negro y blanco. Un clic copia el código.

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

`PORTAL_ACCESO=login`, `DJANGO_SECRET_KEY`, `DJANGO_DEBUG=0`, `DJANGO_ALLOWED_HOSTS`, `CORREO_ENABLED`, `CORREO_SSH_HOST`, `CORREO_SSH_USER`, `CORREO_SSH_PASSWORD_FILE`, `CORREO_SSH_KNOWN_HOSTS`, `CORREO_REMITENTE_EMAIL`, `PORTAL_PUBLIC_URL`, `SHAREPOINT_MODO=graph`, `SHAREPOINT_SITE_URL`.

## Estructura

```
portal_gfac/                 configuración del proyecto
comunicaciones/
  models.py                  Medio, TipoComunicacion (matriz), DatosMatriz, PlantillaWhatsApp, Area,
                             Destinatario, Comunicacion, Envio, Recepcion
  servicios.py               envíos por medio, seguimiento, texto de WhatsApp y flyer prellenado
  importar.py                lectura del Excel oficial de la matriz
  middleware.py              acceso libre sin usuario ni contraseña
  views.py · urls.py         pantallas y descargas
  exportar.py                Excel del histórico, del detalle y de la matriz
  datos/plantillas_whatsapp.json
  management/commands/       cargar_matriz.py e importar_matriz.py
  templates/ · static/       HTML, CSS, JavaScript, plantilla del flyer
  tests.py                   pruebas del flujo completo
```
