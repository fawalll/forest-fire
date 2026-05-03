"""Modelo de datos para almacenar simulaciones."""
import json
import uuid
from collections import Counter

import numpy as np
from django.db import models

from . import engine


class Simulation(models.Model):
    """Una simulación con estado persistido en la base de datos.

    La cuadrícula se serializa como JSON (una lista de listas de enteros)
    porque SQLite no tiene un tipo nativo para arrays. NumPy se usa solo
    en memoria para los cálculos del motor.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    size = models.IntegerField()
    p = models.FloatField()
    f = models.FloatField()
    steps = models.IntegerField(default=0)
    grid_json = models.TextField()
    fire_sizes_json = models.TextField(default="{}")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def to_state(self) -> engine.SimulationState:
        """Reconstruye el SimulationState del motor a partir de los campos del modelo."""
        grid = np.array(json.loads(self.grid_json), dtype=np.int8)
        fire_sizes = Counter({int(k): int(v) for k, v in json.loads(self.fire_sizes_json).items()})
        return engine.SimulationState(
            grid=grid,
            p=self.p,
            f=self.f,
            steps=self.steps,
            fire_sizes=fire_sizes,
        )

    def update_from_state(self, state: engine.SimulationState) -> None:
        """Vuelca un SimulationState del motor a los campos del modelo."""
        self.grid_json = json.dumps(state.grid.tolist())
        self.fire_sizes_json = json.dumps({str(k): int(v) for k, v in state.fire_sizes.items()})
        self.steps = state.steps
        self.p = state.p
        self.f = state.f

    def __str__(self) -> str:
        return f"Simulation {self.id} ({self.size}x{self.size}, step {self.steps})"
