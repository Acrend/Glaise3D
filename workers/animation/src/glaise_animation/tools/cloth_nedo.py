"""CUDA cloth stepping for Blender meshes in metres. Only imported for NeDO jobs."""

import math
import os
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, "/opt/nedo")

import torch
import warp as wp
from cloth_body import world
from cloth_mesh import triangles_of
from nedo.collision.body import BodyContactQuery
from nedo.config import (
    Material,
    PhysicsConfig,
    SolverConfig,
    inference_weights,
    load_checkpoint,
    resolve_device,
)
from nedo.energy import StitchEnergy
from nedo.model import ModelBuilder
from nedo.nn.network import LearnedOptimizer
from nedo.solver.solver import Solver
from nedo.state import Control, State


def network():
    # WSL exposes only the versioned CUDA driver. Triton links its helper with -lcuda.
    linker = Path.cwd()
    (linker / "libcuda.so").write_text("INPUT ( libcuda.so.1 )")
    os.environ["LIBRARY_PATH"] = str(linker)
    wp.config.kernel_cache_dir = "/models/nedo/warp"
    weights = inference_weights(load_checkpoint(Path("/opt/nedo/checkpoints/2026-12-08.pt")))
    net = LearnedOptimizer(**weights["config"]["network"]).to(resolve_device()).eval()
    net.load_state_dict(weights["network"])
    return net


def faces(objects, *, closed=False):
    return torch.tensor(
        triangles_of(objects, closed=closed), dtype=torch.long, device=resolve_device()
    )


def coordinates(points):
    # Rotate Blender Z-up to NeDO Y-up, preserving winding.
    return torch.as_tensor(
        points[:, [0, 2, 1]] * [1, 1, -1], dtype=torch.float32, device=resolve_device()
    ).contiguous()


class LocalContacts(BodyContactQuery):
    """Keep transient folds of a skinned collider from pushing distant cloth."""

    def query(self, *args, **kwargs):
        kwargs["max_dist"] = 0.025
        return super().query(*args, **kwargs)

    def query_into(self, *args, **kwargs):
        kwargs["max_dist"] = 0.025
        return super().query_into(*args, **kwargs)


class Outfit:
    """One deformable mesh with disconnected garments and two-way cloth contacts."""

    def __init__(self, garments, surfaces, net, fps, guides):
        self.objects = [obj for obj, _, _ in garments]
        self.surfaces = surfaces
        self.steps = max(1, round(300 / fps))
        physics = PhysicsConfig(dt=1 / (fps * self.steps))
        masks = []
        density = []
        stiffness = []
        for obj, _, settings in garments:
            group = obj.vertex_groups["Pins"].index
            masks.append(
                np.array(
                    [
                        any(g.group == group and g.weight > 0.5 for g in v.groups)
                        for v in obj.data.vertices
                    ]
                )
            )
            density.append(0.1 + 0.2 * settings["weight"])
            stiffness.append(0.0002 + 0.0016 * settings["stiffness"])
        # A fitted sleeve or trouser leg must follow its limb during contact detection,
        # not just when exporting the morph targets. Leave loose panels unconstrained.
        self.pins = np.concatenate(masks)
        self.fitted = np.concatenate([guides[id(obj)] for obj in self.objects])
        self.splits = np.cumsum([len(mask) for mask in masks])[:-1]
        rest = coordinates(np.concatenate([world(obj) for obj in self.objects]))
        pinned = torch.as_tensor(self.pins, device=rest.device)
        material = Material()
        model = ModelBuilder(rest, faces(self.objects), pinned=pinned).build(material, physics)
        # Each hinge belongs to a single piece, just like each vertex.
        owners = np.repeat(np.arange(len(masks)), [len(mask) for mask in masks])
        piece = torch.as_tensor(owners, device=rest.device)
        hinge = piece[model.bending_indices[:, 0]]
        model.vertex_mass *= torch.tensor(density, device=rest.device)[piece] / material.density
        model.bending_weight *= (
            torch.tensor(stiffness, device=rest.device)[hinge] / material.edge_ke
        )
        volume_faces = faces(surfaces, closed=True)
        self.solver = Solver(
            model,
            net,
            volume_faces,
            body_query=LocalContacts(volume_faces),
            prescribe_pins=True,
            config=SolverConfig(dat=True, reuse_contacts=True),
        )
        if self.fitted.any():
            ids = torch.as_tensor(np.flatnonzero(self.fitted), device=rest.device)
            # Each fitted vertex has its own spring. Keep these weak enough for
            # gravity and inertia to move the fabric between the hard pins.
            self.solver.energy = StitchEnergy(
                self.solver.energy, ids.new_empty((0, 3)), rest.new_empty(0), 0.0, ids, 0.35
            )
        self.state = State(rest.clone(), torch.zeros_like(rest))
        self.previous = None
        self.dt = physics.dt

    @torch.no_grad()
    def advance(self, wind, translation):
        body = coordinates(np.concatenate([world(o) for o in self.surfaces]) - translation)
        skin = np.concatenate([world(obj) for obj in self.objects]) - translation
        pins = coordinates(skin[self.pins])
        fitted = coordinates(skin[self.fitted])
        if self.previous is not None:
            old_body, old_pins, old_fitted = self.previous
            controls = []
            previous = old_body
            for i in range(1, self.steps + 1):
                fraction = i / self.steps
                target = old_body.lerp(body, fraction)
                goals = old_fitted.lerp(fitted, fraction) if len(fitted) else None
                controls.append(Control(previous, target, old_pins.lerp(pins, fraction), goals))
                previous = target
            if wind is not None:
                # step_many keeps a separate CUDA graph state after its first batch.
                graph = self.solver.iteration_graph
                velocity = self.state.velocity
                if graph is not None and graph.is_resident(self.state, (None, None)):
                    velocity = graph.state.velocity
                velocity[:, 0] += (2 + 1.3 * math.sin(wind * math.tau / 48)) * self.steps * self.dt
            self.solver.step_many(self.state, controls, compute_last_energy=False)
        self.previous = body, pins, fitted
        points = self.state.positions.cpu().numpy()
        if not np.isfinite(points).all():
            raise ValueError("NeDO produced non-finite cloth positions")
        pieces = np.split(points[:, [0, 2, 1]] * [1, -1, 1] + translation, self.splits)
        return {id(obj): part for obj, part in zip(self.objects, pieces, strict=True)}
