from collections.abc import Iterable

from ..scene_object3d import Object3D


class Mesh(Object3D, component='mesh.js'):
    def __init__(self,
                 vertices: Iterable[Iterable[float]],
                 triangles: Iterable[Iterable[int]],
                 wireframe: bool = False,
                 threshold_angle: float | None = None,
                 only_show_open_edges: bool = False,
                 ) -> None:
        """Mesh

        This element is based on Three.js' `BufferGeometry <https://threejs.org/docs/#api/en/core/BufferGeometry>`_ object.
        It is used to create a mesh from vertices and triangles, e.g. from a `trimesh <https://trimesh.org/>`_ object.

        *Added in version 4.3.0*

        :param vertices: list of vertex coordinates (e.g. ``[[x1, y1, z1], [x2, y2, z2], ...]``)
        :param triangles: list of triangles with 3 vertex indices each (e.g. ``[[0, 1, 2], [0, 2, 3], ...]``)
        :param wireframe: whether to display the mesh as a wireframe (default: ``False``)
        :param threshold_angle: angle in degrees between two triangles from which on a wireframe shows their common edge
            (default: ``None``, meaning all edges are shown);
            a solid mesh is shaded flat if any angle is given and smooth otherwise
        :param only_show_open_edges: whether a wireframe shows only edges which belong to a single triangle (default: ``False``)
        """
        super().__init__(
            # convert arrays, because subclasses like trimesh's are not serializable
            [[x, y, z] for x, y, z in vertices],
            [[a, b, c] for a, b, c in triangles],
            wireframe,
            threshold_angle,
            only_show_open_edges,
            wireframe=wireframe,
        )
