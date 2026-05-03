# Forest Fire — Simulación Drossel–Schwabl como servicio web

Proyecto individual del módulo **0613 — Desarrollo Web en Entorno Servidor** (UD4),
RAs RA7 (servicios web) y RA9 (aplicaciones web híbridas).

Implementa el modelo de incendios forestales de Drossel–Schwabl como un servicio
web con **API REST** (Django + DRF) y **cliente web** con visualización en Canvas
e integración con **Open-Meteo** para sugerir parámetros realistas.

## Arquitectura

```
forest-fire/
├── pyproject.toml           # gestionado con uv
├── manage.py
├── forest_fire/             # paquete del proyecto Django
│   ├── settings.py
│   ├── urls.py
│   └── wsgi.py
└── simulation/              # app Django principal
    ├── engine.py            # ★ lógica pura del modelo (sin Django)
    ├── weather.py           # ★ cliente Open-Meteo (servidor)
    ├── models.py            # modelo Simulation (persistencia)
    ├── serializers.py       # validación DRF
    ├── views.py             # endpoints REST
    ├── urls.py
    ├── tests/test_engine.py
    └── templates/index.html # cliente con Canvas
```

`engine.py` es **completamente independiente de Django**: solo depende de NumPy.
Esto permite testearlo aisladamente y reutilizarlo desde otros contextos.

## Instalación y arranque

```bash
# 1. Crear el entorno e instalar dependencias
uv sync

# 2. Aplicar migraciones (SQLite por defecto)
uv run python manage.py migrate

# 3. Arrancar el servidor de desarrollo
uv run python manage.py runserver
```

Abrir <http://localhost:8000/> para usar el cliente web.

### Tests

```bash
uv run pytest
```

## Endpoints

| Método | Ruta                              | Descripción                                |
|--------|-----------------------------------|--------------------------------------------|
| POST   | `/api/simulations/`               | Crea una simulación                        |
| GET    | `/api/simulations/{id}/`          | Devuelve el estado completo                |
| POST   | `/api/simulations/{id}/step/`     | Avanza N pasos (`steps`, opcional, def. 1) |
| PATCH  | `/api/simulations/{id}/`          | Modifica `p` y/o `f` en caliente           |
| DELETE | `/api/simulations/{id}/`          | Elimina la simulación                      |
| GET    | `/api/weather/?city={ciudad}`     | Devuelve `p` y `f` sugeridos según tiempo  |

### Ejemplos con `curl`

```bash
# Crear
curl -X POST http://localhost:8000/api/simulations/ \
  -H "Content-Type: application/json" \
  -d '{"size": 80, "p": 0.01, "f": 0.0001}'

# Avanzar 50 pasos
curl -X POST http://localhost:8000/api/simulations/<UUID>/step/ \
  -H "Content-Type: application/json" \
  -d '{"steps": 50}'

# Tiempo en Madrid
curl 'http://localhost:8000/api/weather/?city=Madrid'
```

### Formato de respuesta (GET y POST `/step/`)

```json
{
  "id": "uuid",
  "size": 80,
  "p": 0.01,
  "f": 0.0001,
  "steps": 50,
  "tree_density": 0.34,
  "grid": [[0, 1, 2, ...], ...],
  "fire_histogram": {"1": 12, "2": 5, "47": 1, ...}
}
```

## Cliente web

Servido por Django en `/`. Permite:

- Crear una simulación (tamaño, `p`, `f`).
- Visualizar la cuadrícula en `<canvas>` (verde=árbol, naranja=fuego, negro=vacío).
- Avanzar paso a paso, +10, o en modo automático.
- Consultar el tiempo real de una ciudad (vía `/api/weather/`) y aplicar
  los `p`/`f` sugeridos.
- Cambiar `p`/`f` en caliente y observar el cambio de régimen.
- Ver estadísticas: densidad de árboles, número de incendios, histograma
  de tamaños.

## Integración Open-Meteo

La llamada a Open-Meteo se hace **desde el servidor** (`simulation/weather.py`),
nunca desde el cliente. Lógica de sugerencia de `p` y `f`:

- Viento > 30 km/h → reduce `p` (los árboles caen).
- Humedad > 70% → aumenta `p` y `f`.
- Temperatura > 35 °C → aumenta `f`.

A partir de los valores base (`p₀ = 0.01`, `f₀ = 1e-4`), aplicamos
multiplicadores acotados. Ver `weather.suggest_pf()`.

## Reflexión

Las respuestas a las preguntas de reflexión están en `PREGUNTAS.md`.
