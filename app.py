"""
Catálogo de Belleza y Detalles - Flask
Ejecutar:  python app.py   ->  http://127.0.0.1:5000
Admin por defecto: usuario "admin" / contraseña "admin123" (cámbiala en el panel)
Incluye: catálogo animado, carrito de compras, pago con Yape / Plin (QR + comprobante),
gestión de pedidos y configuración de la tienda.
"""
import os
import sqlite3
import time
import uuid
from datetime import datetime
from functools import wraps
from urllib.parse import quote

from flask import (Flask, abort, flash, g, jsonify, redirect, render_template,
                   request, send_from_directory, session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "catalogo.db")
UPLOAD_DIR = os.path.join(BASE_DIR, "static", "uploads")
PAGOS_DIR = os.path.join(BASE_DIR, "static", "pagos")
COMPROBANTES_DIR = os.path.join(BASE_DIR, "privado", "comprobantes")  # no público
ALLOWED_EXT = {"png", "jpg", "jpeg", "webp", "gif", "svg"}
ALLOWED_COMPROBANTE = {"png", "jpg", "jpeg", "webp", "pdf"}

METODOS_PAGO = {"yape": "Yape", "plin": "Plin"}
ESTADOS_PEDIDO = {
    "pendiente": "Pendiente de verificación",
    "pagado": "Pago confirmado",
    "enviado": "En camino",
    "entregado": "Entregado",
    "cancelado": "Cancelado",
}
CONFIG_DEFECTO = {
    "nombre_tienda": "Belleza & Detalles",
    "whatsapp": "",           # ej. 51987654321 (con código de país, sin +)
    "numero_yape": "",        # opcional, se muestra debajo del QR
    "numero_plin": "",
    "qr_yape": "qr_yape.png",
    "qr_plin": "qr_plin.png",
    "costo_envio": "0",
    "mensaje_pago": "Escanea el QR desde tu app y paga el monto exacto. Te confirmaremos por WhatsApp.",
}

CATEGORIAS = ["Maquillaje", "Cuidado de la piel", "Perfumes", "Cabello",
              "Uñas", "Detalles y regalos", "Accesorios"]
ANIMACIONES = {
    "flotar": "Flotar",
    "latido": "Latido",
    "girar": "Giro 3D",
    "brillo": "Brillo",
    "balanceo": "Balanceo",
    "ninguna": "Sin animación",
}

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "cambia-esta-clave-secreta")
app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024  # 5 MB por imagen
for _d in (UPLOAD_DIR, PAGOS_DIR, COMPROBANTES_DIR):
    os.makedirs(_d, exist_ok=True)


# ----------------------------------------------------------------- Base de datos
def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
    return g.db


@app.teardown_appcontext
def close_db(_exc):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def ahora():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def registrar_cambio(db, accion, producto_id, nombre):
    db.execute("INSERT INTO cambios (accion, producto_id, nombre, ts) VALUES (?,?,?,?)",
               (accion, producto_id, nombre, time.time()))


