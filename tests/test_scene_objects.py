"""Behavioral tests for the per-object API of ui.scene.

Unlike test_scene.py, which mostly checks scene structure (child counts, names, attach/detach),
these tests pin the observable Three.js state produced by each object type and method:
geometry types, visibility, material color/opacity/side, position/scale/rotation, texture and point cloud updates.

Assertions go through ``scene_<id>.getObjectByName(...)``
so they only depend on the public scene graph, not on implementation details.
All state checks poll instead of sleeping, because object creation and method dispatch may be asynchronous on the client.

Methods are exercised on a single representative object because they share one central handler;
only object creation differs per type and is covered for all types.
"""
import math
from typing import Any

import numpy as np
import pytest

from nicegui import app, ui
from nicegui.elements.scene import Object3D
from nicegui.testing import Screen

RED_PIXEL_PNG = 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=='
TRANSPARENT_PIXEL_PNG = 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII='

TEXTURE_COORDS_2X2: list[list[list[float] | None]] = [[[0.0, 0.0, 0.0], [1.0, 0.0, 0.0]],
                                                      [[0.0, 1.0, 0.0], [1.0, 1.0, 0.0]]]
TEXTURE_COORDS_3X3: list[list[list[float] | None]] = [[[0.0, 0.0, 0.0], [0.5, 0.0, 0.0], [1.0, 0.0, 0.0]],
                                                      [[0.0, 0.5, 0.0], [0.5, 0.5, 0.0], [1.0, 0.5, 0.0]],
                                                      [[0.0, 1.0, 0.0], [0.5, 1.0, 0.0], [1.0, 1.0, 0.0]]]

WEDGE = (
    [[0, 0, 0], [2, 0, 0], [2, 1, 0], [0, 1, 0], [0, 0, 1], [0, 1, 1]],
    [[0, 2, 1], [0, 3, 2], [0, 4, 5], [0, 5, 3], [1, 2, 5], [1, 5, 4], [0, 1, 4], [2, 3, 5]],
)
WEDGE_FACETS = [[0, 1], [2, 3], [4, 5], [6], [7]]


def wait_until(screen: Screen, scene: ui.scene, name: str, expression: str, expected: Any):
    """Poll the JS expression on the named object until it equals the expected value."""
    lookup = f'scene_{scene.id}.getObjectByName("{name}")'
    screen.wait_for_js(f'(() => {{ const o = {lookup}; return o ? ({expression}) : null; }})()', expected, timeout=5.0)


