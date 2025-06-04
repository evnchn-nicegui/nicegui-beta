import { THREE } from "nicegui-scene";

export default class Mesh {
  create_mesh(vertices, triangles, wireframe, threshold_angle, only_show_open_edges) {
    let mesh;
    const geometry = new THREE.BufferGeometry();
    const flat_vertices = new Float32Array(vertices.flat());
    geometry.setAttribute("position", new THREE.BufferAttribute(flat_vertices, 3));
    geometry.setIndex(triangles.flat());
    geometry.computeVertexNormals();

    if (wireframe) {
      if (only_show_open_edges) {
        const edgeCounts = new Map();

        for (const triangle of triangles) { // triangles is args[1]
          const triEdges = [
            [Math.min(triangle[0], triangle[1]), Math.max(triangle[0], triangle[1])],
            [Math.min(triangle[1], triangle[2]), Math.max(triangle[1], triangle[2])],
            [Math.min(triangle[2], triangle[0]), Math.max(triangle[2], triangle[0])],
          ];
          for (const edge of triEdges) {
            const edgeKey = `${edge[0]}-${edge[1]}`;
            edgeCounts.set(edgeKey, (edgeCounts.get(edgeKey) || 0) + 1);
          }
        }

        const open_edges_vertices_flat = [];
        for (const [edgeKey, count] of edgeCounts.entries()) {
          if (count === 1) { // If it's an open edge
            const indices = edgeKey.split('-').map(Number);
            const v1_coords = vertices[indices[0]]; // vertices is args[0]
            const v2_coords = vertices[indices[1]];
            if (v1_coords && v2_coords) {
                open_edges_vertices_flat.push(...v1_coords, ...v2_coords);
            }
          }
        }

        if (open_edges_vertices_flat.length > 0) {
          const open_edges_geometry = new THREE.BufferGeometry();
          open_edges_geometry.setAttribute('position', new THREE.Float32BufferAttribute(new Float32Array(open_edges_vertices_flat), 3));
          mesh = new THREE.LineSegments(open_edges_geometry, new THREE.LineBasicMaterial({ transparent: true }));
        } else {
          // Fallback: No open edges found, display full wireframe as per original EdgesGeometry
          // This also handles cases where only_show_open_edges is true but the mesh is perfectly closed.
          const effective_threshold_angle_fallback = threshold_angle === null ? 0 : threshold_angle;
          let edges_geometry = new THREE.EdgesGeometry(geometry, effective_threshold_angle_fallback);
          mesh = new THREE.LineSegments(edges_geometry, new THREE.LineBasicMaterial({ transparent: true }));
        }
      } else {
        // Standard wireframe (not only_show_open_edges)
        const effective_threshold_angle = threshold_angle === null ? 0 : threshold_angle;
        let edges_geometry = new THREE.EdgesGeometry(geometry, effective_threshold_angle);
        mesh = new THREE.LineSegments(edges_geometry, new THREE.LineBasicMaterial({ transparent: true }));
      }
    } else {
      // Solid mesh
      mesh = new THREE.Mesh(geometry, new THREE.MeshPhongMaterial({ transparent: true, flatShading: threshold_angle !== null }));
    }
    return mesh;
  }
}
