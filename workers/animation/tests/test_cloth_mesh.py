"""NeDO must never apply inside/outside tests to an open garment or truncated limb."""

from types import SimpleNamespace

import pytest

from glaise_animation.tools.cloth_mesh import triangles_of


def mesh(faces):
    data = SimpleNamespace(
        calc_loop_triangles=lambda: None,
        vertices=range(4),
        loop_triangles=[SimpleNamespace(vertices=face) for face in faces],
    )
    return SimpleNamespace(name="shell", data=data)


TETRA = [(0, 1, 2), (1, 0, 3), (2, 1, 3), (0, 2, 3)]


def test_separate_closed_body_and_head_keep_their_own_indices():
    faces = triangles_of([mesh(TETRA), mesh(TETRA)], closed=True)
    assert faces == TETRA + [tuple(v + 4 for v in face) for face in TETRA]


def test_open_panels_are_cloth_even_when_layered():
    panel = mesh(TETRA[:2])
    assert triangles_of([panel, panel]) == [*TETRA[:2], (4, 5, 6), (5, 4, 7)]
    with pytest.raises(ValueError, match="closed collision volume"):
        triangles_of([mesh(TETRA), panel], closed=True)


def test_non_manifold_body_is_rejected():
    with pytest.raises(ValueError, match="closed collision volume"):
        triangles_of([mesh([*TETRA, TETRA[0]])], closed=True)
