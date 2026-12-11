import os
from flask import Flask, jsonify, request, send_from_directory
import psycopg2
from psycopg2.extras import RealDictCursor

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
app = Flask(__name__, static_folder=BASE_DIR, static_url_path="")

DB_CONFIG = {
    "host": "localhost",
    "port": 5432,
    "dbname": "bduni",
    "user": "beto",
    "password": "123456",
}


def get_conn():
    return psycopg2.connect(**DB_CONFIG, cursor_factory=RealDictCursor)


def get_or_create_categoria(cur, nombre_cat):
    nombre_limpio = (nombre_cat or "General").strip()
    cur.execute(
        "SELECT id_categoria FROM categoria WHERE LOWER(nombre) = LOWER(%s) LIMIT 1;",
        (nombre_limpio,),
    )
    row = cur.fetchone()
    if row:
        return row["id_categoria"]
    cur.execute(
        "INSERT INTO categoria (nombre) VALUES (%s) RETURNING id_categoria;",
        (nombre_limpio,),
    )
    return cur.fetchone()["id_categoria"]


@app.route("/")
def index():
    return send_from_directory(BASE_DIR, "index.html")


@app.route("/api/medicamentos", methods=["GET"])
def listar_medicamentos():
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT
                    m.id_medicamento AS id,
                    m.nombre AS name,
                    COALESCE(m.principio_activo, '') AS active,
                    m.precio::float AS price,
                    m.stock AS stock,
                    m.id_categoria AS id_categoria,
                    COALESCE(c.nombre, 'General') AS category
                FROM medicamento m
                LEFT JOIN categoria c ON m.id_categoria = c.id_categoria
                ORDER BY m.id_medicamento DESC;
            """)
            return jsonify(cur.fetchall())


@app.route("/api/medicamentos", methods=["POST"])
def crear_medicamento():
    data = request.get_json(force=True)
    with get_conn() as conn:
        with conn.cursor() as cur:
            id_cat = get_or_create_categoria(cur, data.get("category"))
            cur.execute("""
                INSERT INTO medicamento (nombre, principio_activo, precio, stock, id_categoria)
                VALUES (%s, %s, %s, %s, %s)
                RETURNING id_medicamento AS id;
            """, (
                data["name"].strip(),
                data.get("active", "").strip(),
                float(data["price"]),
                int(data["stock"]),
                id_cat,
            ))
            new_id = cur.fetchone()["id"]
            return jsonify({"id": new_id}), 201


@app.route("/api/medicamentos/<int:med_id>", methods=["PUT"])
def actualizar_medicamento(med_id):
    data = request.get_json(force=True)
    with get_conn() as conn:
        with conn.cursor() as cur:
            id_cat = get_or_create_categoria(cur, data.get("category"))
            cur.execute("""
                UPDATE medicamento
                SET nombre = %s,
                    principio_activo = %s,
                    precio = %s,
                    stock = %s,
                    id_categoria = %s
                WHERE id_medicamento = %s;
            """, (
                data["name"].strip(),
                data.get("active", "").strip(),
                float(data["price"]),
                int(data["stock"]),
                id_cat,
                med_id,
            ))
            return jsonify({"ok": True})


@app.route("/api/medicamentos/<int:med_id>", methods=["DELETE"])
def eliminar_medicamento(med_id):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM medicamento WHERE id_medicamento = %s;", (med_id,))
            return jsonify({"ok": True})


@app.route("/api/ventas", methods=["GET"])
def listar_ventas():
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT
                    v.id_venta,
                    TO_CHAR(v.fecha, 'YYYY-MM-DD HH24:MI') AS fecha,
                    v.total::float AS total,
                    COALESCE(u.nombre, 'Sin usuario') AS usuario_nombre,
                    COALESCE(u.correo, '') AS usuario_correo,
                    COALESCE(u.rol, 'cliente') AS usuario_rol
                FROM venta v
                LEFT JOIN usuario u ON v.id_usuario = u.id_usuario
                ORDER BY v.id_venta DESC
                LIMIT 30;
            """)
            return jsonify(cur.fetchall())


@app.route("/api/ventas", methods=["POST"])
def registrar_venta():
    data = request.get_json(force=True)
    items = data.get("items", [])
    total = float(data.get("total", 0))
    if not items:
        return jsonify({"error": "Carrito vacio"}), 400

    with get_conn() as conn:
        with conn.cursor() as cur:
            for item in items:
                med_id = int(item["id"])
                cant = int(item["quantity"])
                cur.execute(
                    "SELECT stock, nombre FROM medicamento WHERE id_medicamento = %s FOR UPDATE;",
                    (med_id,),
                )
                row = cur.fetchone()
                if not row or row["stock"] < cant:
                    conn.rollback()
                    return jsonify({
                        "error": f"Stock insuficiente para {row['nombre'] if row else 'medicamento'}"
                    }), 400
                cur.execute(
                    "UPDATE medicamento SET stock = stock - %s WHERE id_medicamento = %s;",
                    (cant, med_id),
                )

            cur.execute("SELECT id_usuario FROM usuario ORDER BY id_usuario ASC LIMIT 1;")
            user_row = cur.fetchone()
            id_usuario = user_row["id_usuario"] if user_row else None

            cur.execute(
                "INSERT INTO venta (total, id_usuario) VALUES (%s, %s) RETURNING id_venta, TO_CHAR(fecha, 'YYYY-MM-DD HH24:MI') AS fecha;",
                (total, id_usuario),
            )
            venta_creada = cur.fetchone()
            return jsonify({
                "id_venta": venta_creada["id_venta"],
                "fecha": venta_creada["fecha"],
                "total": total,
            }), 201


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)