def test_create_all_object_types(screen: Screen, tmp_path):
    stl_path = tmp_path / 'triangle.stl'
    stl_path.write_text('solid t\n'
                        'facet normal 0 0 1\n'
                        'outer loop\n'
                        'vertex 0 0 0\n'
                        'vertex 1 0 0\n'
                        'vertex 0 1 0\n'
                        'endloop\n'
                        'endfacet\n'
                        'endsolid t\n')
    scene: ui.scene

    @ui.page('/')
    def page():
        nonlocal scene
        app.add_static_file(local_file=stl_path, url_path='/triangle.stl')
        with ui.scene() as scene:
            scene.box().with_name('box')
            scene.box(wireframe=True).with_name('box_wireframe')
            scene.sphere().with_name('sphere')
            scene.cylinder().with_name('cylinder')
            scene.ring().with_name('ring')
            scene.quadratic_bezier_tube([0, 0, 0], [0, 1, 0], [1, 1, 0]).with_name('tube')
            scene.extrusion([[0, 0], [0, 1], [1, 0.5]], 0.1).with_name('extrusion')
            scene.line([0, 0, 0], [1, 0, 0]).with_name('line')
            scene.curve([0, 0, 0], [0, 1, 0], [1, 1, 0], [1, 0, 0]).with_name('curve')
            scene.texture(RED_PIXEL_PNG, TEXTURE_COORDS_2X2).with_name('texture')
            scene.spot_light().with_name('spot_light')
            scene.point_cloud([[0, 0, 0], [1, 1, 1]]).with_name('point_cloud')
            scene.group().with_name('group')
            scene.axes_helper().with_name('axes_helper')
            scene.text('2D').with_name('text')
            scene.text3d('3D').with_name('text3d')
            scene.stl('/triangle.stl').with_name('stl')
            scene.mesh(*WEDGE).with_name('mesh')
            scene.mesh(*WEDGE, wireframe=True).with_name('mesh_wireframe')

    screen.open('/')

    for name, expected_type, expected_geometry in [
        ('box', 'Mesh', 'BoxGeometry'),
        ('box_wireframe', 'LineSegments', 'EdgesGeometry'),
        ('sphere', 'Mesh', 'SphereGeometry'),
        ('cylinder', 'Mesh', 'CylinderGeometry'),
        ('ring', 'Mesh', 'RingGeometry'),
        ('tube', 'Mesh', 'TubeGeometry'),
        ('extrusion', 'Mesh', 'ExtrudeGeometry'),
        ('line', 'Line', 'BufferGeometry'),
        ('curve', 'Line', 'BufferGeometry'),
        ('texture', 'Mesh', 'BufferGeometry'),
        ('point_cloud', 'Points', 'BufferGeometry'),
        ('group', 'Group', None),
        ('axes_helper', 'AxesHelper', 'BufferGeometry'),
        ('mesh', 'Mesh', 'BufferGeometry'),
        ('mesh_wireframe', 'LineSegments', 'WireframeGeometry'),
    ]:
        wait_until(screen, scene, name, 'o.type', expected_type)
        wait_until(screen, scene, name, 'o.geometry?.type ?? null', expected_geometry)

    wait_until(screen, scene, 'spot_light', 'o.children.some(c => c.isSpotLight)', True)
    wait_until(screen, scene, 'text', 'o.isCSS2DObject', True)
    wait_until(screen, scene, 'text3d', 'o.isCSS3DObject', True)
    wait_until(screen, scene, 'point_cloud', 'o.geometry.attributes.position.count', 2)
    wait_until(screen, scene, 'stl', 'o.children[0]?.geometry.attributes.position.count', 3)


def test_visible(screen: Screen):
    scene: ui.scene
    box: Object3D

    @ui.page('/')
    def page():
        nonlocal scene, box
        with ui.scene() as scene:
            box = scene.box().with_name('box')

    screen.open('/')
    wait_until(screen, scene, 'box', 'o.visible', True)

    box.visible(False)
    wait_until(screen, scene, 'box', 'o.visible', False)

    box.visible(True)
    wait_until(screen, scene, 'box', 'o.visible', True)


def test_material(screen: Screen):
    scene: ui.scene
    box: Object3D

    @ui.page('/')
    def page():
        nonlocal scene, box
        with ui.scene() as scene:
            box = scene.box().with_name('box')

    screen.open('/')
    box.material('#00ff00', opacity=0.5, side='both')
    wait_until(screen, scene, 'box', 'o.material.color.getHexString()', '00ff00')
    wait_until(screen, scene, 'box', 'o.material.opacity', 0.5)
    wait_until(screen, scene, 'box', 'o.material.side', 2)  # THREE.DoubleSide


def test_move_scale_rotate(screen: Screen):
    scene: ui.scene
    box: Object3D

    @ui.page('/')
    def page():
        nonlocal scene, box
        with ui.scene() as scene:
            box = scene.box().with_name('box')

    screen.open('/')
    box.move(1, 2, 3)
    box.scale(2, 3, 4)
    box.rotate(0, 0, math.pi / 2)
    wait_until(screen, scene, 'box', 'o.position.toArray()', [1, 2, 3])
    wait_until(screen, scene, 'box', 'o.scale.toArray()', [2, 3, 4])
    wait_until(screen, scene, 'box', 'Math.abs(o.rotation.z - Math.PI / 2) < 1e-6', True)


