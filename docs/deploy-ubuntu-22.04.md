# Desplegar LibrIA en Ubuntu 22.04 con Docker

Configuración completa: `compose.server.yaml`. Es independiente de `compose.yaml`
y de `compose.prod.yaml` (este último contiene solo el frontend).

## Antes de comenzar

Necesitas acceso SSH con sudo y un dominio cuyo registro A apunte a la IP pública
del servidor. Si existe un registro AAAA, también debe apuntar a este servidor.
Permite TCP 80 y 443 en el firewall del proveedor; conserva el puerto SSH que
utilices. Caddy obtiene y renueva certificados automáticamente. Ningún puerto de
PostgreSQL, API o frontend se publica directamente.

Para libriaverse.cl se trasladará la base local existente. Sigue la sección de
restauración en lugar de crear una base nueva con seeds.

## Instalar Docker

En el servidor Ubuntu 22.04, instala desde el repositorio oficial. Si ya existe
Docker, comprueba primero `sudo docker version` y `sudo docker compose version`.
No desinstales paquetes de un servidor que ya aloja otros servicios sin revisarlos.

```bash
sudo apt-get update
sudo apt-get install -y ca-certificates curl git python3
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
sudo chmod a+r /etc/apt/keyrings/docker.asc
sudo tee /etc/apt/sources.list.d/docker.sources > /dev/null <<EOF
Types: deb
URIs: https://download.docker.com/linux/ubuntu
Suites: jammy
Components: stable
Architectures: $(dpkg --print-architecture)
Signed-By: /etc/apt/keyrings/docker.asc
EOF
sudo apt-get update
sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
sudo systemctl enable --now docker
sudo docker run --rm hello-world
```

