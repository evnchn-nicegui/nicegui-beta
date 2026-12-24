import math
from typing import TYPE_CHECKING, Literal, Self

from .cq_shape import CQShape
from .group import Group

if TYPE_CHECKING:
    import cadquery as cq


class CQAssembly(Group):
    def __init__(self,
                 assembly: 'cq.Assembly',
                 tolerance: float = 0.1,
                 angular_tolerance: float = 0.1,
                 wireframe: bool = False,
                 show_edges: bool = False,
                 ) -> None:
        """CadQuery Assembly

        This element displays a `CadQuery <https://cadquery.readthedocs.io/>`_ assembly as a group of CadQuery shapes.
        The shapes get their name (including the names of all parent assemblies), location and color from the assembly.

        *Added in version 4.3.0*

        :param assembly: CadQuery assembly
        :param tolerance: tessellation tolerance, smaller values yield a finer mesh (default: 0.1)
        :param angular_tolerance: angular tessellation tolerance in radians (default: 0.1)
        :param wireframe: whether to show the borders of the faces instead of the faces (default: ``False``)
        :param show_edges: whether to show the borders of the faces in addition to the faces (default: ``False``)
        """
        super().__init__()
        self.shapes: list[CQShape] = []
        with self, self.scene._batch_calls():  # pylint: disable=protected-access
            for shape, name, location, color in assembly:
                translation, rotation = location.toTuple()
                r_x, r_y, r_z = (math.radians(angle) for angle in rotation)
                r, g, b, opacity = color.toTuple() if color else (0.8, 0.8, 0.8, 1.0)
                hex_color = f'#{round(r * 255):02x}{round(g * 255):02x}{round(b * 255):02x}'
                cq_shape = CQShape(shape, tolerance, angular_tolerance, wireframe, show_edges) \
                    .with_name(name).move(*translation).rotate(r_x, r_y, r_z)
                if wireframe:
                    cq_shape.edge_material(hex_color, opacity)
                else:
                    cq_shape.material(hex_color, opacity)
                self.shapes.append(cq_shape)

    def material(self,
                 color: str | None = '#ffffff',
                 opacity: float = 1.0,
                 side: Literal['front', 'back', 'both'] = 'front',
                 ) -> Self:
        with self.scene._batch_calls():  # pylint: disable=protected-access
            for shape in self.shapes:
                shape.material(color, opacity, side)
        return self

    def edge_material(self, color: str | None = '#ffffff', opacity: float = 1.0) -> Self:
        """Set the color and opacity of the face borders of all shapes.

        :param color: CSS color string (default: '#ffffff')
        :param opacity: opacity between 0.0 and 1.0 (default: 1.0)
        """
        with self.scene._batch_calls():  # pylint: disable=protected-access
            for shape in self.shapes:
                shape.edge_material(color, opacity)
        return self
