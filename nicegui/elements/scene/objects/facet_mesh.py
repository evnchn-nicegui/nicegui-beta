from collections.abc import Iterable
from typing import Literal, Self

from .group import Group
from .mesh import Mesh


class FacetMesh(Group):
    def __init__(self,
                 vertices: Iterable[Iterable[float]],
                 triangles: Iterable[Iterable[int]],
                 facets: Iterable[Iterable[int]] | None = None,
                 wireframe: bool = False,
                 show_facets: bool = True,
                 show_edges: bool = True,
                 ) -> None:
        """Facet Mesh

        This element is a group of meshes, one for each facet, i.e. for each set of triangles which form a continuous surface.
        Facets are shaded smoothly with sharp borders between them.
        They are separate objects in ``facet_meshes``, so they can be clicked and colored individually.

        *Added in version 4.3.0*

        :param vertices: list of vertex coordinates (e.g. ``[[x1, y1, z1], [x2, y2, z2], ...]``)
        :param triangles: list of triangles with 3 vertex indices each (e.g. ``[[0, 1, 2], [0, 2, 3], ...]``)
        :param facets: list of facets with any number of triangle indices each (e.g. ``[[0, 1], [2, 3], ...]``,
            default: ``None``, meaning each triangle is its own facet)
        :param wireframe: whether to display the facets as wireframes (default: ``False``)
        :param show_facets: whether to show the facets themselves (default: ``True``)
        :param show_edges: whether to show the borders of the facets (default: ``True``)
        """
        super().__init__()
        self.wireframe = wireframe
        self.facet_meshes: list[Mesh] = []
        self.facet_edge_meshes: list[Mesh] = []
        vertices = list(vertices)
        triangles = list(triangles)
        with self, self.scene._batch_calls():  # pylint: disable=protected-access
            for facet in [[i] for i in range(len(triangles))] if facets is None else facets:
                # send only the vertices of this facet instead of all vertices for each facet
                indices: dict[int, int] = {}
                facet_triangles = [[indices.setdefault(i, len(indices)) for i in triangles[t]] for t in facet]
                facet_vertices = [vertices[i] for i in indices]
                if show_facets:
                    self.facet_meshes.append(Mesh(facet_vertices, facet_triangles, wireframe))
                if show_edges:
                    self.facet_edge_meshes.append(
                        Mesh(facet_vertices, facet_triangles, wireframe=True, only_show_open_edges=True),
                    )

    def material(self,
                 color: str | None = '#ffffff',
                 opacity: float = 1.0,
                 side: Literal['front', 'back', 'both'] = 'front',
                 ) -> Self:
        with self.scene._batch_calls():  # pylint: disable=protected-access
            for mesh in self.facet_meshes:
                mesh.material(color, opacity, side)
        return self

    def edge_material(self, color: str | None = '#ffffff', opacity: float = 1.0) -> Self:
        """Set the color and opacity of the facet borders.

        :param color: CSS color string (default: '#ffffff')
        :param opacity: opacity between 0.0 and 1.0 (default: 1.0)
        """
        with self.scene._batch_calls():  # pylint: disable=protected-access
            for mesh in self.facet_edge_meshes:
                mesh.material(color, opacity)
        return self
