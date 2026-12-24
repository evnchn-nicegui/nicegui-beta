# /// script
# requires-python = ">=3.11"
# dependencies = [
#     "nicegui @ git+https://github.com/evnchn-nicegui/nicegui-beta@stream/mesh",
#     "trimesh",
#     "manifold3d",
#     "scipy",
# ]
# ///
"""A pillow block, built with trimesh booleans. Click a face to measure it."""
import math

import numpy as np
import trimesh
from nicegui import events, ui
from trimesh.creation import box, cylinder


def pillow_block() -> trimesh.Trimesh:
    lying = trimesh.transformations.rotation_matrix(math.pi / 2, [1, 0, 0])
    lying[2, 3] = 40  # height of the bore axis
    body = trimesh.boolean.union([
        box(bounds=[[-60, -20, 0], [60, 20, 14]]),
        box(bounds=[[-26, -15, 0], [26, 15, 40]]),
        cylinder(26, 30, sections=96, transform=lying),
        cylinder(20, 40, sections=96, transform=lying),
    ])
    return trimesh.boolean.difference([
        body,
        cylinder(14, 100, sections=96, transform=lying),
        *[cylinder(5, 60, sections=48).apply_translation([x, 0, 0]) for x in (-44, 44)],
        *[cylinder(9, 10, sections=48).apply_translation([x, 0, 14]) for x in (-44, 44)],
    ])


part = pillow_block()
# neighboring triangles with less than 20 degrees between them belong to the same face
smooth = part.face_adjacency[part.face_adjacency_angles < math.radians(20)]
faces = trimesh.graph.connected_components(smooth, min_len=1, nodes=np.arange(len(part.faces)))


@ui.page('/')
def page() -> None:
    def pick(e: events.SceneClickEventArguments) -> None:
        for face in block.facet_meshes:
            face.material('#9fb3c8')
        hit = next((hit.object_id for hit in e.hits if hit.object_id in ids), None)
        if hit is None:
            info.set_text('Click a face')
            return
        i = ids.index(hit)
        block.facet_meshes[i].material('#ff8a00')
        kind = 'Flat' if np.ptp(part.face_normals[faces[i]], axis=0).max() < 1e-3 else 'Curved'
        info.set_text(f'{kind} face {i + 1} of {len(faces)}: {part.area_faces[faces[i]].sum():,.0f} mm²')

    with ui.scene(grid=(400, 40), background_color='#f4f6f8', on_click=pick, click_events=['click']) \
            .classes('w-full h-[80vh]') as scene:
        block = scene.facetmesh(part.vertices, part.faces, faces).material('#9fb3c8').edge_material('#1f2d3d').move(z=0.5)
    ids = [face.id for face in block.facet_meshes]
    scene.move_camera(48, -78, 82, 2, 0, 20, duration=0)
    info = ui.label('Click a face').classes('text-xl')


ui.run(show=False, reload=False, port=8461, title='Pillow block')
