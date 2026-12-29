use std::collections::BTreeMap;

use serde_json::Value;

fn array_numbers(value: &Value) -> Option<Vec<f64>> {
    value
        .as_array()?
        .iter()
        .map(Value::as_f64)
        .collect::<Option<Vec<_>>>()
}

fn vertex_count(mesh: &Value) -> Result<usize, String> {
    let values = mesh
        .get("vertices")
        .and_then(Value::as_array)
        .ok_or("网格缺少 vertices")?;
    if values.len() % 2 != 0 {
        return Err("顶点数组长度无效".into());
    }
    Ok(values.len() / 2)
}

/// 在选中顶点相邻三角形内插入重心点；共享边保持不变。
pub fn refine(mesh: &Value, vertex: usize) -> Result<Value, String> {
    let n = vertex_count(mesh)?;
    if vertex >= n {
        return Err("顶点序号超出范围".into());
    }
    if n >= 32767 {
        return Err("顶点数超过安全上限".into());
    }
    let indices = mesh
        .get("indices")
        .and_then(Value::as_array)
        .cloned()
        .ok_or("网格缺少 indices")?;
    if indices.is_empty() || indices.len() % 3 != 0 {
        return Err("网格面数组为空或长度无效".into());
    }
    let mut adjacent_tris: Vec<[usize; 3]> = Vec::new();
    for tri in indices.chunks_exact(3) {
        let Some([a, b, c]) = parse_triangle(tri) else {
            return Err("网格面顶点索引无效".into());
        };
        if a >= n || b >= n || c >= n {
            return Err("网格面顶点索引超出范围".into());
        }
        if a == vertex || b == vertex || c == vertex {
            adjacent_tris.push([a, b, c]);
        }
    }
    if adjacent_tris.is_empty() {
        return Err("孤立点没有相邻三角形".into());
    }
    if n + adjacent_tris.len() >= 32767 {
        return Err("顶点数超过安全上限".into());
    }

    let refine_array = |array: &Value| -> Result<Value, String> {
        let values = array_numbers(array).ok_or("网格数组包含非数值")?;
        if values.len() != n * 2 {
            return Err("关键形或 UV 长度不一致".into());
        }
        let mut out = values.clone();
        for &[a, b, c] in &adjacent_tris {
            for dim in 0..2 {
                let average =
                    (values[2 * a + dim] + values[2 * b + dim] + values[2 * c + dim]) / 3.0;
                out.push(average);
            }
        }
        Ok(serde_json::json!(out))
    };

    let mut out = mesh.clone();
    out["vertices"] = refine_array(&mesh["vertices"])?;
    if let Some(uvs) = mesh.get("uvs").filter(|value| !value.is_null()) {
        out["uvs"] = refine_array(uvs)?;
    }
    if let Some(keyforms) = mesh.get("keyforms").filter(|value| !value.is_null()) {
        let mut keyforms = keyforms.clone();
        if let Some(shapes) = keyforms.get("vertices").and_then(Value::as_array) {
            let mut refined_shapes = Vec::with_capacity(shapes.len());
            for shape in shapes {
                refined_shapes.push(refine_array(shape)?);
            }
            keyforms["vertices"] = Value::Array(refined_shapes);
        }
        out["keyforms"] = keyforms;
    }
    let mut next_index = n as u64;
    let mut new_indices = Vec::with_capacity(indices.len() + adjacent_tris.len() * 6);
    for tri in indices.chunks_exact(3) {
        let Some([a, b, c]) = parse_triangle(tri) else {
            return Err("网格面顶点索引无效".into());
        };
        if a == vertex || b == vertex || c == vertex {
            let center = Value::from(next_index);
            next_index += 1;
            new_indices.extend([
                tri[0].clone(),
                tri[1].clone(),
                center.clone(),
                tri[1].clone(),
                tri[2].clone(),
                center.clone(),
                tri[2].clone(),
                tri[0].clone(),
                center,
            ]);
        } else {
            new_indices.extend(tri.iter().cloned());
        }
    }
    out["indices"] = Value::Array(new_indices);

    if let Some(skinning) = mesh.get("skinning").filter(|value| !value.is_null())
        && let Some(rows) = skinning.get("weights").and_then(Value::as_array)
        && !rows.is_empty()
    {
        if rows.len() != n {
            return Err("权重数量与顶点数不一致".into());
        }
        let width = rows[0]
            .as_array()
            .map(Vec::len)
            .ok_or("权重行格式无效")?;
        let mut weights = Vec::with_capacity(rows.len() + adjacent_tris.len());
        for row in rows {
            let values = row.as_array().ok_or("权重行格式无效")?;
            if values.len() != width {
                return Err("权重行长度不一致".into());
            }
            weights.push(row.clone());
        }
        for &[a, b, c] in &adjacent_tris {
            let mut appended = Vec::with_capacity(width);
            for j in 0..width {
                let va = rows[a]
                    .as_array()
                    .and_then(|r| r.get(j))
                    .and_then(Value::as_f64)
                    .unwrap_or(0.0);
                let vb = rows[b]
                    .as_array()
                    .and_then(|r| r.get(j))
                    .and_then(Value::as_f64)
                    .unwrap_or(0.0);
                let vc = rows[c]
                    .as_array()
                    .and_then(|r| r.get(j))
                    .and_then(Value::as_f64)
                    .unwrap_or(0.0);
                appended.push(Value::from((va + vb + vc) / 3.0));
            }
            weights.push(Value::Array(appended));
        }
        let mut skinning = skinning.clone();
        skinning["weights"] = Value::Array(weights);
        out["skinning"] = skinning;
    }
    Ok(out)
}

