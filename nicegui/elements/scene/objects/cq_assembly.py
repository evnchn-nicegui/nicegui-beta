from typing import TYPE_CHECKING

from ....logging import log
from ..scene_object3d import Object3D
from .group import Group

if TYPE_CHECKING:
    import cadquery as cq


class CQAssembly(Group):
    def __init__(self,
                 cq_assembly: 'cq.Assembly',
                 tolerance: float = 0.1,
                 angular_tolerance: float = 0.1,
                 wireframe: bool = False,
                 show_edges: bool = False,
                 parent: Object3D | None = None,
                 ) -> None:
        """CadQuery Assembly

        This element renders a CadQuery assembly by tessellating its components and creating a FacetMesh for each.

        :param cq_assembly: The CadQuery assembly to render (e.g., ``cq.Assembly()``).
        :param tolerance: Tessellation tolerance (default: 0.1). Smaller values mean finer mesh.
        :param angular_tolerance: Tessellation angular tolerance in radians (default: 0.1).
        :param wireframe: Whether to display the facets as wireframes (default: ``False``).
        :param show_edges: Whether to show explicit edges for non-wireframe facets (default: ``False``).
                           If ``wireframe`` is True, this parameter's effect might be combined or overridden.
        :param parent: optional parent object, used for nested assemblies

        """
        try:
            import cadquery as cq
        except ImportError as e:
            raise ImportError(
                "The 'cadquery' library is not installed. Please install it to use CQAssembly (e.g., pip install cadquery)."
            ) from e

        super().__init__()  # Initialize CQAssembly as a group
        self.cq_assembly = cq_assembly
        self.wireframe = wireframe  # Storing for potential future use or consistency, passed to children
        if parent is not None:
            self.parent = parent  # Optional parent Object3D, useful for scene hierarchy
        self.child_assemblies = []

        for assembly_item in cq_assembly.children:
            name = assembly_item.name
            color_tuple = (
                assembly_item.color.toTuple() if assembly_item.color else (0.8, 0.8, 0.8, 1.0)
            )  # Default color if None
            color_rgb = color_tuple[0:3]
            color_hex = f'#{int(color_rgb[0] * 255):02X}{int(color_rgb[1] * 255):02X}{int(color_rgb[2] * 255):02X}'
            opacity = color_tuple[3]

            # Extract translation from CadQuery Location
            # cq.Location.toTuple() returns ((x,y,z), (axis_x,axis_y,axis_z), angle_degrees)
            # We are primarily interested in the translation part for .move()
            loc_tuple = assembly_item.loc.toTuple()
            translation = loc_tuple[0] if loc_tuple and len(loc_tuple) > 0 else (0.0, 0.0, 0.0)
            # Rotation handling would require converting (axis, angle) to quaternion or Euler for Three.js
            # For now, only translation is applied directly via .move()

            child_obj = assembly_item.obj
            if (
                child_obj is None
            ):  # Indicates a nested assembly (assembly_item.obj is None, assembly_item itself is the cq.Assembly)
                nested_assembly_obj = self.scene.cq_assembly(
                    assembly_item,  # Pass the cq.Assembly child item
                    tolerance=tolerance,
                    angular_tolerance=angular_tolerance,
                    wireframe=wireframe,  # Pass down wireframe state
                    show_edges=show_edges,  # Pass down show_edges state
                    parent=self,  # Set current assembly as parent
                )
                if isinstance(translation, (list, tuple)) and len(translation) == 3:
                    nested_assembly_obj.move(*translation)  # Apply translation to the group
                # Note: Color/material of the group itself might not be directly applicable unless it overrides children.
                # CadQuery assemblies usually define colors on their leaf shapes.
                self.child_assemblies.append(nested_assembly_obj)

            elif isinstance(child_obj, (cq.Shape, cq.Solid, cq.Compound, cq.Face)):
                cq_shape_obj = self.scene.cq_shape(
                    child_obj,
                    tolerance=tolerance,
                    angular_tolerance=angular_tolerance,
                    wireframe=wireframe,  # Pass down wireframe state
                    show_edges=show_edges,
                )  # Pass down show_edges state
                if isinstance(translation, (list, tuple)) and len(translation) == 3:
                    cq_shape_obj.move(*translation)  # Apply translation
                cq_shape_obj.material(color=color_hex, opacity=opacity)  # Apply color and opacity
            else:
                log.warning(f"Child '{name}' in CQAssembly is of an unhandled type: {type(child_obj)}. Skipping.")
