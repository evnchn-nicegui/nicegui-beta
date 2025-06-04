from typing import Literal, Self

from .group import Group


class FacetMesh(Group):
    def __init__(self,
                 vertices: list[list[float]],
                 triangles: list[list[int]],
                 facets: list[list[int]] | None = None,
                 wireframe: bool = False,
                 show_facets: bool = True,
                 show_edges: bool = True,
                 ) -> None:
        """Facet Mesh

        This element is based on Three.js' `BufferGeometry <https://threejs.org/docs/#api/en/core/BufferGeometry>`_ object.
        It is used to create a mesh from vertices and facets.

        :param vertices: list of vertex coordinates (e.g., [[x1, y1, z1], [x2, y2, z2], ...])
        :param triangles: list of triangles which are represented by 3 vertices each (e.g., [[0, 1, 2], [0, 2, 3], ...])
        :param facets: list of facets which are represented by a list of triangles with variable length (e.g., [[0, 1], [2, 3], ...]). If ``None``, each triangle is its own facet.
        :param wireframe: whether to display the mesh as a wireframe (default: ``False``)
        :param show_facets: whether to show the facets themselves (default: ``True``)
        :param show_edges: whether to show edges of the facets (default: ``True``)
        """
        super().__init__()  # Initialize FacetMesh as a group
        self.facet_meshes = []  # List to hold the individual meshes for each facet
        self.facet_edge_meshes = []  # List to hold the edge meshes for each facet
        if facets is None:
            facets = []
            for i in range(len(triangles)):
                facets.append([i])
        with self:  # Ensure 'self' (this FacetMesh group) is the current parent on the stack
            for facet_indices in facets:
                # Create each facet as a separate mesh;
                # it will automatically become a child of 'self' due to the 'with self:' context.
                if show_facets:
                    self.facet_meshes.append(
                        self.scene.mesh(vertices, [triangles[i] for i in facet_indices], wireframe)
                    )
                if show_edges:
                    self.facet_edge_meshes.append(
                        self.scene.mesh(
                            vertices,
                            [triangles[i] for i in facet_indices],
                            wireframe=True,
                            threshold_angle=0,
                            only_show_open_edges=True,
                        )
                    )
        self.wireframe = wireframe

    def material(self,
                 color: str | None = '#ffffff',
                 opacity: float = 1.0,
                 side: Literal['front', 'back', 'both'] = 'front',
                 ) -> Self:
        # Call the parent's material method to set material properties on the FacetMesh group itself.
        super().material(color, opacity, side)
        # Apply this material to all child meshes.
        # self.children is a property from Object3D that lists direct children.
        # self.color, self.opacity, self.side_ will be the values just set by super().material().
        for facet_mesh in self.facet_meshes:
            if hasattr(facet_mesh, 'material') and callable(facet_mesh.material):  # Ensure child can have material
                facet_mesh.material(color=self.color, opacity=self.opacity, side=self.side_)
        return self

    def edge_material(self, color: str | None = '#ffffff', opacity: float = 1.0) -> Self:
        for facet_edge_mesh in self.facet_edge_meshes:
            if hasattr(facet_edge_mesh, 'material') and callable(facet_edge_mesh.material):
                facet_edge_mesh.material(color=color, opacity=opacity, side='both')
        return self
