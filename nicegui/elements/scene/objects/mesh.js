import { THREE } from "nicegui-scene";

function create_open_edges_geometry(vertices, triangles) {
  const edges = new Map(); // maps each undirected edge to its vertices if it belongs to one triangle only, else to null
  for (const [a, b, c] of triangles) {
    for (const [i, j] of [
      [a, b],
      [b, c],
      [c, a],
    ]) {
      const key = `${Math.min(i, j)}-${Math.max(i, j)}`;
      edges.set(key, edges.has(key) ? null : [...vertices[i], ...vertices[j]]);
    }
  }
  const position = [...edges.values()].filter((edge) => edge).flat();
  return new THREE.BufferGeometry().setAttribute("position", new THREE.Float32BufferAttribute(position, 3));
}

export default class Mesh {
  create_mesh(vertices, triangles, wireframe, threshold_angle, only_show_open_edges) {
    if (wireframe && only_show_open_edges) {
      return new THREE.LineSegments(
        create_open_edges_geometry(vertices, triangles),
        new THREE.LineBasicMaterial({ transparent: true }),
      );
    }

    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute("position", new THREE.Float32BufferAttribute(vertices.flat(), 3));
    geometry.setIndex(triangles.flat());
    if (wireframe) {
      return new THREE.LineSegments(
        // without a threshold, EdgesGeometry would randomly drop edges between coplanar triangles due to rounding errors
        threshold_angle ? new THREE.EdgesGeometry(geometry, threshold_angle) : new THREE.WireframeGeometry(geometry),
        new THREE.LineBasicMaterial({ transparent: true }),
      );
    }

    geometry.computeVertexNormals();
    return new THREE.Mesh(
      geometry,
      new THREE.MeshPhongMaterial({
        transparent: true,
        flatShading: threshold_angle !== null,
        polygonOffset: true, // keep edges on the surface visible
        polygonOffsetFactor: 1,
        polygonOffsetUnits: 1,
      }),
    );
  }
}