Referencia: [instalación oficial en Ubuntu](https://docs.docker.com/engine/install/ubuntu/).

## Copiar el proyecto y configurar

Clona el repositorio en un directorio del usuario de despliegue o transfiere una
copia que incluya estos cambios. No copies `.venv`, `node_modules` ni los `.env`
de desarrollo. Desde la raíz del repositorio en Ubuntu:

```bash
python3 scripts/configure-server.py libros.tudominio.cl tu-correo@tudominio.cl
nano .env.server
```

Reemplaza dominio y correo por los reales. El generador crea JWT, contraseña
PostgreSQL y contraseña inicial del administrador aleatorios; no sobrescribe un
archivo existente. Conserva `.env.server` con permisos 600 y fuera de Git.

Revisa SMTP si usarás envío de correo. Google OAuth es opcional: configura su ID,
secreto y registra en Google la URL exacta
`https://TU_DOMINIO/api/auth/google/callback`. Google Books también es opcional.
Los flags del catálogo mantienen los valores de la plantilla; revisa cuáles
necesita tu instalación antes de habilitar funcionalidades.

Para limpiar duplicados mediante fusiones administrativas en producción, activa
`CATALOG_DISCOVERY_ENABLED`, `CATALOG_CANONICAL_ENABLED`,
`CATALOG_ADMIN_PREVIEW_ENABLED` y `CATALOG_ADMIN_MERGE_ENABLED`. Todos deben ser
`true`. Mantén `APP_ENV=production`. El servicio conserva la autorización de
administrador, simulación previa vigente, confirmación explícita, resolución de
conflictos, auditoría y bloqueo transaccional. Las fusiones vinculan identidades
canónicas y conservan los registros físicos históricos; no borran los libros
originales. Haz un respaldo reciente antes de comenzar la limpieza.

Gemini queda desactivado por defecto. Para activarlo, configura su clave, revisa
modelo, cuotas y presupuesto, y habilita el perfil `gemini` en Compose.
Para servicio gratuito en producción usa `GEMINI_FREE_SERVICE_ENABLED=true`,
`GEMINI_PAID_SERVICE_CONFIRMED=false`, `GEMINI_FREE_TEST_MODE=false` y
`GEMINI_WORKER_ENABLED=true`. La clave/proyecto debe tener cuota gratuita para el
modelo elegido; este flag no cambia la facturación ni las cuotas de Google.
Los límites de llamadas, tokens, reintentos y contabilidad estimada se conservan.
Para servicio pagado, confirma la facturación mediante
`GEMINI_PAID_SERVICE_CONFIRMED=true`. El flag antiguo `GEMINI_FREE_TEST_MODE`
sigue limitado a development/test.

## Construir, migrar y arrancar

Todos los comandos siguientes se ejecutan desde la raíz del proyecto. Define la
función de nuevo cada vez que abras una sesión SSH:

```bash
dc() { sudo docker compose --env-file .env.server -f compose.server.yaml "$@"; }
dc config --quiet
dc build
dc up -d --wait db
```

**Si trasladas la base actual**, primero genera el respaldo en Windows, desde
`apps/backend` (no imprime contraseñas):

```powershell
& .venv/Scripts/python.exe -m scripts.backup_database
```

Transfiere el `.dump` generado en `backups/` al directorio `backups/` del servidor
usando WinSCP/SFTP. El respaldo contiene datos privados; conserva permisos
restringidos. Para el corte definitivo detén las escrituras locales y genera un
respaldo final. Sobre la base Docker **vacía**, restaura antes de migrar:

```bash
dc exec -T db pg_restore -U libria -d libria --no-owner --no-acl --exit-on-error --single-transaction < backups/NOMBRE_DEL_RESPALDO.dump
dc run --rm migrate
dc up -d --wait
dc ps -a
```

No ejecutes el seed: se conservarán las cuentas, contraseñas y datos existentes.
Usarás las credenciales actuales, no la contraseña de bootstrap generada. Con un
JWT nuevo puede ser necesario volver a iniciar sesión. Si usas portadas demo,
transfiere también `apps/backend/var/demo-covers/` al volumen `backend_var` antes
de abrir el sitio. Para copiar una carpeta transferida al servidor:

```bash
dc run --rm -v "$PWD/apps/backend/var/demo-covers:/source:ro" migrate python -c "import shutil; shutil.copytree('/source', '/app/var/demo-covers', dirs_exist_ok=True)"
```

**Solo para una instalación vacía sin datos que trasladar**, continúa con:

```bash
dc run --rm migrate
# Solo en la primera instalación: crea el administrador sin libros ficticios.
dc run --rm migrate python -m scripts.seed_default_admin --account-only
dc up -d --wait
dc ps -a
```

La cuenta inicial es `demo.admin@example.com`; su contraseña está en
`LIBRIA_DEMO_ADMIN_PASSWORD` de `.env.server`. Trátala como una cuenta real de
administración y cambia sus credenciales desde la aplicación. No ejecutes seeds
de demostración en una base con datos reales. No repitas el seed durante las
actualizaciones: puede actualizar credenciales de la cuenta inicial.

El servicio `schema-check` debe terminar con código 0; API y scheduler esperan
que la base esté migrada. `migrate` es una tarea manual, no un servicio permanente.
Los contenedores activos se reinician al reiniciar el servidor.

```bash
curl -fsS https://TU_DOMINIO/health
# Prueba la API dentro de su contenedor, independiente del health de Nginx:
dc exec -T api python -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8000/health').read().decode())"
dc logs --tail=100 caddy api scheduler
```

Comprueba en el navegador registro, login, renovación de sesión, catálogo y carga
de una imagen. `/health` público comprueba el frontend; no sustituye la prueba de
API y base. La obtención del certificado depende de DNS y acceso público a 80/443.
Consulta [los requisitos de HTTPS automático de Caddy](https://caddyserver.com/docs/automatic-https).

Para iniciar el worker, una vez configurado:

```bash
dc --profile gemini up -d --wait
```

La configuración de producción se administra en `.env.server`; los cambios del
editor de entorno dentro de la aplicación no actualizan este archivo. Tras editarlo,
recrea los procesos con `dc up -d` y, si está activo, incluye `--profile gemini`
antes de `up`. Un simple `restart` no recarga las variables de Compose.

## Respaldo y actualización

Antes de actualizar, pausa escrituras y haz un respaldo de PostgreSQL. Guarda
también `.env.server` de forma segura y copia los respaldos fuera del servidor.

```bash
mkdir -p backups
chmod 700 backups
dc stop caddy api scheduler
# Si está activo:
# dc --profile gemini stop gemini-worker
backup="backups/libria-$(date -u +%Y%m%dT%H%M%SZ).dump"
(umask 077; dc exec -T db pg_dump -U libria -d libria -Fc > "$backup")
dc exec -T db pg_restore --list < "$backup" > /dev/null
```

PostgreSQL conserva los datos de la aplicación. El volumen `backend_var` conserva
archivos auxiliares, incluidas portadas demo; respáldalo también si los utilizas.
Los volúmenes de Caddy conservan sus certificados. Un listado válido del dump no
reemplaza una prueba periódica de restauración en una base separada.

Con el respaldo comprobado, actualiza el código al commit elegido y ejecuta:

```bash
dc build
dc run --rm migrate
dc up -d --wait --force-recreate
# Si corresponde, usa en su lugar:
# dc --profile gemini up -d --wait --force-recreate
dc ps -a
```

Si falla una migración, conserva la aplicación detenida y revisa los logs antes
de continuar. Volver al código anterior no revierte una migración de base de
datos. No uses `down -v`: elimina los volúmenes persistentes.
