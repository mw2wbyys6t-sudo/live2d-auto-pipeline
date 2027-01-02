use std::collections::BTreeMap;

/// Split shared edges consistently. Rest geometry and texture coordinates
/// remain coincident, while the deformer samples the curved map more closely.
pub(super) fn subdivide(
    vertices: &mut Vec<[f32; 2]>,
    triangles: &mut Vec<[usize; 3]>,
    levels: usize,
) {
    for _ in 0..levels {
        let mut midpoints = BTreeMap::new();
        let mut next = Vec::with_capacity(triangles.len() * 4);
        for &[a, b, c] in triangles.iter() {
            let mut midpoint = |i: usize, j: usize| {
                let key = (i.min(j), i.max(j));
                *midpoints.entry(key).or_insert_with(|| {
                    let p = vertices[i];
                    let q = vertices[j];
                    let index = vertices.len();
                    vertices.push([(p[0] + q[0]) * 0.5, (p[1] + q[1]) * 0.5]);
                    index
                })
            };
            let ab = midpoint(a, b);
            let bc = midpoint(b, c);
            let ca = midpoint(c, a);
            next.extend_from_slice(&[[a, ab, ca], [ab, b, bc], [ca, bc, c], [ab, bc, ca]]);
        }
        *triangles = next;
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn preserves_positive_area_and_shares_internal_edges() {
        let mut vertices = vec![[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]];
        let mut triangles = vec![[0, 1, 2], [0, 2, 3]];
        subdivide(&mut vertices, &mut triangles, 2);
        assert_eq!(vertices.len(), 25);
        assert_eq!(triangles.len(), 32);
        let mut sum = 0.0;
        for [a, b, c] in triangles {
            let (a, b, c) = (vertices[a], vertices[b], vertices[c]);
            let area = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]);
            assert!(area > 0.0);
            sum += area * 0.5;
        }
        assert!((sum - 1.0_f32).abs() < 1e-6);
    }
}