fn parse_triangle(values: &[Value]) -> Option<[usize; 3]> {
    Some([
        values.first()?.as_u64()? as usize,
        values.get(1)?.as_u64()? as usize,
        values.get(2)?.as_u64()? as usize,
    ])
}

fn triangle_area(vertices: &[f64], a: usize, b: usize, c: usize) -> Option<f64> {
    Some(
        (vertices.get(2 * b)? - vertices.get(2 * a)?)
            * (vertices.get(2 * c + 1)? - vertices.get(2 * a + 1)?)
            - (vertices.get(2 * b + 1)? - vertices.get(2 * a + 1)?)
                * (vertices.get(2 * c)? - vertices.get(2 * a)?),
    )
}

/// 删除内部顶点的单环重连（保留轮廓边界；关键形状翻转时拒绝）。
pub fn remove_interior(mesh: &Value, vertex: usize) -> Result<Value, String> {
    let n = vertex_count(mesh)?;
    if vertex >= n {
        return Err("顶点序号超出范围".into());
    }
    let base = array_numbers(&mesh["vertices"]).ok_or("网格顶点无效")?;
    let indices = mesh
        .get("indices")
        .and_then(Value::as_array)
        .cloned()
        .ok_or("网格缺少 indices")?;
    let keyforms: Vec<Vec<f64>> = mesh
        .get("keyforms")
        .and_then(|value| value.get("vertices"))
        .and_then(Value::as_array)
        .map(|shapes| {
            shapes
                .iter()
                .filter_map(array_numbers)
                .filter(|shape| shape.len() == base.len())
                .collect()
        })
        .unwrap_or_default();

    let mut kept: Vec<Value> = Vec::new();
    let mut edges: BTreeMap<usize, Vec<usize>> = BTreeMap::new();
    let mut winding: Option<f64> = None;
    for tri in indices.chunks_exact(3) {
        let Some(triangle) = parse_triangle(tri) else {
            return Err("网格面顶点索引无效".into());
        };
        if !triangle.contains(&vertex) {
            kept.extend(tri.iter().cloned());
            continue;
        }
        let others: Vec<usize> = triangle
            .into_iter()
            .filter(|value| *value != vertex)
            .collect();
        if others.len() != 2 || others[0] == others[1] {
            return Err("当前点附近存在退化面".into());
        }
        if winding.is_none() {
            winding = triangle_area(&base, triangle[0], triangle[1], triangle[2]).map(f64::signum);
        }
        edges.entry(others[0]).or_default().push(others[1]);
        edges.entry(others[1]).or_default().push(others[0]);
    }
    if edges.len() < 3 || edges.values().any(|neighbors| neighbors.len() != 2) {
        return Err("仅可删除内部顶点，请保留轮廓和接缝。".into());
    }
    let Some(&start) = edges.keys().next() else {
        return Err("当前点没有可重连的邻接顶点".into());
    };
    let mut ring = vec![start];
    while ring.len() < edges.len() {
        let current = *ring.last().unwrap_or(&start);
        let next = edges
            .get(&current)
            .and_then(|neighbors| neighbors.iter().find(|v| !ring.contains(v)));
        let Some(&next) = next else {
            return Err("顶点连接了多块网格，无法安全删除".into());
        };
        ring.push(next);
    }
    let closes = edges
        .get(&ring[0])
        .is_some_and(|neighbors| neighbors.contains(&ring[ring.len() - 1]));
    if !closes {
        return Err("轮廓未闭合".into());
    }
    let winding = winding.unwrap_or(1.0);
    let orientation =
        triangle_area(&base, vertex, ring[0], ring[1]).map(f64::signum).unwrap_or(1.0);
    if orientation != winding {
        ring.reverse();
    }
    while ring.len() >= 3 {
        let mut ear_found = false;
        let len = ring.len();
        for j in 0..len {
            let a = ring[(j + len - 1) % len];
            let b = ring[j];
            let c = ring[(j + 1) % len];
            let Some(area) = triangle_area(&base, a, b, c) else {
                continue;
            };
            if winding * area < 1e-6 {
                continue;
            }
            let contains = ring.iter().any(|&other| {
                if other == a || other == b || other == c {
                    return false;
                }
                triangle_area(&base, a, b, other).is_none_or(|v| winding * v >= 0.0)
                    && triangle_area(&base, b, c, other).is_none_or(|v| winding * v >= 0.0)
                    && triangle_area(&base, c, a, other).is_none_or(|v| winding * v >= 0.0)
            });
            if contains {
                continue;
            }
            if keyforms.iter().any(|shape| {
                triangle_area(shape, a, b, c).is_none_or(|v| winding * v < 1e-6)
            }) {
                continue;
            }
            kept.extend([Value::from(a as u64), Value::from(b as u64), Value::from(c as u64)]);
            ring.remove(j);
            ear_found = true;
            break;
        }
        if !ear_found {
            return Err("删除将导致关键形状翻转，请先调整邻接顶点。".into());
        }
    }

    let mut out = mesh.clone();
    let mapped: Vec<Value> = kept
        .into_iter()
        .map(|value| {
            let index = value.as_u64().unwrap_or(0) as usize;
            Value::from(if index > vertex { index - 1 } else { index } as u64)
        })
        .collect();
    out["indices"] = Value::Array(mapped);
    let remove_pair = |array: &Value| -> Result<Value, String> {
        let mut values = array_numbers(array).ok_or("网格数组包含非数值")?;
        if values.len() != n * 2 || vertex * 2 + 1 >= values.len() {
            return Err("网格数组长度不一致".into());
        }
        values.drain(vertex * 2..=vertex * 2 + 1);
        Ok(serde_json::json!(values))
    };
    out["vertices"] = remove_pair(&mesh["vertices"])?;
    if let Some(uvs) = mesh.get("uvs").filter(|value| !value.is_null()) {
        out["uvs"] = remove_pair(uvs)?;
    }
    if let Some(keyforms) = mesh.get("keyforms").filter(|value| !value.is_null()) {
        let mut keyforms = keyforms.clone();
        if let Some(shapes) = keyforms.get("vertices").and_then(Value::as_array) {
            let mut updated = Vec::with_capacity(shapes.len());
            for shape in shapes {
                updated.push(remove_pair(shape)?);
            }
            keyforms["vertices"] = Value::Array(updated);
        }
        out["keyforms"] = keyforms;
    }
    if let Some(skinning) = mesh.get("skinning").filter(|value| !value.is_null())
        && let Some(rows) = skinning.get("weights").and_then(Value::as_array)
        && rows.len() == n
    {
        let mut weights: Vec<Value> = rows.clone();
        weights.remove(vertex);
        let mut skinning = skinning.clone();
        skinning["weights"] = Value::Array(weights);
        out["skinning"] = skinning;
    }
    Ok(out)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn refine_adds_barycentre_uv_keyform_and_weights() {
        let mesh = serde_json::json!({
            "id":"eye",
            "vertices":[0,0,6,0,0,6],
            "uvs":[0,0,1,0,0,1],
            "indices":[0,1,2],
            "keyforms":{"axes":[["X",[1]]],"vertices":[[3,0,9,0,3,6]]},
            "skinning":{"weights":[[0.2],[0.4],[0.6]]}
        });
        let refined = refine(&mesh, 1).unwrap();
        assert_eq!(refined["vertices"].as_array().unwrap().len(), 8);
        assert_eq!(refined["vertices"][6], serde_json::json!(2.0));
        assert_eq!(refined["vertices"][7], serde_json::json!(2.0));
        assert!((refined["uvs"][6].as_f64().unwrap() - 1.0 / 3.0).abs() < 1e-6);
        assert_eq!(refined["keyforms"]["vertices"][0][6], serde_json::json!(5.0));
        assert_eq!(refined["indices"].as_array().unwrap().len(), 9);
        assert!((refined["skinning"]["weights"][3][0].as_f64().unwrap() - 0.4).abs() < 1e-6);
        // 原网格不被修改
        assert_eq!(mesh["vertices"].as_array().unwrap().len(), 6);
        assert!(refine(&mesh, 3).is_err());
    }

    #[test]
    fn refine_multi_triangle_assigns_distinct_indices_and_weights() {
        let mesh = serde_json::json!({
            "id": "quad",
            "vertices": [0, 0, 6, 0, 6, 6, 0, 6],
            "uvs": [0, 0, 1, 0, 1, 1, 0, 1],
            "indices": [0, 1, 2, 0, 2, 3],
            "skinning": {"weights": [[1.0, 0.0], [0.5, 0.5], [0.0, 1.0], [0.5, 0.5]]}
        });
        let refined = refine(&mesh, 0).unwrap();
        // 4 original + 2 barycentres = 6 vertices (12 floats)
        assert_eq!(refined["vertices"].as_array().unwrap().len(), 12);
        let indices: Vec<u64> = refined["indices"]
            .as_array()
            .unwrap()
            .iter()
            .map(|v| v.as_u64().unwrap())
            .collect();
        assert_eq!(indices.len(), 18);
        assert!(indices.contains(&4) && indices.contains(&5));
        let weights = refined["skinning"]["weights"].as_array().unwrap();
        assert_eq!(weights.len(), 6);
        for row in weights {
            let sum: f64 = row.as_array().unwrap().iter().map(|v| v.as_f64().unwrap()).sum();
            assert!((sum - 1.0).abs() < 1e-6, "weight row sum={sum}");
        }
    }

    #[test]
    fn remove_interior_reconnects_ring_and_rejects_boundary() {
        // 正方形中心点形成的 4 个三角形
        let mesh = serde_json::json!({
            "id":"patch",
            "vertices":[0,0,10,0,10,10,0,10,5,5],
            "indices":[0,1,4,1,2,4,2,3,4,3,0,4]
        });
        let removed = remove_interior(&mesh, 4).unwrap();
        assert_eq!(removed["vertices"].as_array().unwrap().len(), 8);
        assert_eq!(removed["indices"].as_array().unwrap().len(), 6);
        assert!(remove_interior(&mesh, 0).is_err());
        assert!(remove_interior(&mesh, 9).is_err());
    }

    #[test]
    fn remove_interior_refuses_keyform_flip() {
        let mesh = serde_json::json!({
            "id":"patch",
            "vertices":[0,0,10,0,10,10,0,10,5,5],
            "indices":[0,1,4,1,2,4,2,3,4,3,0,4],
            "keyforms":{"vertices":[[0,0,10,10,10,0,0,10,5,5]]}
        });
        assert!(remove_interior(&mesh, 4).is_err());
    }
}
