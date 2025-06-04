from typing import TYPE_CHECKING

from ....logging import log
from .facet_mesh import FacetMesh

if TYPE_CHECKING:
    import cadquery as cq


class CQShape(FacetMesh):
    def __init__(
        self,
        cq_object: 'cq.Shape',
        tolerance: float = 0.1,
        angular_tolerance: float = 0.1,
        wireframe: bool = False,
        show_edges: bool = False,
    ) -> None:
        """CadQuery Shape

        This element renders a CadQuery shape by tessellating its faces and creating a FacetMesh.

        :param cq_object: The CadQuery shape to render (e.g., ``cq.Workplane().box(1,1,1).val()``).
        :param tolerance: Tessellation tolerance (default: 0.1). Smaller values mean finer mesh.
        :param angular_tolerance: Tessellation angular tolerance in radians (default: 0.1).
        :param wireframe: Whether to display the facets as wireframes (default: ``False``).
                         If True, only edges are shown (``show_edges`` is forced to True), and facets themselves are not rendered.
        :param show_edges: Whether to show explicit edges for non-wireframe facets (default: ``False``).
                           Ignored if ``wireframe`` is True (edges are always shown).

        """
        try:
            import cadquery as cq
        except ImportError as e:
            # Consider raising a more specific NiceGUI error or log.
            # For now, re-raising to make it clear to the user.
            raise ImportError(
                "The 'cadquery' library is not installed. Please install it to use CQShape (e.g., pip install cadquery)."
            ) from e

        global_vertices = []
        global_triangles = []
        facets_data = []
        vertex_offset = 0

        faces_to_process = []
        if isinstance(cq_object, cq.Solid) or isinstance(cq_object, cq.Compound):
            faces_to_process = cq_object.Faces()
        elif isinstance(cq_object, cq.Face):
            faces_to_process = [cq_object]
        else:
            # Or log a warning and create an empty FacetMesh
            raise ValueError(f'Unsupported CadQuery object type: {type(cq_object)}. Expected Solid, Compound, or Face.')

        for cq_face in faces_to_process:
            try:
                face_tess = cq_face.tessellate(tolerance=tolerance, angularTolerance=angular_tolerance)
                if (
                    not face_tess or not face_tess[0] or not face_tess[1]
                ):  # Tessellation might return (None,None) or ([],[])
                    continue

                face_vertices_cq, face_triangles_local_indices = face_tess

                current_face_vertex_count = len(face_vertices_cq)
                global_vertices.extend([v_cq.x, v_cq.y, v_cq.z] for v_cq in face_vertices_cq)

                current_facet_global_triangle_indices = []
                for local_tri_indices in face_triangles_local_indices:
                    global_tri = [
                        local_tri_indices[0] + vertex_offset,
                        local_tri_indices[1] + vertex_offset,
                        local_tri_indices[2] + vertex_offset,
                    ]
                    global_triangles.append(global_tri)
                    current_facet_global_triangle_indices.append(len(global_triangles) - 1)

                if current_facet_global_triangle_indices:
                    facets_data.append(current_facet_global_triangle_indices)

                vertex_offset += current_face_vertex_count
            except Exception as e:
                log.error(f'Error tessellating a CadQuery face: {e}')
                continue

        if not global_vertices and not global_triangles and not facets_data:
            # If no geometry was generated (e.g. empty shape or all faces failed)
            # Initialize with empty data to avoid errors in super().__init__
            # This will result in an empty group being created.
            log.warning('No geometry generated from CadQuery object for CQShape.')
            global_vertices, global_triangles, facets_data = [], [], []

        _show_edges = show_edges  # Use a temporary variable to hold the intended show_edges value
        if wireframe:
            # If wireframe is True, edges should be shown, and facets should not.
            _show_edges = True

        # Call the FacetMesh constructor with the generated data
        super().__init__(vertices=global_vertices,
                         triangles=global_triangles,
                         facets=facets_data,
                         wireframe=False,
                         show_facets=not wireframe,
                         show_edges=_show_edges,
                         )
