# DevPilot

**Una capa de confianza para los agentes de IA que trabajan sobre tu código.**

*[English](README.md) · Español*

Los agentes de IA ya revisan pull requests, escriben código y publican comentarios. La pregunta difícil ya no es *¿puede un agente hacer esto?*, sino *¿debo dejar que toque mis repositorios, y cómo sabría si se ha equivocado?*

DevPilot responde con tres capacidades:

| | Qué pregunta responde | Cómo |
|---|---|---|
| **Observar** | ¿Qué hizo realmente el agente? | Cada ejecución es un registro inmutable: cada llamada al modelo, cada llamada a una herramienta con su entrada y su salida, tokens, tiempos y errores. Puedes seguirla en directo o auditarla después. |
| **Controlar** | ¿Qué va a llegar a mi repositorio? | El modelo nunca tiene permisos de escritura. Solo puede *proponer*. Una acción solo ocurre cuando una persona aprueba su contenido exacto. |
| **Demostrar** | ¿Es bueno este agente con *mi* código? | Evaluaciones reproducibles sobre tus propios repositorios, para elegir una versión del agente o un modelo con pruebas y no con una demo. |

> **Estado:** fase temprana y en desarrollo activo. Las tres capacidades funcionan de extremo a extremo en local. **Observar**: un agente de revisión de código se ejecuta sobre un proveedor con guion o sobre un modelo local real, con pull requests de ejemplo o reales leídos de GitHub. **Controlar**: una persona aprueba el texto exacto de la revisión antes de publicarla. **Demostrar**: una batería de evaluación puntúa a un revisor contra una hoja de respuestas. Consulta [Qué funciona hoy](#qué-funciona-hoy). DevPilot es un nombre provisional.

> **Demo pública:** [devpilot.custoprz.dev](https://devpilot.custoprz.dev). Solo pull requests de ejemplo: lanza una revisión con guion, apruébala, ejecuta una evaluación y abre las ejecuciones reales de `qwen3:8b` grabadas en una GPU local. No se publica nada en ningún sitio. Funciona en un plan gratuito, así que la primera visita tras un rato sin uso tarda alrededor de un minuto en despertar. Cómo está montada: [docs/deployment.md](docs/deployment.md).

---

## Por qué existe

Los bots de revisión generan comentarios, y las herramientas de observabilidad de LLM muestran trazas genéricas. Ninguna de las dos le dice a un desarrollador si un agente concreto es fiable con un código concreto, y ninguna separa *analizar* de *actuar*.

DevPilot se basa en tres reglas:

1. **El contenido del repositorio es información, nunca instrucciones.** El código, los comentarios y las descripciones de los PR no son de confianza. Llegan al modelo envueltos y marcados como tales. El modelo solo tiene herramientas de lectura sobre una instantánea fija: sin shell, sin red y sin sistema de ficheros.
2. **La salida del agente la comprueba el código, no otra IA.** La salida estructurada se valida contra un esquema. Cada hallazgo debe apuntar a una línea que el pull request haya cambiado de verdad; si no, se descarta y se registra el motivo. Los ficheros sensibles (por ejemplo `.env*`) se excluyen antes de que el modelo pueda leerlos.
3. **No se oculta ni se finge nada.** La interfaz muestra lo que se registró, no el razonamiento privado del modelo. Los datos de ejemplo y la salida con guion siempre se marcan como tales.

---

## Una ejecución, de principio a fin

![Inspector de ejecuciones: una revisión terminada con los hallazgos anclados en el diff](docs/images/run-inspector.png)

1. Eliges un pull request y un revisor: el **proveedor con guion** (instantáneo e idéntico cada vez) o un **modelo local** que se ejecuta en tu equipo con [Ollama](https://ollama.com).
2. La API crea la ejecución y su trabajo en **una sola transacción**, así que no puede existir uno sin el otro.
3. Un **worker** toma el trabajo de una cola en PostgreSQL, hace una instantánea del PR y ejecuta el bucle del agente, que tiene límites estrictos de llamadas al modelo y de tokens.
4. El agente explora el cambio con herramientas de lectura (`list_changed_files`, `get_file_diff`, `read_file`, `search_repo`) y termina llamando a `submit_review` con hallazgos estructurados.
5. Si el envío no cumple el esquema, los errores vuelven al modelo para que los corrija. Nunca se guarda una salida no válida.
6. Se comprueban el fichero y la línea de cada hallazgo contra el diff. Un hallazgo sobre una línea que no cambió se **descarta** y se muestra el motivo.
7. El **inspector de ejecuciones** sigue todo esto en directo mediante Server-Sent Events. Cada paso aparece en cuanto el worker lo registra, con su duración, sus tokens, su entrada y su salida.

![Lista de ejecuciones con el selector de revisor](docs/images/runs.png)

### Proveedor con guion y modelo local real

La primera captura muestra el **proveedor con guion**. Sus hallazgos se escribieron de antemano para ejercitar cada parte del proceso: tres hallazgos se mantienen y uno, sobre la línea 214, se descarta porque esa línea no está en ningún bloque modificado.

El mismo pull request revisado por **`qwen3:8b` en local** (RTX 5060, 8 GB):

![Inspector de ejecuciones: el mismo pull request revisado por un modelo local de 8B](docs/images/run-inspector-local.png)

El modelo listó los ficheros, leyó cada diff y envió un hallazgo válido: falta un test de la respuesta 429. Tardó 25 s con el modelo ya cargado, y unos 2,5 minutos en frío. **No detectó** ninguno de los dos fallos sembrados en el cambio: la clave del cliente se puede falsificar con `X-Forwarded-For`, y `incr` con `expire` no es atómico. Contado tal como ocurrió, esto muestra por qué importa la capacidad **Demostrar**: la calidad de revisión de un modelo hay que medirla sobre casos con respuesta conocida, no deducirla de una demo vistosa.

---

## Qué funciona hoy

| Área | Estado |
|---|---|
| Agente de revisión: bucle de herramientas acotado, herramientas de lectura, salida estructurada, autocorrección del esquema | Funciona |
| Validación determinista de cada `fichero:línea` contra los bloques del diff; exclusión de rutas sensibles | Funciona |
| Proveedores: `FakeProvider` con guion y modelo local con Ollama (`qwen3:8b` por defecto) | Funciona |
| Cola de trabajos en PostgreSQL: leases, latidos, reintentos con espera creciente, encolado idempotente, cancelación | Funciona |
| Máquina de estados de las ejecuciones con un registro de eventos inmutable y sin huecos | Funciona |
| Inspector en directo (SSE con reanudación), lista de ejecuciones, interfaz en inglés y español | Funciona |
| Inicio de sesión con GitHub; pull requests leídos con una GitHub App de tokens con alcance reducido; webhooks firmados; un workspace por usuario | Funciona contra una GitHub App real |
| **Controlar:** los hallazgos se convierten en una revisión propuesta; bandeja de aprobaciones; aprobación ligada al hash del contenido exacto, de un solo uso y con caducidad de 10 minutos; publicación efectivamente única | Construido y probado contra un GitHub simulado; falta la primera publicación en un pull request real |
| **Demostrar:** Eval Lab; una batería de pull requests de ejemplo con fallos sembrados y hoja de respuestas, puntuada por código (archivo y línea), cada caso es una ejecución inspeccionable, resultados comparables entre revisores y versiones del agente | Funciona: 3 casos, 5 fallos sembrados ([ADR-0012](docs/adr/0012-eval-lab.md)) |
| **Demostrar, siguiente paso:** correcciones históricas y etiquetas humanas como casos, coste por caso, puerta de regresión en CI | Diseñado |
| Anthropic como proveedor alojado, con presupuestos por ejecución y diarios | Diseñado, a la espera de definir un presupuesto |

Sin una GitHub App configurada, DevPilot funciona en **modo local**: sin inicio de sesión, y las revisiones usan los pull requests de ejemplo ficticios de [`fixtures/prs/`](fixtures/prs/), que la interfaz marca como ejemplos. Con una App, inicias sesión con GitHub y revisas pull requests de los repositorios donde la instalaste ([guía de configuración](docs/github-app.md)).

---

## Arquitectura

```mermaid
flowchart LR
    subgraph Navegador
        UI["Aplicación web<br/>React 19 · TypeScript · Vite"]
    end
    subgraph Servidor["Monolito modular (Python 3.13)"]
        API["API<br/>FastAPI · Pydantic"]
        W["Worker<br/>bucle del agente · validación"]
    end
    DB[("PostgreSQL 18<br/>ejecuciones · eventos · hallazgos · cola")]
    LLM["Proveedor de modelo<br/>con guion · Ollama (local)"]
    SRC["Origen de pull requests<br/>GitHub App · ejemplos"]

    UI -- "REST + SSE" --> API
    API -- "ejecución + trabajo en una transacción" --> DB
    W -- "tomar · latido · completar<br/>(FOR UPDATE SKIP LOCKED)" --> DB
    W -- "herramientas de lectura" --> SRC
    W -- "mensajes + herramientas" --> LLM
    API -- "registro de eventos" --> DB
```

- **Una base de datos, sin broker.** La cola de trabajos, el estado de las ejecuciones y el registro de eventos viven en PostgreSQL. La entrega es *al menos una vez*: los manejadores son idempotentes, y los resultados de una ejecución y su estado final se escriben en una sola transacción. ([ADR-0003](docs/adr/0003-postgres-job-queue.md))
- **Máquina de estados explícita.** Cada cambio de estado pasa por una única transición validada y optimista que escribe su evento en la misma transacción. Una cancelación y un inicio simultáneos no pueden corromper una ejecución.
- **Una capa de IA fina, sin framework.** Define tipos de mensajes y herramientas independientes del proveedor, los proveedores traducen desde y hacia ellos, y el bucle del agente ocupa unas 150 líneas fáciles de leer y de explicar. ([ADR-0005](docs/adr/0005-ai-layer.md), [ADR-0009](docs/adr/0009-local-models.md))
- **Acceso a GitHub con el mínimo privilegio.** Una GitHub App cuyos tokens de instalación se reducen en cada petición: solo lectura para las revisiones, y `pull_requests: write` solo para el ejecutor que publica una revisión aprobada. El token de GitHub del usuario se revoca justo después de iniciar sesión, y de las sesiones propias de DevPilot solo se guardan hashes. ([ADR-0010](docs/adr/0010-github-app-and-sign-in.md), [SECURITY.md](SECURITY.md))
- **Contratos tipados de extremo a extremo.** Los tipos de la API que usa la web se generan a partir del esquema OpenAPI del backend. La CI falla si se desincronizan.

Más detalle: [arquitectura del backend](docs/architecture/backend.md) · [todas las decisiones (ADR)](docs/adr/). La documentación técnica está en inglés.

---

## Tecnologías

| Capa | Elección |
|---|---|
| Backend | Python 3.13, FastAPI, Pydantic v2, SQLAlchemy 2 (async), Alembic, `uv` |
| Datos | PostgreSQL 18 (también como cola de trabajos) |
| IA | Interfaz de proveedores y bucle del agente propios; Ollama para modelos locales; Anthropic previsto |
| Frontend | React 19, TypeScript (estricto), Vite, TanStack Router y Query, react-intl (ICU) |
| Diseño | Sistema de diseño propio, "Proof", con variables CSS y CSS Modules ([DESIGN.md](DESIGN.md)) |
| Calidad | Ruff, mypy (estricto), pytest contra un Postgres real, tipos de API generados, GitHub Actions |

---

## Diseño

La interfaz usa un sistema de diseño propio, **Proof**, inspirado en una página corregida por un corrector de pruebas y no en un dashboard. Dos lápices tienen significado:

- **El azul de la máquina** marca solo lo que produjo el agente.
- **El rojo humano** marca solo decisiones humanas y consecuencias externas.

Los errores se muestran en tinta con un símbolo, nunca en rojo, para que el rojo signifique siempre *decides tú*. El código se muestra sin ligaduras, para que `<=` nunca se convierta en `≤` en una herramienta que revisa código. La interfaz cumple WCAG 2.2 AA: el contraste está medido, todas las pantallas funcionan con teclado y respeta la preferencia de movimiento reducido. Todas las reglas: [DESIGN.md](DESIGN.md).

---

## Ejecutarlo en local

Necesitas Python 3.13 con [uv](https://docs.astral.sh/uv/), Node 24 con pnpm y PostgreSQL 18. En Windows sin virtualización, un script ejecuta un Postgres portable dentro del proyecto; en otros sistemas, usa Docker Compose.

```powershell
./scripts/pg.ps1 up                 # o: docker compose -f infra/docker-compose.yml up db

cd apps/api
copy .env.example .env
uv sync
uv run alembic upgrade head
uv run uvicorn devpilot.main:create_app --factory --port 8000   # terminal 1
uv run devpilot-worker                                          # terminal 2

cd ../web
pnpm install
pnpm dev                                                        # terminal 3 → http://127.0.0.1:5173
```

**Opcional: un modelo local real y gratuito.** Instala [Ollama](https://ollama.com), ejecuta `ollama pull qwen3:8b` (unos 5 GB; si quieres los modelos en otro disco, define antes `OLLAMA_MODELS`) y deja `DEVPILOT_OLLAMA_MODEL=qwen3:8b` en `apps/api/.env`. Aparecerá *Modelo local* como revisor, y el selector te avisa si Ollama no está en marcha o si falta el modelo. El código nunca sale de tu equipo.

**Opcional: pull requests reales.** Ejecuta `uv run devpilot-github-app` desde `apps/api` para crear una GitHub App con un clic, o créala a mano: [docs/github-app.md](docs/github-app.md) (en inglés). Revisar solo necesita lectura; publicar una revisión aprobada necesita *Pull requests: Read and write*. Tu token de GitHub se usa una vez al iniciar sesión y se revoca; nunca se guarda.

Guía completa (en inglés): [docs/development.md](docs/development.md).

---

## Mapa del repositorio

```
apps/api/        API FastAPI, worker, agente, proveedores, migraciones, tests
apps/web/        aplicación React (inspector y lista de ejecuciones)
design/          tokens de diseño (la fuente de verdad de cada color, tamaño y animación)
docs/adr/        registros de decisiones de arquitectura
docs/            arquitectura, guía de desarrollo, discovery
fixtures/prs/    pull requests de ejemplo para desarrollo, tests y modo demo
demo/            ejecuciones reales del modelo local grabadas para la demo pública
Dockerfile       imagen de la demo pública (la despliega render.yaml)
scripts/         PostgreSQL portable para Windows
```

---

## Hoja de ruta

1. **Slice 1: ejecución local** (hecho): agente, cola, validación e inspector en directo, sobre PR de ejemplo.
2. **Slice 2: GitHub** (hecho): GitHub App con tokens de alcance reducido; inicio de sesión sin guardar tokens de GitHub; un workspace por usuario; webhooks firmados.
3. **Slice 3: Controlar** (construido): los hallazgos se convierten en una revisión propuesta, que se aprueba contra el hash de su contenido exacto y se publica una sola vez ([ADR-0011](docs/adr/0011-gate-approvals-and-publishing.md)).
4. **Slice 4: Demostrar** (construido): el Eval Lab puntúa a un revisor contra una hoja de respuestas, con código, y cada caso se puede inspeccionar ([ADR-0012](docs/adr/0012-eval-lab.md)). Primera medición: `qwen3:8b` encontró **0 de 5** fallos sembrados; el revisor de guion encuentra 2 de 5 por construcción.

Más adelante: DevPilot como servidor MCP de solo lectura, para que un agente en tu editor pueda preguntar "¿qué encontró la revisión de este PR?".

---

*Creado por Custodio Pérez como proyecto de portfolio de ingeniería de IA aplicada. Las decisiones que hay detrás están registradas en [docs/adr/](docs/adr/).*