def test_attach_and_detach(screen: Screen):
    scene: ui.scene
    box: Object3D
    group: Object3D

    @ui.page('/')
    def page():
        nonlocal scene, box, group
        with ui.scene() as scene:
            group = scene.group().with_name('group').move(1, 0, 0)
            box = scene.box().with_name('box')

    screen.open('/')
    wait_until(screen, scene, 'box', 'o.parent.type', 'Scene')

    box.attach(group)
    wait_until(screen, scene, 'box', 'o.parent.name', 'group')
    wait_until(screen, scene, 'box', 'o.position.toArray()', [-1, 0, 0])  # position in space is preserved

    box.detach()
    wait_until(screen, scene, 'box', 'o.parent.type', 'Scene')
    wait_until(screen, scene, 'box', 'o.position.toArray()', [0, 0, 0])


def test_texture_set_url_and_coordinates(screen: Screen):
    scene: ui.scene
    texture: ui.scene.texture

    @ui.page('/')
    def page():
        nonlocal scene, texture
        with ui.scene() as scene:
            texture = scene.texture(RED_PIXEL_PNG, TEXTURE_COORDS_2X2).with_name('texture')

    screen.open('/')
    wait_until(screen, scene, 'texture', 'o.geometry.attributes.position.count', 4)

    texture.set_coordinates(TEXTURE_COORDS_3X3)
    wait_until(screen, scene, 'texture', 'o.geometry.attributes.position.count', 9)

    texture.set_url(TRANSPARENT_PIXEL_PNG)
    wait_until(screen, scene, 'texture', 'o.material.map.image?.src', TRANSPARENT_PIXEL_PNG)

    texture.set_url(RED_PIXEL_PNG)  # a second update must work as well
    wait_until(screen, scene, 'texture', 'o.material.map.image?.src', RED_PIXEL_PNG)


def test_point_cloud_set_points(screen: Screen):
    scene: ui.scene
    point_cloud: ui.scene.point_cloud

    @ui.page('/')
    def page():
        nonlocal scene, point_cloud
        with ui.scene() as scene:
            point_cloud = scene.point_cloud([[0, 0, 0], [1, 1, 1]]).with_name('point_cloud')

    screen.open('/')
    wait_until(screen, scene, 'point_cloud', 'o.geometry.attributes.position.count', 2)

    point_cloud.set_points([[0, 0, 0], [1, 1, 1], [2, 2, 2], [3, 3, 3]], [[1, 0, 0]] * 4)
    wait_until(screen, scene, 'point_cloud', 'o.geometry.attributes.position.count', 4)
    wait_until(screen, scene, 'point_cloud', 'o.geometry.attributes.color.count', 4)


def test_mesh_wireframe_edges(screen: Screen):
    scene: ui.scene

    @ui.page('/')
    def page():
        nonlocal scene
        vertices, triangles = WEDGE
        grid = np.array([[x, y, 0] for y in range(11) for x in range(11)])
        tilted_grid = grid @ np.array(Object3D.rotation_matrix_from_euler(0.3, 0.5, 0.7)).T
        grid_triangles = [triangle for i in range(110) if i % 11 < 10
                          for triangle in ([i, i + 1, i + 12], [i, i + 12, i + 11])]
        with ui.scene() as scene:
            scene.mesh(vertices, triangles, wireframe=True).with_name('all')
            scene.mesh(vertices, triangles, wireframe=True, threshold_angle=10).with_name('sharp')
            scene.mesh(vertices, triangles[2:], wireframe=True, only_show_open_edges=True).with_name('open')
            scene.mesh(tilted_grid, grid_triangles, wireframe=True).with_name('tilted_grid')

    screen.open('/')
    wait_until(screen, scene, 'all', 'o.geometry.attributes.position.count / 2', 12)
    wait_until(screen, scene, 'sharp', 'o.geometry.attributes.position.count / 2', 9)
    wait_until(screen, scene, 'open', 'o.geometry.attributes.position.count / 2', 4)
    wait_until(screen, scene, 'tilted_grid', 'o.geometry.attributes.position.count / 2', 320)  # despite rounding errors


