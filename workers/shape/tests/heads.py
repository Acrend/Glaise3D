"""A synthetic head for the tests of the head topology study, and drawings made over it.

The head is a ball on a neck on a body, turned on a lathe: the head cut finds its neck. The
drawings stand for those of the image model: a grid of latitudes and longitudes of the ball drawn
over its grey renders, where the camera sees it, and ellipses where ring windows are placed.
"""

from __future__ import annotations

import io
import math

import numpy as np
from PIL import Image, ImageDraw

from glaise_shape import glb

# The ball of the head: its centre and radius. The model is 1 high, its axis on Y.
CENTRE = np.array([0.0, 0.92, 0.0])
RADIUS = 0.075
NECK = 0.035
SEGMENTS = 64


def profile() -> list[tuple[float, float]]:
    """(height, radius) from the feet to the top of the head."""
    body = [(0.0, 0.12), (0.70, 0.12), (0.76, 0.11), (0.80, NECK)]
    # The ball from where it is as wide as the neck up to its top.
    start = -math.acos(NECK / RADIUS)
    ball = [
        (CENTRE[1] + RADIUS * math.sin(angle), RADIUS * math.cos(angle))
        for angle in np.linspace(start, math.pi / 2, 60)[:-1]
    ]
    return [*body, *ball, (CENTRE[1] + RADIUS, 0.0)]


def lathe(points: list[tuple[float, float]], segments: int = SEGMENTS):
    """Rings at each height of `points` joined by triangles facing outwards, and a pole on top."""
    positions, triangles = [], []
    rings = points[:-1]
    for y, r in rings:
        for k in range(segments):
            angle = 2 * math.pi * k / segments
            positions.append((r * math.cos(angle), y, r * math.sin(angle)))
    for ring in range(len(rings) - 1):
        for k in range(segments):
            a, b = ring * segments + k, ring * segments + (k + 1) % segments
            c, d = a + segments, b + segments
            triangles += [(a, d, b), (a, c, d)]
    top = len(positions)
    positions.append((0.0, points[-1][0], 0.0))
    last = (len(rings) - 1) * segments
    for k in range(segments):
        triangles.append((last + k, top, last + (k + 1) % segments))
    return np.array(positions, dtype=np.float64), np.array(triangles, dtype=np.int64)


def character() -> tuple[np.ndarray, np.ndarray]:
    return lathe(profile())


def textured_glb(positions: np.ndarray, triangles: np.ndarray, side: int = 256) -> bytes:
    """The mesh in a GLB, a skin-coloured texture with darker eyes painted where a face is."""
    # One texel square per triangle, so the split vertices exercise the welding of the study.
    count = len(triangles)
    columns = math.ceil(math.sqrt(count))
    cell = 1.0 / columns
    vertices, uvs, faces = [], [], []
    for index, triangle in enumerate(triangles):
        u, v = (index % columns + 0.5) * cell, (index // columns + 0.5) * cell
        for point in triangle:
            vertices.append(positions[point])
            uvs.append((u, v))
        faces.append((3 * index, 3 * index + 1, 3 * index + 2))
    vertices = np.array(vertices)
    a, b, c = (vertices[np.array(faces)[:, k]] for k in range(3))
    normals = np.repeat(np.cross(b - a, c - a), 3, axis=0)
    normals /= np.linalg.norm(normals, axis=1, keepdims=True) + 1e-12
    colour = io.BytesIO()
    Image.new("RGB", (side, side), (200, 160, 130)).save(colour, format="PNG")
    material = io.BytesIO()
    Image.new("RGB", (8, 8), (255, 128, 0)).save(material, format="PNG")
    model = glb.Model(
        positions=vertices,
        normals=normals,
        uvs=np.array(uvs),
        triangles=np.array(faces, dtype=np.int64),
        base_colour_png=colour.getvalue(),
        metallic_roughness_png=material.getvalue(),
    )
    return glb.encode(model)


def grid_lines(latitudes: int = 9, longitudes: int = 16, samples: int = 400) -> list[np.ndarray]:
    """Polylines of the ball: circles of latitude and half-circles of longitude, in 3D."""
    lines = []
    for k in range(1, latitudes):
        polar = math.pi * k / latitudes
        t = np.linspace(0, 2 * math.pi, samples)
        lines.append(
            CENTRE
            + RADIUS
            * np.stack(
                [
                    math.sin(polar) * np.cos(t),
                    np.full_like(t, math.cos(polar)),
                    math.sin(polar) * np.sin(t),
                ],
                1,
            )
        )
    for k in range(longitudes):
        azimuth = 2 * math.pi * k / longitudes
        t = np.linspace(0, math.pi, samples)
        lines.append(
            CENTRE
            + RADIUS
            * np.stack([np.sin(t) * math.cos(azimuth), np.cos(t), np.sin(t) * math.sin(azimuth)], 1)
        )
    return lines


def draw_grid(study, view: int, render: Image.Image) -> Image.Image:
    """The grid of the ball drawn over a render, where the camera sees it."""
    picture = render.convert("RGB").copy()
    pen = ImageDraw.Draw(picture)
    depth = study.depth(view)
    for line in grid_lines():
        xy, d = study.project(view, line)
        columns = np.clip(xy[:, 0].astype(int), 0, study.size - 1)
        rows = np.clip(xy[:, 1].astype(int), 0, study.size - 1)
        seen = np.abs(depth[rows, columns] - d) < 0.004
        for a in range(len(line) - 1):
            if seen[a] and seen[a + 1]:
                pen.line([tuple(xy[a]), tuple(xy[a + 1])], (0, 0, 0), 2)
    return picture


def draw_ellipse(picture: Image.Image, centre, axes, width: int = 3) -> Image.Image:
    """A dark closed contour, as the image model draws round a feature."""
    pen = ImageDraw.Draw(picture)
    (x, y), (rx, ry) = centre, axes
    pen.ellipse([x - rx, y - ry, x + rx, y + ry], outline=(0, 0, 0), width=width)
    return picture