def init_db():
    db = sqlite3.connect(DB_PATH)
    db.executescript("""
    CREATE TABLE IF NOT EXISTS admins (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        usuario TEXT UNIQUE NOT NULL,
        password TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS productos (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        nombre TEXT NOT NULL,
        descripcion TEXT,
        categoria TEXT,
        precio REAL NOT NULL,
        precio_promo REAL,
        en_promocion INTEGER DEFAULT 0,
        stock INTEGER DEFAULT 0,
        destacado INTEGER DEFAULT 0,
        activo INTEGER DEFAULT 1,
        animacion TEXT DEFAULT 'flotar',
        imagen TEXT,
        creado TEXT,
        actualizado TEXT
    );
    CREATE TABLE IF NOT EXISTS cambios (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        accion TEXT, producto_id INTEGER, nombre TEXT, ts REAL
    );
    CREATE TABLE IF NOT EXISTS config (
        clave TEXT PRIMARY KEY, valor TEXT
    );
    CREATE TABLE IF NOT EXISTS pedidos (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        codigo TEXT UNIQUE NOT NULL,
        cliente TEXT NOT NULL,
        telefono TEXT NOT NULL,
        entrega TEXT,
        direccion TEXT,
        nota TEXT,
        metodo_pago TEXT NOT NULL,
        nro_operacion TEXT,
        comprobante TEXT,
        subtotal REAL NOT NULL,
        envio REAL DEFAULT 0,
        total REAL NOT NULL,
        estado TEXT DEFAULT 'pendiente',
        stock_descontado INTEGER DEFAULT 0,
        creado TEXT,
        actualizado TEXT
    );
    CREATE TABLE IF NOT EXISTS pedido_items (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        pedido_id INTEGER NOT NULL REFERENCES pedidos(id) ON DELETE CASCADE,
        producto_id INTEGER,
        nombre TEXT NOT NULL,
        imagen TEXT,
        precio_unit REAL NOT NULL,
        cantidad INTEGER NOT NULL,
        subtotal REAL NOT NULL
    );
    """)
    for k, v in CONFIG_DEFECTO.items():
        db.execute("INSERT OR IGNORE INTO config (clave, valor) VALUES (?,?)", (k, v))
    # actualiza el mensaje antiguo en bases de datos ya creadas
    db.execute("UPDATE config SET valor=? WHERE clave='mensaje_pago' AND valor=?",
               (CONFIG_DEFECTO["mensaje_pago"], "Escanea el QR, paga el monto exacto y adjunta la captura de tu pago."))
    if not db.execute("SELECT 1 FROM admins").fetchone():
        db.execute("INSERT INTO admins (usuario, password) VALUES (?,?)",
                   ("admin", generate_password_hash("admin123")))
    if not db.execute("SELECT 1 FROM productos").fetchone():
        demo = [
            ("Labial Mate Rosa Pasión", "Labial de larga duración, acabado mate aterciopelado.",
             "Maquillaje", 35.90, 25.90, 1, 20, 1, "latido", "demo/labial.svg"),
            ("Perfume Flor de Seda 50ml", "Fragancia floral con notas de jazmín y vainilla.",
             "Perfumes", 149.00, None, 0, 8, 1, "brillo", "demo/perfume.svg"),
            ("Sérum Facial Vitamina C", "Ilumina y unifica el tono de la piel.",
             "Cuidado de la piel", 79.90, 59.90, 1, 15, 0, "flotar", "demo/serum.svg"),
            ("Set de Esmaltes Pastel x6", "Seis tonos pastel de secado rápido.",
             "Uñas", 45.00, None, 0, 30, 0, "balanceo", "demo/esmaltes.svg"),
            ("Caja Regalo Detalle Amor", "Caja sorpresa con rosas, chocolates y tarjeta.",
             "Detalles y regalos", 89.00, 69.00, 1, 10, 1, "girar", "demo/regalo.svg"),
            ("Paleta de Sombras Nude", "12 tonos neutros mate y satinados.",
             "Maquillaje", 65.00, None, 0, 12, 0, "flotar", "demo/paleta.svg"),
        ]
        for d in demo:
            db.execute("""INSERT INTO productos (nombre, descripcion, categoria, precio, precio_promo,
                          en_promocion, stock, destacado, animacion, imagen, creado, actualizado)
                          VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""", (*d, ahora(), ahora()))
    db.commit()
    db.close()


