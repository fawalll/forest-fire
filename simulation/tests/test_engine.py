"""Tests del motor de simulación (puro, sin Django)."""
import numpy as np

from simulation import engine


def test_new_grid_dimensions():
    g = engine.new_grid(50)
    assert g.shape == (50, 50)
    assert g.dtype == np.int8
    assert (g == 0).all()


def test_new_grid_size_validation():
    import pytest
    with pytest.raises(ValueError):
        engine.new_grid(10)
    with pytest.raises(ValueError):
        engine.new_grid(500)


def test_burning_becomes_empty_next_step():
    g = engine.new_grid(20)
    g[5, 5] = engine.BURNING
    state = engine.SimulationState(grid=g, p=0.0, f=0.0)
    engine.step(state, rng=np.random.default_rng(0))
    assert state.grid[5, 5] == engine.EMPTY


def test_fire_spreads_to_tree_neighbor():
    g = engine.new_grid(20)
    g[5, 5] = engine.BURNING
    g[5, 6] = engine.TREE
    state = engine.SimulationState(grid=g, p=0.0, f=0.0)
    engine.step(state, rng=np.random.default_rng(0))
    assert state.grid[5, 6] == engine.BURNING


def test_step_counter_increments():
    state = engine.SimulationState(grid=engine.new_grid(20), p=0.01, f=0.0001)
    for _ in range(5):
        engine.step(state, rng=np.random.default_rng(42))
    assert state.steps == 5
