"""
Views (endpoints) de la API REST para la simulación de incendios forestales.

Endpoints expuestos:
    POST   /api/simulations/                → crea una simulación
    GET    /api/simulations/{id}/           → estado actual completo
    POST   /api/simulations/{id}/step/      → avanza N pasos
    PATCH  /api/simulations/{id}/           → modifica p y/o f en caliente
    DELETE /api/simulations/{id}/           → elimina la simulación
    GET    /api/weather/?city={ciudad}      → p/f sugeridos según tiempo actual

Todas las respuestas son JSON.
"""
from __future__ import annotations

import json

import numpy as np
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.decorators import api_view
from rest_framework.request import Request
from rest_framework.response import Response

from . import engine, weather
from .models import Simulation
from .serializers import (
    CreateSimulationSerializer,
    PatchSimulationSerializer,
    StepSerializer,
)


def _serialize_state(sim: Simulation) -> dict:
    """Serializa el estado completo de una simulación a un dict listo para JSON.

    Estructura devuelta:
        {
            "id":            UUID de la simulación,
            "size":          tamaño N de la cuadrícula,
            "p":             probabilidad de crecimiento actual,
            "f":             probabilidad de rayo actual,
            "steps":         pasos ejecutados desde la creación,
            "tree_density":  fracción de celdas con árbol,
            "grid":          lista 2D NxN con valores 0/1/2,
            "fire_histogram": dict {tamaño_de_incendio: número_de_ocurrencias},
        }
    """
    state = sim.to_state()
    return {
        "id": str(sim.id),
        "size": sim.size,
        "p": sim.p,
        "f": sim.f,
        "steps": sim.steps,
        "tree_density": state.tree_density,
        "grid": json.loads(sim.grid_json),
        "fire_histogram": engine.histogram(state.fire_sizes),
    }


@api_view(["POST"])
def simulations_collection(request: Request) -> Response:
    """POST /api/simulations/ — crea una nueva simulación.

    Descripción:
        Crea una nueva cuadrícula vacía de tamaño NxN y la persiste en BD
        con un UUID propio. La simulación arranca con steps=0 y el grid
        completamente a 0 (todas las celdas vacías).

    Body (JSON):
        size (int, 20–200): tamaño N de la cuadrícula.
        p    (float, 0–1):  probabilidad de crecimiento de árbol por paso.
        f    (float, 0–1):  probabilidad de rayo sobre un árbol aislado.

    Respuesta 201 (JSON):
        {
            "id":             uuid de la simulación recién creada,
            "size":           int (== el size enviado),
            "p":              float (== el p enviado),
            "f":              float (== el f enviado),
            "steps":          0,
            "tree_density":   0.0,
            "grid":           lista NxN de ceros,
            "fire_histogram": {}
        }

    Errores:
        400: si size, p o f están ausentes o fuera de rango.
    """
    serializer = CreateSimulationSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data

    grid = engine.new_grid(data["size"])
    state = engine.SimulationState(grid=grid, p=data["p"], f=data["f"])

    sim = Simulation(size=data["size"], p=data["p"], f=data["f"])
    sim.update_from_state(state)
    sim.save()

    return Response(_serialize_state(sim), status=status.HTTP_201_CREATED)