# ----------------------------------------------------------------- Utilidades
def login_requerido(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        if not session.get("admin_id"):
            flash("Inicia sesión como administrador para continuar.", "warning")
            return redirect(url_for("login", next=request.path))
        return f(*args, **kwargs)
    return wrapper


def archivo_permitido(nombre):
    return "." in nombre and nombre.rsplit(".", 1)[1].lower() in ALLOWED_EXT


def guardar_imagen(file_storage):
    if not file_storage or not file_storage.filename:
        return None
    if not archivo_permitido(file_storage.filename):
        raise ValueError("Formato de imagen no permitido (usa png, jpg, jpeg, webp, gif o svg).")
    ext = secure_filename(file_storage.filename).rsplit(".", 1)[1].lower()
    nombre = f"{uuid.uuid4().hex}.{ext}"
    file_storage.save(os.path.join(UPLOAD_DIR, nombre))
    return nombre


def borrar_imagen(nombre):
    if nombre and not nombre.startswith("demo/"):
        ruta = os.path.join(UPLOAD_DIR, nombre)
        if os.path.exists(ruta):
            os.remove(ruta)


def to_float(valor):
    try:
        return round(float(str(valor).replace(",", ".")), 2) if str(valor).strip() else None
    except ValueError:
        return None


def producto_a_dict(p):
    d = dict(p)
    d["imagen_url"] = url_for("static", filename=f"uploads/{p['imagen']}") if p["imagen"] \
        else url_for("static", filename="img/sin-imagen.svg")
    d["descuento"] = 0
    if p["en_promocion"] and p["precio_promo"] and p["precio"]:
        d["descuento"] = round(100 - (p["precio_promo"] / p["precio"]) * 100)
    return d


def precio_final(p):
    if p["en_promocion"] and p["precio_promo"]:
        return float(p["precio_promo"])
    return float(p["precio"])


def get_config():
    if "config" not in g:
        filas = get_db().execute("SELECT clave, valor FROM config").fetchall()
        g.config = {**CONFIG_DEFECTO, **{f["clave"]: f["valor"] for f in filas}}
    return g.config


def obtener_carrito():
    """Devuelve (items, subtotal, cantidad_total) con precios actuales de la BD."""
    carrito = session.get("carrito", {})
    if not carrito:
        return [], 0.0, 0
    db = get_db()
    items, subtotal, total_cant, limpio = [], 0.0, 0, {}
    for pid, cant in carrito.items():
        p = db.execute("SELECT * FROM productos WHERE id=? AND activo=1", (int(pid),)).fetchone()
        if not p:
            continue  # producto eliminado u oculto: se retira del carrito
        stock = p["stock"] or 0
        cant = max(1, min(int(cant), stock)) if stock > 0 else 0
        if cant == 0:
            continue
        limpio[pid] = cant
        pu = precio_final(p)
        d = producto_a_dict(p)
        d.update(cantidad=cant, precio_unit=pu, subtotal=round(pu * cant, 2))
        items.append(d)
        subtotal += pu * cant
        total_cant += cant
    if limpio != carrito:
        session["carrito"] = limpio
    return items, round(subtotal, 2), total_cant


def guardar_archivo(file_storage, carpeta, permitidos):
    if not file_storage or not file_storage.filename:
        return None
    nombre = secure_filename(file_storage.filename)
    if "." not in nombre or nombre.rsplit(".", 1)[1].lower() not in permitidos:
        raise ValueError("Formato no permitido. Usa: " + ", ".join(sorted(permitidos)) + ".")
    ext = nombre.rsplit(".", 1)[1].lower()
    final = f"{uuid.uuid4().hex}.{ext}"
    file_storage.save(os.path.join(carpeta, final))
    return final


def ajustar_stock(db, pedido_id, signo):
    """signo=-1 descuenta stock (pago confirmado); +1 lo devuelve (cancelación)."""
    for it in db.execute("SELECT producto_id, cantidad FROM pedido_items WHERE pedido_id=?", (pedido_id,)):
        if it["producto_id"]:
            db.execute("UPDATE productos SET stock = MAX(0, stock + ?), actualizado=? WHERE id=?",
                       (signo * it["cantidad"], ahora(), it["producto_id"]))
            p = db.execute("SELECT nombre FROM productos WHERE id=?", (it["producto_id"],)).fetchone()
            if p:
                registrar_cambio(db, "actualizado", it["producto_id"], p["nombre"])


@app.context_processor
def inyectar_globales():
    carrito = session.get("carrito", {})
    return {"anio": datetime.now().year, "es_admin": bool(session.get("admin_id")),
            "carrito_cant": sum(int(c) for c in carrito.values()),
            "cfg": get_config(), "ESTADOS": ESTADOS_PEDIDO, "METODOS": METODOS_PAGO}


# ----------------------------------------------------------------- Público
@app.route("/")
def index():
    db = get_db()
    q = request.args.get("q", "").strip()
    cat = request.args.get("categoria", "").strip()
    solo_promo = request.args.get("promo") == "1"
    sql = "SELECT * FROM productos WHERE activo = 1"
    params = []
    if q:
        sql += " AND (nombre LIKE ? OR descripcion LIKE ?)"
        params += [f"%{q}%", f"%{q}%"]
    if cat:
        sql += " AND categoria = ?"
        params.append(cat)
    if solo_promo:
        sql += " AND en_promocion = 1"
    sql += " ORDER BY destacado DESC, actualizado DESC"
    productos = [producto_a_dict(p) for p in db.execute(sql, params).fetchall()]
    ultimo = db.execute("SELECT COALESCE(MAX(id),0) FROM cambios").fetchone()[0]
    return render_template("index.html", productos=productos, categorias=CATEGORIAS,
                           q=q, cat=cat, solo_promo=solo_promo, ultimo_cambio=ultimo)


@app.route("/producto/<int:pid>")
def detalle(pid):
    p = get_db().execute("SELECT * FROM productos WHERE id=? AND activo=1", (pid,)).fetchone()
    if not p:
        abort(404)
    return render_template("detalle.html", p=producto_a_dict(p))


@app.route("/api/cambios")
def api_cambios():
    """El catálogo consulta esta ruta cada pocos segundos para avisar al usuario
    cuando un producto fue agregado, actualizado o eliminado."""
    desde = request.args.get("desde", 0, type=int)
    db = get_db()
    filas = db.execute("SELECT * FROM cambios WHERE id > ? ORDER BY id", (desde,)).fetchall()
    cambios = []
    for c in filas:
        item = {"id": c["id"], "accion": c["accion"], "nombre": c["nombre"],
                "producto_id": c["producto_id"], "producto": None}
        if c["accion"] != "eliminado":
            p = db.execute("SELECT * FROM productos WHERE id=?", (c["producto_id"],)).fetchone()
            if p:
                item["producto"] = producto_a_dict(p)
        cambios.append(item)
    ultimo = filas[-1]["id"] if filas else desde
    return jsonify({"ultimo": ultimo, "cambios": cambios})


@app.route("/api/producto/<int:pid>/card")
def api_card(pid):
    p = get_db().execute("SELECT * FROM productos WHERE id=?", (pid,)).fetchone()
    if not p or not p["activo"]:
        return "", 404
    return render_template("_card.html", p=producto_a_dict(p), recien=True)


# ----------------------------------------------------------------- Carrito
@app.route("/carrito/agregar", methods=["POST"])
def carrito_agregar():
    datos = request.get_json(silent=True) or request.form
    pid = str(int(datos.get("id", 0)))
    cant = max(1, int(datos.get("cantidad", 1) or 1))
    p = get_db().execute("SELECT * FROM productos WHERE id=? AND activo=1", (pid,)).fetchone()
    es_ajax = request.is_json
    if not p:
        return (jsonify(ok=False, msg="Producto no disponible."), 404) if es_ajax else abort(404)
    carrito = session.get("carrito", {})
    nueva = carrito.get(pid, 0) + cant
    stock = p["stock"] or 0
    if stock <= 0:
        msg, ok = "Producto agotado.", False
    elif nueva > stock:
        carrito[pid] = stock
        msg, ok = f"Solo hay {stock} unidades disponibles; se ajustó tu carrito.", True
    else:
        carrito[pid] = nueva
        msg, ok = f"«{p['nombre']}» agregado al carrito.", True
    session["carrito"] = carrito
    total = sum(carrito.values())
    if es_ajax:
        return jsonify(ok=ok, msg=msg, cantidad=total)
    flash(msg, "success" if ok else "warning")
    return redirect(request.referrer or url_for("ver_carrito"))


@app.route("/carrito")
def ver_carrito():
    items, subtotal, cant = obtener_carrito()
    envio = to_float(get_config()["costo_envio"]) or 0.0
    return render_template("carrito.html", items=items, subtotal=subtotal, cant=cant, envio=envio)


@app.route("/carrito/actualizar", methods=["POST"])
def carrito_actualizar():
    carrito = session.get("carrito", {})
    pid = request.form.get("id", "")
    cant = request.form.get("cantidad", type=int)
    if cant is None:
        cant = request.form.get("cantidad_input", type=int)
    if pid in carrito and cant is not None:
        if cant <= 0:
            carrito.pop(pid)
        else:
            carrito[pid] = cant
        session["carrito"] = carrito
    obtener_carrito()  # normaliza contra stock
    return redirect(url_for("ver_carrito"))


@app.route("/carrito/quitar/<pid>", methods=["POST"])
def carrito_quitar(pid):
    carrito = session.get("carrito", {})
    carrito.pop(pid, None)
    session["carrito"] = carrito
    flash("Producto retirado del carrito.", "info")
    return redirect(url_for("ver_carrito"))


@app.route("/carrito/vaciar", methods=["POST"])
def carrito_vaciar():
    session.pop("carrito", None)
    flash("Carrito vaciado.", "info")
    return redirect(url_for("ver_carrito"))


# ----------------------------------------------------------------- Pago y pedidos
@app.route("/checkout", methods=["GET", "POST"])
def checkout():
    items, subtotal, cant = obtener_carrito()
    if not items:
        flash("Tu carrito está vacío.", "warning")
        return redirect(url_for("index"))
    cfg = get_config()
    envio_base = to_float(cfg["costo_envio"]) or 0.0
    form = request.form
    if request.method == "POST":
        errores = []
        cliente = form.get("cliente", "").strip()
        telefono = form.get("telefono", "").strip()
        entrega = "delivery"  # tienda virtual: siempre delivery
        direccion = form.get("direccion", "").strip()
        metodo = form.get("metodo_pago", "")
        nro_op, comprobante = "", None
        if len(cliente) < 3:
            errores.append("Ingresa tu nombre completo.")
        if not telefono.replace(" ", "").isdigit() or len(telefono.replace(" ", "")) < 9:
            errores.append("Ingresa un número de celular válido (9 dígitos).")
        if len(direccion) < 5:
            errores.append("Ingresa la dirección de entrega.")
        if metodo not in METODOS_PAGO:
            errores.append("Selecciona Yape o Plin como método de pago.")
        if errores:
            for e in errores:
                flash(e, "danger")
        else:
            envio = envio_base
            total = round(subtotal + envio, 2)
            db = get_db()
            codigo = "PED-" + uuid.uuid4().hex[:6].upper()
            cur = db.execute("""INSERT INTO pedidos (codigo, cliente, telefono, entrega, direccion, nota,
                                metodo_pago, nro_operacion, comprobante, subtotal, envio, total, estado,
                                creado, actualizado) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                             (codigo, cliente, telefono, entrega, direccion, form.get("nota", "").strip(),
                              metodo, nro_op, comprobante, subtotal, envio, total, "pendiente", ahora(), ahora()))
            for it in items:
                db.execute("""INSERT INTO pedido_items (pedido_id, producto_id, nombre, imagen, precio_unit,
                              cantidad, subtotal) VALUES (?,?,?,?,?,?,?)""",
                           (cur.lastrowid, it["id"], it["nombre"], it["imagen"], it["precio_unit"],
                            it["cantidad"], it["subtotal"]))
            db.commit()
            session.pop("carrito", None)
            mis = session.get("mis_pedidos", [])
            session["mis_pedidos"] = (mis + [codigo])[-20:]
            return redirect(url_for("ver_pedido", codigo=codigo, nuevo=1))
    return render_template("checkout.html", items=items, subtotal=subtotal, envio=envio_base,
                           form=form)


@app.route("/pedido/<codigo>")
def ver_pedido(codigo):
    db = get_db()
    ped = db.execute("SELECT * FROM pedidos WHERE codigo=?", (codigo.upper(),)).fetchone()
    if not ped:
        abort(404)
    items = db.execute("SELECT * FROM pedido_items WHERE pedido_id=?", (ped["id"],)).fetchall()
    cfg = get_config()
    wa = None
    if cfg["whatsapp"]:
        txt = (f"Hola {cfg['nombre_tienda']}, realicé el pedido {ped['codigo']} por S/ {ped['total']:.2f} "
               f"pagado con {METODOS_PAGO.get(ped['metodo_pago'], '')}. Mi nombre es {ped['cliente']}.")
        wa = f"https://wa.me/{cfg['whatsapp']}?text={quote(txt)}"
    return render_template("pedido.html", ped=ped, items=items, wa=wa,
                           nuevo=request.args.get("nuevo") == "1")


@app.route("/api/pedido/<codigo>/estado")
def api_estado_pedido(codigo):
    ped = get_db().execute("SELECT estado, actualizado FROM pedidos WHERE codigo=?",
                           (codigo.upper(),)).fetchone()
    if not ped:
        return jsonify(ok=False), 404
    return jsonify(ok=True, estado=ped["estado"], texto=ESTADOS_PEDIDO.get(ped["estado"]),
                   actualizado=ped["actualizado"])


@app.route("/mis-pedidos", methods=["GET", "POST"])
def mis_pedidos():
    if request.method == "POST":
        cod = request.form.get("codigo", "").strip().upper()
        if cod:
            return redirect(url_for("ver_pedido", codigo=cod))
    codigos = session.get("mis_pedidos", [])
    pedidos = []
    if codigos:
        marcas = ",".join("?" * len(codigos))
        pedidos = get_db().execute(f"SELECT * FROM pedidos WHERE codigo IN ({marcas}) ORDER BY id DESC",
                                   codigos).fetchall()
    return render_template("mis_pedidos.html", pedidos=pedidos)


# ----------------------------------------------------------------- Autenticación
@app.route("/admin/login", methods=["GET", "POST"])
def login():
    if session.get("admin_id"):
        return redirect(url_for("admin_panel"))
    if request.method == "POST":
        usuario = request.form.get("usuario", "").strip()
        clave = request.form.get("password", "")
        a = get_db().execute("SELECT * FROM admins WHERE usuario=?", (usuario,)).fetchone()
        if a and check_password_hash(a["password"], clave):
            session.clear()
            session["admin_id"] = a["id"]
            session["admin_usuario"] = a["usuario"]
            flash(f"¡Bienvenido, {a['usuario']}!", "success")
            nxt = request.args.get("next")
            return redirect(nxt if nxt and nxt.startswith("/admin") else url_for("admin_panel"))
        flash("Usuario o contraseña incorrectos.", "danger")
    return render_template("login.html")


@app.route("/admin/logout")
def logout():
    session.clear()
    flash("Sesión cerrada correctamente.", "info")
    return redirect(url_for("index"))


@app.route("/admin/clave", methods=["GET", "POST"])
@login_requerido
def cambiar_clave():
    if request.method == "POST":
        db = get_db()
        a = db.execute("SELECT * FROM admins WHERE id=?", (session["admin_id"],)).fetchone()
        actual = request.form.get("actual", "")
        nueva = request.form.get("nueva", "")
        confirmar = request.form.get("confirmar", "")
        if not check_password_hash(a["password"], actual):
            flash("La contraseña actual no es correcta.", "danger")
        elif len(nueva) < 6:
            flash("La nueva contraseña debe tener al menos 6 caracteres.", "danger")
        elif nueva != confirmar:
            flash("Las contraseñas no coinciden.", "danger")
        else:
            db.execute("UPDATE admins SET password=? WHERE id=?",
                       (generate_password_hash(nueva), a["id"]))
            db.commit()
            flash("Contraseña actualizada.", "success")
            return redirect(url_for("admin_panel"))
    return render_template("admin/clave.html")


# ----------------------------------------------------------------- Panel admin
@app.route("/admin")
@login_requerido
def admin_panel():
    db = get_db()
    productos = [producto_a_dict(p) for p in
                 db.execute("SELECT * FROM productos ORDER BY actualizado DESC").fetchall()]
    stats = {
        "total": len(productos),
        "activos": sum(1 for p in productos if p["activo"]),
        "promo": sum(1 for p in productos if p["en_promocion"]),
        "sin_stock": sum(1 for p in productos if (p["stock"] or 0) <= 0),
    }
    return render_template("admin/panel.html", productos=productos, stats=stats)


def leer_formulario():
    f = request.form
    datos = {
        "nombre": f.get("nombre", "").strip(),
        "descripcion": f.get("descripcion", "").strip(),
        "categoria": f.get("categoria", "").strip(),
        "precio": to_float(f.get("precio")),
        "precio_promo": to_float(f.get("precio_promo")),
        "en_promocion": 1 if f.get("en_promocion") else 0,
        "stock": int(f.get("stock") or 0),
        "destacado": 1 if f.get("destacado") else 0,
        "activo": 1 if f.get("activo") else 0,
        "animacion": f.get("animacion") if f.get("animacion") in ANIMACIONES else "flotar",
    }
    errores = []
    if not datos["nombre"]:
        errores.append("El nombre es obligatorio.")
    if datos["precio"] is None or datos["precio"] <= 0:
        errores.append("Ingresa un precio válido mayor a 0.")
    if datos["en_promocion"]:
        if datos["precio_promo"] is None or datos["precio_promo"] <= 0:
            errores.append("Si está en promoción, ingresa el precio de promoción.")
        elif datos["precio"] and datos["precio_promo"] >= datos["precio"]:
            errores.append("El precio de promoción debe ser menor al precio normal.")
    return datos, errores


@app.route("/admin/producto/nuevo", methods=["GET", "POST"])
@login_requerido
def producto_nuevo():
    if request.method == "POST":
        datos, errores = leer_formulario()
        try:
            imagen = guardar_imagen(request.files.get("imagen"))
        except ValueError as e:
            errores.append(str(e))
            imagen = None
        if errores:
            for e in errores:
                flash(e, "danger")
            return render_template("admin/form.html", p=datos, nuevo=True,
                                   categorias=CATEGORIAS, animaciones=ANIMACIONES)
        db = get_db()
        cur = db.execute("""INSERT INTO productos (nombre, descripcion, categoria, precio, precio_promo,
                            en_promocion, stock, destacado, activo, animacion, imagen, creado, actualizado)
                            VALUES (:nombre,:descripcion,:categoria,:precio,:precio_promo,:en_promocion,
                            :stock,:destacado,:activo,:animacion,:imagen,:creado,:actualizado)""",
                         {**datos, "imagen": imagen, "creado": ahora(), "actualizado": ahora()})
        registrar_cambio(db, "nuevo", cur.lastrowid, datos["nombre"])
        db.commit()
        flash(f"Producto «{datos['nombre']}» agregado.", "success")
        return redirect(url_for("admin_panel"))
    vacio = {"activo": 1, "animacion": "flotar", "stock": 1}
    return render_template("admin/form.html", p=vacio, nuevo=True,
                           categorias=CATEGORIAS, animaciones=ANIMACIONES)


@app.route("/admin/producto/<int:pid>/editar", methods=["GET", "POST"])
@login_requerido
def producto_editar(pid):
    db = get_db()
    actual = db.execute("SELECT * FROM productos WHERE id=?", (pid,)).fetchone()
    if not actual:
        abort(404)
    if request.method == "POST":
        datos, errores = leer_formulario()
        imagen = actual["imagen"]
        try:
            nueva = guardar_imagen(request.files.get("imagen"))
        except ValueError as e:
            errores.append(str(e))
            nueva = None
        if errores:
            for e in errores:
                flash(e, "danger")
            return render_template("admin/form.html", p={**producto_a_dict(actual), **datos},
                                   nuevo=False, categorias=CATEGORIAS, animaciones=ANIMACIONES)
        if nueva:
            borrar_imagen(actual["imagen"])
            imagen = nueva
        elif request.form.get("quitar_imagen"):
            borrar_imagen(actual["imagen"])
            imagen = None
        db.execute("""UPDATE productos SET nombre=:nombre, descripcion=:descripcion, categoria=:categoria,
                      precio=:precio, precio_promo=:precio_promo, en_promocion=:en_promocion,
                      stock=:stock, destacado=:destacado, activo=:activo, animacion=:animacion,
                      imagen=:imagen, actualizado=:actualizado WHERE id=:id""",
                   {**datos, "imagen": imagen, "actualizado": ahora(), "id": pid})
        registrar_cambio(db, "actualizado" if datos["activo"] else "eliminado", pid, datos["nombre"])
        db.commit()
        flash(f"Producto «{datos['nombre']}» actualizado.", "success")
        return redirect(url_for("admin_panel"))
    return render_template("admin/form.html", p=producto_a_dict(actual), nuevo=False,
                           categorias=CATEGORIAS, animaciones=ANIMACIONES)


@app.route("/admin/producto/<int:pid>/promo", methods=["POST"])
@login_requerido
def producto_toggle_promo(pid):
    db = get_db()
    p = db.execute("SELECT * FROM productos WHERE id=?", (pid,)).fetchone()
    if not p:
        abort(404)
    if not p["en_promocion"] and not p["precio_promo"]:
        flash("Primero define un precio de promoción editando el producto.", "warning")
        return redirect(url_for("producto_editar", pid=pid))
    db.execute("UPDATE productos SET en_promocion=?, actualizado=? WHERE id=?",
               (0 if p["en_promocion"] else 1, ahora(), pid))
    registrar_cambio(db, "actualizado", pid, p["nombre"])
    db.commit()
    flash("Promoción " + ("desactivada" if p["en_promocion"] else "activada") + f" en «{p['nombre']}».", "info")
    return redirect(url_for("admin_panel"))


@app.route("/admin/producto/<int:pid>/eliminar", methods=["POST"])
@login_requerido
def producto_eliminar(pid):
    db = get_db()
    p = db.execute("SELECT * FROM productos WHERE id=?", (pid,)).fetchone()
    if not p:
        abort(404)
    borrar_imagen(p["imagen"])
    db.execute("DELETE FROM productos WHERE id=?", (pid,))
    registrar_cambio(db, "eliminado", pid, p["nombre"])
    db.commit()
    flash(f"Producto «{p['nombre']}» eliminado.", "info")
    return redirect(url_for("admin_panel"))


# ----------------------------------------------------------------- Admin: pedidos
@app.route("/admin/pedidos")
@login_requerido
def admin_pedidos():
    estado = request.args.get("estado", "")
    db = get_db()
    sql, params = "SELECT * FROM pedidos", []
    if estado in ESTADOS_PEDIDO:
        sql += " WHERE estado=?"
        params.append(estado)
    pedidos = db.execute(sql + " ORDER BY id DESC", params).fetchall()
    conteo = {e: 0 for e in ESTADOS_PEDIDO}
    for f in db.execute("SELECT estado, COUNT(*) c FROM pedidos GROUP BY estado"):
        conteo[f["estado"]] = f["c"]
    ventas = db.execute("SELECT COALESCE(SUM(total),0) FROM pedidos WHERE estado IN "
                        "('pagado','enviado','entregado')").fetchone()[0]
    return render_template("admin/pedidos.html", pedidos=pedidos, estado=estado,
                           conteo=conteo, ventas=ventas)


@app.route("/admin/pedidos/<int:pid>", methods=["GET", "POST"])
@login_requerido
def admin_pedido_detalle(pid):
    db = get_db()
    ped = db.execute("SELECT * FROM pedidos WHERE id=?", (pid,)).fetchone()
    if not ped:
        abort(404)
    if request.method == "POST":
        nuevo = request.form.get("estado")
        if nuevo in ESTADOS_PEDIDO and nuevo != ped["estado"]:
            descontado = ped["stock_descontado"]
            if nuevo in ("pagado", "enviado", "entregado") and not descontado:
                ajustar_stock(db, pid, -1)
                descontado = 1
            elif nuevo in ("cancelado", "pendiente") and descontado:
                ajustar_stock(db, pid, +1)
                descontado = 0
            db.execute("UPDATE pedidos SET estado=?, stock_descontado=?, actualizado=? WHERE id=?",
                       (nuevo, descontado, ahora(), pid))
            db.commit()
            flash(f"Pedido {ped['codigo']}: {ESTADOS_PEDIDO[nuevo]}.", "success")
        return redirect(url_for("admin_pedido_detalle", pid=pid))
    items = db.execute("SELECT * FROM pedido_items WHERE pedido_id=?", (pid,)).fetchall()
    wa = None
    tel = "".join(ch for ch in ped["telefono"] if ch.isdigit())
    if tel:
        tel = tel if tel.startswith("51") and len(tel) > 9 else "51" + tel
        msg = f"Hola {ped['cliente']}, te escribimos de {get_config()['nombre_tienda']} sobre tu pedido {ped['codigo']}."
        wa = f"https://wa.me/{tel}?text={quote(msg)}"
    return render_template("admin/pedido_detalle.html", ped=ped, items=items, wa=wa)


@app.route("/admin/pedidos/<int:pid>/eliminar", methods=["POST"])
@login_requerido
def admin_pedido_eliminar(pid):
    db = get_db()
    ped = db.execute("SELECT * FROM pedidos WHERE id=?", (pid,)).fetchone()
    if not ped:
        abort(404)
    if ped["stock_descontado"] and ped["estado"] not in ("entregado",):
        ajustar_stock(db, pid, +1)
    if ped["comprobante"]:
        ruta = os.path.join(COMPROBANTES_DIR, ped["comprobante"])
        if os.path.exists(ruta):
            os.remove(ruta)
    db.execute("DELETE FROM pedido_items WHERE pedido_id=?", (pid,))
    db.execute("DELETE FROM pedidos WHERE id=?", (pid,))
    db.commit()
    flash(f"Pedido {ped['codigo']} eliminado.", "info")
    return redirect(url_for("admin_pedidos"))


@app.route("/admin/comprobante/<path:nombre>")
@login_requerido
def admin_comprobante(nombre):
    return send_from_directory(COMPROBANTES_DIR, nombre)


@app.route("/admin/api/pendientes")
@login_requerido
def admin_api_pendientes():
    db = get_db()
    n = db.execute("SELECT COUNT(*) FROM pedidos WHERE estado='pendiente'").fetchone()[0]
    ultimo = db.execute("SELECT id, codigo, cliente, total FROM pedidos ORDER BY id DESC LIMIT 1").fetchone()
    return jsonify(pendientes=n, ultimo=dict(ultimo) if ultimo else None)


@app.context_processor
def inyectar_pendientes():
    if session.get("admin_id"):
        n = get_db().execute("SELECT COUNT(*) FROM pedidos WHERE estado='pendiente'").fetchone()[0]
        return {"pedidos_pendientes": n}
    return {"pedidos_pendientes": 0}


# ----------------------------------------------------------------- Admin: configuración
@app.route("/admin/configuracion", methods=["GET", "POST"])
@login_requerido
def admin_config():
    db = get_db()
    if request.method == "POST":
        f = request.form
        valores = {
            "nombre_tienda": f.get("nombre_tienda", "").strip() or CONFIG_DEFECTO["nombre_tienda"],
            "whatsapp": "".join(ch for ch in f.get("whatsapp", "") if ch.isdigit()),
            "numero_yape": f.get("numero_yape", "").strip(),
            "numero_plin": f.get("numero_plin", "").strip(),
            "costo_envio": str(to_float(f.get("costo_envio")) or 0),
            "mensaje_pago": f.get("mensaje_pago", "").strip() or CONFIG_DEFECTO["mensaje_pago"],
        }
        try:
            for metodo in ("yape", "plin"):
                nuevo = guardar_archivo(request.files.get(f"qr_{metodo}"), PAGOS_DIR, ALLOWED_EXT)
                if nuevo:
                    anterior = get_config()[f"qr_{metodo}"]
                    if anterior not in ("qr_yape.png", "qr_plin.png"):
                        ruta = os.path.join(PAGOS_DIR, anterior)
                        if os.path.exists(ruta):
                            os.remove(ruta)
                    valores[f"qr_{metodo}"] = nuevo
        except ValueError as e:
            flash(str(e), "danger")
            return redirect(url_for("admin_config"))
        for k, v in valores.items():
            db.execute("INSERT OR REPLACE INTO config (clave, valor) VALUES (?,?)", (k, v))
        db.commit()
        g.pop("config", None)
        flash("Configuración guardada.", "success")
        return redirect(url_for("admin_config"))
    return render_template("admin/config.html")


@app.errorhandler(404)
def no_encontrado(_e):
    return render_template("404.html"), 404


@app.errorhandler(413)
def muy_grande(_e):
    flash("La imagen es muy pesada (máximo 5 MB).", "danger")
    return redirect(request.referrer or url_for("admin_panel"))


init_db()

if __name__ == "__main__":
    app.run(debug=True, host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
