from flask import Flask, jsonify, request
from sqlalchemy import create_engine, text
import os

app = Flask(__name__)

database_url = os.getenv(
    'DATABASE_URL',
    'postgresql://aryon:aryon@localhost:5432/aryondb?sslmode=disable',
)
engine = create_engine(database_url)

DESCENDANTS_SQL = text("""
    WITH RECURSIVE subtree AS (
        SELECT id FROM nodes WHERE id = :root_id
        UNION ALL
        SELECT n.id FROM nodes n
        INNER JOIN subtree s ON n.parent_id = s.id
    )
    SELECT id FROM subtree
""")

FETCH_SUBTREE_SQL = text("""
    WITH RECURSIVE subtree AS (
        SELECT id, type, parent_id, position
        FROM nodes WHERE id = :node_id
        UNION ALL
        SELECT n.id, n.type, n.parent_id, n.position
        FROM nodes n
        INNER JOIN subtree s ON n.parent_id = s.id
    )
    SELECT id, type, parent_id, position FROM subtree
""")

UPSERT_NODE_SQL = text("""
    INSERT INTO nodes (id, type, parent_id, position)
    VALUES (:id, :type, :parent_id, :position)
    ON CONFLICT (id) DO UPDATE SET
        type = EXCLUDED.type,
        parent_id = EXCLUDED.parent_id,
        position = EXCLUDED.position
""")


def flatten_hierarchy(node, parent_id=None, position=0, rows=None, seen=None):
    if rows is None:
        rows = []
        seen = set()

    node_id = node['id']
    if node_id in seen:
        raise ValueError(f'duplicate node id: {node_id}')
    seen.add(node_id)

    rows.append({
        'id': node_id,
        'type': node['type'],
        'parent_id': parent_id,
        'position': position,
    })

    for idx, child in enumerate(node.get('children', [])):
        flatten_hierarchy(child, node_id, idx, rows, seen)

    return rows


def build_tree(rows, root_id):
    nodes = {
        row.id: {
            'id': row.id,
            'type': row.type,
            'children': [],
            '_position': row.position,
        }
        for row in rows
    }

    for row in rows:
        if row.id == root_id:
            continue
        nodes[row.parent_id]['children'].append(nodes[row.id])

    for node in nodes.values():
        node['children'].sort(key=lambda child: child['_position'])
        del node['_position']

    return nodes[root_id]


@app.route('/tenants')
def get_tenants():
    try:
        with engine.connect() as conn:
            result = conn.execute(text('SELECT tenant_id, tenant_name FROM tenants'))
            tenants = [dict(row._mapping) for row in result]
            return jsonify(tenants)
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/hierarchy', methods=['POST'])
def store_hierarchy():
    hierarchy = request.get_json(silent=True)
    if not hierarchy or 'id' not in hierarchy:
        return jsonify({'error': 'invalid hierarchy payload'}), 400

    try:
        rows = flatten_hierarchy(hierarchy)
    except ValueError as e:
        return jsonify({'error': str(e)}), 400

    root_id = hierarchy['id']
    posted_ids = {row['id'] for row in rows}

    try:
        with engine.begin() as conn:
            existing = conn.execute(DESCENDANTS_SQL, {'root_id': root_id})
            old_ids = {row.id for row in existing}

            for row in rows:
                conn.execute(UPSERT_NODE_SQL, row)

            removed_ids = old_ids - posted_ids
            if removed_ids:
                conn.execute(
                    text('DELETE FROM nodes WHERE id = ANY(:ids)'),
                    {'ids': list(removed_ids)},
                )
    except Exception as e:
        return jsonify({'error': str(e)}), 500

    return '', 200


@app.route('/hierarchy/<int:node_id>')
def fetch_hierarchy(node_id):
    try:
        with engine.connect() as conn:
            result = conn.execute(FETCH_SUBTREE_SQL, {'node_id': node_id})
            rows = result.fetchall()
    except Exception as e:
        return jsonify({'error': str(e)}), 500

    if not rows:
        return jsonify({'error': 'node not found'}), 404

    return jsonify(build_tree(rows, node_id))


if __name__ == '__main__':
    app.run(host='0.0.0.0', port=8081)