@api_view(["GET", "PATCH", "DELETE"])
def simulations_detail(request: Request, sim_id) -> Response:
    """Operaciones sobre una simulación concreta identificada por su UUID.

    GET /api/simulations/{id}/
        Descripción: devuelve el estado completo actual de la simulación.
        Parámetros: ninguno (el UUID va en la URL).
        Respuesta 200 (JSON):
            {
                "id":             uuid de la simulación,
                "size":           int, tamaño N de la cuadrícula,
                "p":              float, probabilidad de crecimiento actual,
                "f":              float, probabilidad de rayo actual,
                "steps":          int, pasos ejecutados desde la creación,
                "tree_density":   float, fracción de celdas con árbol,
                "grid":           lista NxN con valores 0/1/2,
                "fire_histogram": dict {tamaño: ocurrencias}
            }
        Errores: 404 si el UUID no existe.

    PATCH /api/simulations/{id}/
        Descripción: modifica p y/o f en caliente, sin reiniciar la simulación.
        Body (JSON): {"p": float (opcional, 0–1), "f": float (opcional, 0–1)}
                     Al menos uno de los dos campos debe estar presente.
        Respuesta 200: estado completo tras aplicar el cambio
                       (mismo formato que GET).
        Errores: 400 si no se envía ningún campo o están fuera de rango;
                 404 si el UUID no existe.

    DELETE /api/simulations/{id}/
        Descripción: elimina la simulación del servidor.
        Parámetros: ninguno.
        Respuesta 204: sin cuerpo.
        Errores: 404 si el UUID no existe.
    """
    sim = get_object_or_404(Simulation, pk=sim_id)

    if request.method == "GET":
        return Response(_serialize_state(sim))

    if request.method == "PATCH":
        serializer = PatchSimulationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        if "p" in serializer.validated_data:
            sim.p = serializer.validated_data["p"]
        if "f" in serializer.validated_data:
            sim.f = serializer.validated_data["f"]
        sim.save()
        return Response(_serialize_state(sim))

    # DELETE
    sim.delete()
    return Response(status=status.HTTP_204_NO_CONTENT)


@api_view(["POST"])
def simulations_step(request: Request, sim_id) -> Response:
    """POST /api/simulations/{id}/step/ — avanza N pasos de la simulación.

    Descripción:
        Aplica el motor del modelo Drossel–Schwabl `steps` veces sobre la
        cuadrícula. Acumula estadísticas (histograma de tamaños de incendio)
        y persiste el nuevo estado en BD. Es POST y no GET porque modifica
        el recurso en el servidor (ver PREGUNTAS.md, pregunta 1).

    Body (JSON):
        steps (int, opcional, 1–1000, por defecto 1):
            número de iteraciones a ejecutar en una sola llamada.

    Respuesta 200 (JSON):
        Estado completo tras avanzar (mismo formato que GET):
        {
            "id", "size", "p", "f", "steps", "tree_density",
            "grid", "fire_histogram"
        }

    Errores:
        400: si steps está fuera del rango [1, 1000].
        404: si el UUID no existe.
    """
    sim = get_object_or_404(Simulation, pk=sim_id)

    serializer = StepSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    n_steps = serializer.validated_data["steps"]

    state = sim.to_state()
    rng = np.random.default_rng()
    for _ in range(n_steps):
        engine.step(state, rng=rng)

    sim.update_from_state(state)
    sim.save()

    return Response(_serialize_state(sim))


@api_view(["GET"])
def weather_endpoint(request: Request) -> Response:
    """GET /api/weather/?city={ciudad}

    Consulta Open-Meteo desde el servidor y devuelve los valores de p y f
    sugeridos según el tiempo actual.

    Query params:
        city (str): nombre de ciudad (ej. "Madrid", "Sevilla").

    Respuesta 200:
        {
            "city":            nombre resuelto por geocoding,
            "temperature_c":   temperatura actual,
            "humidity_pct":    humedad relativa,
            "wind_kmh":        velocidad del viento,
            "p":               valor sugerido de p,
            "f":               valor sugerido de f,
        }
    Errores:
        400 si no se pasa city.
        502 si Open-Meteo falla o no encuentra la ciudad.
    """
    city = request.query_params.get("city", "").strip()
    if not city:
        return Response(
            {"detail": "El parámetro 'city' es obligatorio."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    try:
        w = weather.fetch_weather(city)
    except weather.WeatherError as e:
        return Response({"detail": str(e)}, status=status.HTTP_502_BAD_GATEWAY)

    p, f = weather.suggest_pf(w)
    return Response(
        {
            "city": w.city,
            "temperature_c": w.temperature_c,
            "humidity_pct": w.humidity_pct,
            "wind_kmh": w.wind_kmh,
            "p": p,
            "f": f,
        }
    )
