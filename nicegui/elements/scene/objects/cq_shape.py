from typing import TYPE_CHECKING

from .facet_mesh import FacetMesh

if TYPE_CHECKING:
    import cadquery as cq


class CQShape(FacetMesh):
    def __init__(self,
                 shape: 'cq.Shape',
                 tolerance: float = 0.1,
                 angular_tolerance: float = 0.1,
                 wireframe: bool = False,
                 show_edges: bool = False,
                 ) -> None:
        """CadQuery Shape

        This element displays a `CadQuery <https://cadquery.readthedocs.io/>`_ shape as a facet mesh.
        The order of its ``facet_meshes`` is the order of ``shape.Faces()``.
        The borders of a closed face like the side of a cylinder include its seam.

        *Added in version 4.3.0*

        :param shape: CadQuery shape (e.g. ``cq.Workplane().box(1, 1, 1).val()``)
        :param tolerance: tessellation tolerance, smaller values yield a finer mesh (default: 0.1)
        :param angular_tolerance: angular tessellation tolerance in radians (default: 0.1)
        :param wireframe: whether to show the borders of the faces instead of the faces (default: ``False``)
        :param show_edges: whether to show the borders of the faces in addition to the faces (default: ``False``)
        """
        vertices: list[list[float]] = []
        triangles: list[list[int]] = []
        facets: list[list[int]] = []
        for face in shape.Faces():
            face_vertices, face_triangles = face.tessellate(tolerance, angular_tolerance)
            facets.append([len(triangles) + i for i in range(len(face_triangles))])
            triangles += [[len(vertices) + i for i in triangle] for triangle in face_triangles]
            vertices += [[v.x, v.y, v.z] for v in face_vertices]
        super().__init__(vertices, triangles, facets, show_facets=not wireframe, show_edges=wireframe or show_edges)
