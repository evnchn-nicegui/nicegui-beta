from ..scene_object3d import Object3D


class Mesh(Object3D, component='mesh.js'):
    def __init__(self,
                 vertices: list[list[float]],
                 triangles: list[list[int]],
                 wireframe: bool = False,
                 threshold_angle: float | None = None,
                 only_show_open_edges: bool = False,
                 ) -> None:
        """Mesh

        This element is based on Three.js' `BufferGeometry <https://threejs.org/docs/#api/en/core/BufferGeometry>`_ object.
        It is used to create a mesh from vertices and triangles.

        :param vertices: list of vertex coordinates (e.g., [[x1, y1, z1], [x2, y2, z2], ...])
        :param triangles: list of triangle indices (e.g., [[0, 1, 2], [0, 2, 3], ...])
        :param wireframe: whether to display the mesh as a wireframe (default: ``False``)
        :param threshold_angle: angle in degrees to determine sharp edges for display (default: ``None``, meaning all edges of a wireframe are shown, or smooth shading for solid mesh)
        :param only_show_open_edges: if ``True``, only edges that are not shared by two triangles are shown (default: ``False``). This parameter only has an effect if ``wireframe`` is ``True``.
        """
        super().__init__(vertices, triangles, wireframe, threshold_angle, only_show_open_edges, wireframe=wireframe)
