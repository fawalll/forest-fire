"""
Motor de simulación del modelo Drossel–Schwabl de incendios forestales.

Independiente de Django: solo depende de NumPy. Esto permite testearlo de
forma aislada y reutilizarlo en otros contextos.

Estados de cada celda:
    0 → vacía
    1 → árbol
    2 → en llamas

Reglas aplicadas en paralelo a todas las celdas en cada paso:
    - Vacía → árbol con probabilidad p
    - Árbol con vecino en llamas → en llamas
    - Árbol sin vecinos en llamas → en llamas con probabilidad f (rayo)
    - En llamas → vacía

Métrica de tamaño de incendio
-----------------------------
El tamaño de un incendio relevante para la ley de potencia es el número
total de árboles que arden hasta que el fuego se extingue. En el modelo
síncrono la propagación se hace celda a celda (un paso por anillo), pero
en el instante en el que cae un rayo ya sabemos qué cluster de árboles
acabará ardiendo: la componente conexa (4-conexo) del árbol golpeado.
Por eso, en el mismo paso en que cae un rayo registramos el tamaño del
cluster que va a arder. Las celdas se siguen pintando como BURNING en
pasos sucesivos para que el cliente vea la propagación visualmente.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field

import numpy as np

EMPTY = 0
TREE = 1
BURNING = 2


@dataclass
class SimulationState:
    """Estado completo de una simulación, serializable a JSON."""

    grid: np.ndarray
    p: float
    f: float
    steps: int = 0
    fire_sizes: Counter = field(default_factory=Counter)

    @property
    def size(self) -> int:
        return int(self.grid.shape[0])

    @property
    def tree_density(self) -> float:
        total = self.grid.size
        trees = int(np.sum(self.grid == TREE))
        return trees / total if total else 0.0


def new_grid(size: int) -> np.ndarray:
    """Crea una cuadrícula vacía de tamaño size x size."""
    if size < 20 or size > 200:
        raise ValueError("size debe estar entre 20 y 200")
    return np.zeros((size, size), dtype=np.int8)


def _neighbors_on_fire(grid: np.ndarray) -> np.ndarray:
    """Máscara booleana: True donde la celda tiene al menos un vecino (4-conexo)
    en estado BURNING. Implementación vectorizada con desplazamientos."""
    burning = (grid == BURNING)
    has_fire = np.zeros_like(burning, dtype=bool)
    has_fire[1:, :]  |= burning[:-1, :]
    has_fire[:-1, :] |= burning[1:, :]
    has_fire[:, 1:]  |= burning[:, :-1]
    has_fire[:, :-1] |= burning[:, 1:]
    return has_fire


def _bfs_tree_cluster(grid: np.ndarray, i: int, j: int, visited: np.ndarray) -> int:
    """Recorre la componente conexa de árboles que contiene a (i,j) marcando
    visited. Devuelve el tamaño del cluster. No modifica grid."""
    n, m = grid.shape
    if grid[i, j] != TREE or visited[i, j]:
        return 0
    stack = [(i, j)]
    visited[i, j] = True
    size = 0
    while stack:
        ci, cj = stack.pop()
        size += 1
        for di, dj in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            ni, nj = ci + di, cj + dj
            if 0 <= ni < n and 0 <= nj < m:
                if grid[ni, nj] == TREE and not visited[ni, nj]:
                    visited[ni, nj] = True
                    stack.append((ni, nj))
    return size


def step(state: SimulationState, rng: np.random.Generator | None = None) -> SimulationState:
    """Aplica una iteración del modelo Drossel–Schwabl al estado dado.

    Modifica state in-place (grid, steps, fire_sizes) y lo devuelve.
    """
    if rng is None:
        rng = np.random.default_rng()

    grid = state.grid
    p, f = state.p, state.f

    new = grid.copy()

    # 1) Toda celda BURNING pasa a EMPTY.
    new[grid == BURNING] = EMPTY

    # 2) Árboles con vecino en llamas se incendian.
    is_tree = (grid == TREE)
    has_fire_neighbor = _neighbors_on_fire(grid)
    spreading = is_tree & has_fire_neighbor
    new[spreading] = BURNING

    # 3) Árboles sin vecino en llamas se incendian por rayo con prob. f.
    lightning_candidates = is_tree & ~has_fire_neighbor
    lightning_strikes = lightning_candidates & (rng.random(grid.shape) < f)

    # 3.bis) En el momento del rayo registramos el tamaño del cluster que
    # acabará ardiendo (la componente conexa de árboles que toca el rayo).
    if lightning_strikes.any():
        already_counted = np.zeros_like(grid, dtype=bool)
        for i, j in np.argwhere(lightning_strikes):
            i, j = int(i), int(j)
            if already_counted[i, j]:
                continue  # otro rayo del mismo cluster ya lo contó este paso
            size = _bfs_tree_cluster(grid, i, j, already_counted)
            state.fire_sizes[size] += 1
        new[lightning_strikes] = BURNING

    # 4) Celdas vacías (en el grid antiguo) se vuelven árbol con probabilidad p.
    is_empty = (grid == EMPTY)
    growth = is_empty & (rng.random(grid.shape) < p)
    new[growth] = TREE

    state.grid = new
    state.steps += 1
    return state


def histogram(fire_sizes: Counter) -> dict[str, int]:
    """Convierte el Counter de tamaños de incendio a un dict con claves str
    (porque JSON solo admite claves de tipo string)."""
    return {str(k): int(v) for k, v in sorted(fire_sizes.items())}
