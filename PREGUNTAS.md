# Preguntas de reflexión

## 1. ¿Por qué `POST /api/simulations/{id}/step/` y no `GET`?

He elegido `POST` porque avanzar la simulación **modifica el estado del recurso en el servidor**: cambia la cuadrícula, incrementa `steps`, actualiza `fire_sizes` y altera `tree_density`. Aunque desde fuera pueda parecer que el cliente "lee el siguiente estado", en realidad cada llamada produce una transición observable y no reversible del recurso.

La propiedad de `GET` que se violaría es la **idempotencia y la "safety"** definidas en RFC 9110:

- `GET` debe ser **safe**: no produce efectos secundarios en el servidor más allá de los inocuos (logging, caché). En mi implementación, en `simulation/views.py::simulations_step` cada llamada ejecuta `engine.step(state, rng=...)` y luego `sim.save()` — eso es un efecto secundario explícito y persistido en BD.
- `GET` debe ser **idempotente**: dos `GET` consecutivos a la misma URL deberían dejar el servidor en el mismo estado. En mi caso, dos llamadas seguidas a `/step/` con `{"steps": 1}` producen estados completamente distintos (paso N+1 vs paso N+2), porque cada llamada usa un `np.random.default_rng()` distinto y los procesos estocásticos del modelo (crecimiento con probabilidad `p`, rayos con `f`) generan transiciones diferentes.

Además, navegadores y proxies asumen que `GET` es cacheable. Si lo hiciera `GET`, un proxy intermedio podría devolver una respuesta cacheada del paso 5 cuando el cliente está pidiendo el paso 50, rompiendo la simulación silenciosamente. Con `POST` esa optimización está desactivada por defecto.

## 2. ¿Dónde debería vivir el estado de la simulación?

En este proyecto el estado vive en el servidor (modelo `Simulation` en `simulation/models.py`, persistido en SQLite como JSON). En la simulación de Veritasium vive en el navegador. **Las dos opciones son legítimas pero responden a casos de uso distintos**, y aquí explico por qué creo que el enunciado pide servidor y cuándo elegiría cliente.

**Por qué tiene sentido el servidor en este proyecto.** El enunciado lo enmarca como un **servicio web** con API REST y evalúa el RA7 ("desarrolla servicios web"). Si el estado viviera en el cliente:

- `PATCH /api/simulations/{id}/` no tendría sentido — no hay nada que parchear en el servidor.
- No habría forma de que dos clientes observasen la misma simulación, ni de retomarla desde otro dispositivo.
- El histograma acumulado se perdería al recargar la pestaña.
- No se podría auditar ni reproducir la ejecución desde otro proceso (un script, otro frontend móvil, etc.).

Tener el estado en el servidor también permite separar limpiamente la lógica del modelo (`engine.py`, sin Django) de la capa de transporte (`views.py`), que era requisito explícito.

**Cuándo preferiría el cliente.** Si el objetivo fuera puramente educativo o exploratorio, como el caso de Veritasium, el cliente es claramente mejor:

- Latencia cero: 60 fps son trivales en JS sobre Canvas, mientras que aquí cada paso paga un round-trip HTTP.
- Coste cero: con miles de visitantes simultáneos no se carga el servidor.
- Privacidad: no hay datos que persistir, todo vive en RAM del navegador.

**Coste real que asumo en mi diseño.** El round-trip HTTP por cada paso es el precio principal. Para grids de 80×80 con `p=0.01` lo veo aceptable porque ejecuto pasos a ~5 fps en modo automático (200 ms de intervalo en `index.html`), pero para grids cercanos a 200×200 o velocidades altas habría que mover la simulación al cliente o al menos hacer batching de pasos (lo cual ya soporto: `steps: 100` en una sola petición).

## 3. Efecto de `p` y `f` sobre el tamaño de los incendios

Ejecuté experimentos sobre grids de 128×128 con 500 pasos de calentamiento y 2000 pasos de medición (semilla 42 fija). Los datos:

**Experimento 1 — `f` fija (`1e-4`), `p` variable:**

| `p`   | `p/f` | nº incendios | tamaño medio | máximo |
|-------|-------|--------------|--------------|--------|
| 0.005 | 50    | 1199         | 81.85        | 946    |
| 0.01  | 100   | 1241         | 229.54       | 4463   |
| 0.02  | 200   | 1305         | 363.32       | 2951   |
| 0.05  | 500   | 1300         | 296.01       | 3615   |

**Conclusión:** al aumentar `p` con `f` constante, el tamaño medio de los incendios **crece marcadamente** (de 82 a 363, casi 4×). La razón es física: con más crecimiento, los árboles forman clusters conectados más grandes antes de que caiga un rayo. Cuando un rayo finalmente impacta, todo el cluster arde de golpe. A partir de `p ≈ 0.02` veo saturación (el tamaño deja de crecer y empieza a bajar) porque la densidad de árboles satura cerca del 0.4 y los clusters dejan de crecer indefinidamente — además, con `p` muy alto los árboles vuelven a crecer rápido tras un incendio, lo que reduce los tiempos de espera entre rayos efectivos.

**Experimento 2 — ratio `p/f = 100` constante, ambos escalados:**