def test_facet_mesh(screen: Screen):
    scene: ui.scene
    wedge: ui.scene.facetmesh
    clicked: list[str] = []

    @ui.page('/')
    def page():
        nonlocal scene, wedge
        with ui.scene(on_click=lambda e: clicked.extend(hit.object_name for hit in e.hits)) as scene:
            vertices, triangles = (np.array(array) for array in WEDGE)
            wedge = scene.facetmesh(vertices, triangles, WEDGE_FACETS).material('red').edge_material('blue')
            wedge.with_name('wedge').move(-1, -0.5, 0)
        for i, mesh in enumerate(wedge.facet_meshes):
            mesh.with_name(f'facet{i}')
        wedge.facet_edge_meshes[2].with_name('edges')
        scene.move_camera(0, 0, 3, duration=0)

    screen.open('/')
    wait_until(screen, scene, 'wedge', 'o.children.length', 10)
    wait_until(screen, scene, 'facet2', 'o.geometry.attributes.position.count', 4)  # sends only its own vertices
    wait_until(screen, scene, 'edges', 'o.geometry.attributes.position.count / 2', 4)  # excludes the diagonal
    wait_until(screen, scene, 'facet2', 'o.material.color.getHexString()', 'ff0000')
    wait_until(screen, scene, 'edges', 'o.material.color.getHexString()', '0000ff')

    screen.find_by_tag('canvas').click()
    screen.wait_for(lambda: 'facet2' in clicked)

    wedge.facet_meshes[2].material('lime')
    wait_until(screen, scene, 'facet2', 'o.material.color.getHexString()', '00ff00')
    wait_until(screen, scene, 'facet0', 'o.material.color.getHexString()', 'ff0000')


def test_facet_mesh_sends_few_messages(screen: Screen):
    """Many messages would evict the message history, so that a short connection loss would reload the page."""
    scene: ui.scene
    messages: dict[str, int] = {}

    @ui.page('/')
    def page():
        nonlocal scene
        scene = ui.scene()
        outbox = ui.context.client.outbox

        def add():
            with scene:
                scene.facetmesh(*WEDGE).material('red').edge_material('blue').with_name('wedge')
            messages['add'] = len(outbox.messages)

        def delete():
            scene.delete_objects(lambda obj: obj.name == 'wedge')
            messages['delete'] = len(outbox.messages)

        ui.button('Add', on_click=add)
        ui.button('Delete', on_click=delete)

    screen.open('/')
    screen.wait_for(lambda: scene._initialized_event.is_set())
    screen.click('Add')
    wait_until(screen, scene, 'wedge', 'o.children.length', 16)
    wait_until(screen, scene, 'wedge', 'o.children[0].material.color.getHexString()', 'ff0000')
    screen.click('Delete')
    wait_until(screen, scene, 'wedge', 'true', None)
    assert messages['add'] < 8
    assert messages['delete'] < 8


def test_cadquery_assembly(screen: Screen):
    cq = pytest.importorskip('cadquery')
    scene: ui.scene
    rig: ui.scene.cq_assembly

    @ui.page('/')
    def page():
        nonlocal scene, rig
        box = cq.Workplane('XY').box(2, 1, 1).faces('>Z').workplane().hole(0.5)
        arm = cq.Assembly(name='arm', loc=cq.Location((0, 0, 3), (1, 0, 0), 90))
        arm.add(box, name='box', loc=cq.Location((0, 1, 0)), color=cq.Color('red'))
        with ui.scene() as scene:
            rig = scene.cq_assembly(cq.Assembly(name='rig').add(arm), show_edges=True).move(x=5)

    screen.open('/')
    wait_until(screen, scene, 'rig/arm/box', 'o.children.length', 14)
    wait_until(screen, scene, 'rig/arm/box', 'o.children[0].material.color.getHexString()', 'ff0000')
    world_position = 'o.getWorldPosition(o.position.clone()).toArray().map(Math.round)'
    wait_until(screen, scene, 'rig/arm/box', world_position, [5, 0, 4])
    wait_until(screen, scene, 'rig/arm/box', 'Math.round(o.rotation.x * 180 / Math.PI)', 90)

    rig.move(x=-5)
    wait_until(screen, scene, 'rig/arm/box', world_position, [-5, 0, 4])

    rig.material('lime').edge_material('blue')
    wait_until(screen, scene, 'rig/arm/box', 'o.children[0].material.color.getHexString()', '00ff00')
    wait_until(screen, scene, 'rig/arm/box', 'o.children[1].material.color.getHexString()', '0000ff')