| `p`   | `f`     | nº incendios | tamaño medio | máximo |
|-------|---------|--------------|--------------|--------|
| 0.005 | 0.00005 | 655          | 165.33       | 2460   |
| 0.01  | 0.0001  | 1241         | 229.54       | 4463   |
| 0.02  | 0.0002  | 2501         | 188.53       | 2977   |
| 0.05  | 0.0005  | 5928         | 148.31       | 2565   |

**Conclusión:** manteniendo el cociente `p/f` fijo, el tamaño medio **se mantiene en el mismo orden de magnitud** (entre 148 y 229, ~factor 1.5 de variación), mientras que el **número absoluto de incendios escala casi linealmente con `f`** (de 655 a 5928, ~9×, mientras `f` se multiplica por 10). Esto coincide con la propiedad clave del modelo Drossel–Schwabl: **es el cociente `p/f`, no los valores absolutos, lo que determina el régimen estadístico** y la forma de la distribución de tamaños. Si subimos ambos parámetros proporcionalmente, simplemente "aceleramos" el reloj de la simulación: los mismos eventos relativos suceden más a menudo, pero la "física" del sistema crítico no cambia.

## 4. Validación del parámetro `size`

Validé `size ∈ [20, 200]` en **dos sitios distintos**, por defensa en profundidad:

1. **En el serializer DRF** (`simulation/serializers.py::CreateSimulationSerializer`): `serializers.IntegerField(min_value=20, max_value=200)`. Es la frontera natural entre la entrada externa y mi dominio: cualquier `POST /api/simulations/` con `size=10` se rechaza con un 400 antes de llegar a la lógica de negocio.
2. **En el motor puro** (`simulation/engine.py::new_grid`): `if size < 20 or size > 200: raise ValueError(...)`. Esta segunda validación protege la lógica del modelo aunque la frontera HTTP se salte (por ejemplo si llamo al motor desde un script o un test).

**Por qué elegí estos dos lugares.** El serializer es donde el error se traduce naturalmente a un 400 con un mensaje legible para el cliente. El motor es donde el invariante "una grid Drossel–Schwabl tiene sentido para tamaños 20–200" pertenece conceptualmente: no quiero que `engine.new_grid(5)` sea legal nunca, ni siquiera dentro del propio Python.

**Alternativas que consideré y por qué las descarté como única defensa:**

- **Solo en el modelo Django** (`models.IntegerField` con `validators=[MinValueValidator(20), MaxValueValidator(200)]`): los validators del modelo solo se disparan si llamas explícitamente a `full_clean()`. No se disparan en `save()`. Habría perdido la validación a menos que la llamara a mano, y el error sería un `ValidationError` de Django, no un 400 limpio.
- **En la vista directamente** (`if request.data.get('size') not in range(20, 201): return Response(...)`): funciona pero es ad-hoc, no se reutiliza, no aporta el flujo estándar de errores de DRF, y mezcla la responsabilidad de "validar input" con la de "orquestar la operación".
- **Solo en el motor**: el cliente recibiría un 500 (excepción no controlada), mensaje feo, y se acoplarían las capas: la vista dependería de capturar `ValueError` desde `engine`.

La regla mental que apliqué: **valida en la frontera externa para dar feedback rápido y bonito, y mantén un invariante interno por si alguien (yo en seis meses) salta la frontera externa.**

## 5. `uv` y `pyproject.toml` frente a `pip freeze`

`requirements.txt` generado con `pip freeze` me da una **lista plana congelada** de todo lo que hay instalado en mi entorno. `pyproject.toml` con `uv` me da **dos cosas distintas separadas**: las dependencias **directas** (las que mi código importa: `django`, `djangorestframework`, `numpy`, `requests`) y las **transitivas** (las que esas dependencias necesitan: `asgiref`, `sqlparse`, `urllib3`, `certifi`...). En mi `pyproject.toml` solo aparecen las primeras.

**La diferencia práctica:**

- Si en el futuro borro `requests` de mi código y lo quito del `pyproject.toml`, `uv` también desinstala `urllib3`, `certifi`, etc. si nadie más las usa. Con `pip freeze` esas dependencias huérfanas se quedan en el `requirements.txt` para siempre, ensuciándolo.
- Si quiero subir la versión de Django, en `pyproject.toml` cambio una línea (`"django>=5.0"`) y `uv` recalcula el grafo. Con `pip freeze` tengo que ir a mano viendo qué transitivas siguen siendo compatibles.
- `pyproject.toml` es **estándar PEP 621** — funciona con `uv`, con `pip`, con `poetry`, con `hatch`. `requirements.txt` es una convención de `pip`, no un estándar.
- `uv` mantiene además un **lockfile** (`uv.lock`) que sí guarda las versiones exactas de toda la cadena, incluyendo hashes para reproducibilidad. Eso es lo equivalente a un `pip freeze`, pero generado automáticamente y desacoplado de la lista de dependencias declaradas. Es la separación clásica **manifest vs lockfile** que ya existe en `npm` (`package.json` + `package-lock.json`) o en `cargo` (`Cargo.toml` + `Cargo.lock`).

En este proyecto eso significa que cuando un compañero clona el repo y hace `uv sync`, obtiene exactamente las mismas versiones que tengo yo, **y** sabe leyendo `pyproject.toml` qué dependencias son realmente del proyecto y cuáles son artefactos del grafo. Con `pip freeze` ambas cosas estarían mezcladas.
