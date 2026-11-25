# 🌸 Catálogo de Belleza & Detalles (Python + Flask)

Catálogo web de productos de belleza y regalos con panel de administrador.

## Funcionalidades
**Catálogo público**
- Tarjetas de producto con imágenes animadas (flotar, latido, giro 3D, brillo, balanceo), efecto 3D que sigue al mouse y destello al pasar el cursor.
- Insignias de **OFERTA (-% descuento)**, **Destacado** y **¡Actualizado!**.
- Búsqueda, filtro por categoría y filtro "Solo ofertas".
- **Catálogo en vivo**: cuando el administrador agrega, edita o elimina un producto, los visitantes que tienen la página abierta ven una notificación con la imagen y el nuevo precio, y la tarjeta se actualiza sola, sin recargar.
- Página de detalle de cada producto con selector de cantidad.

**Carrito y pago con Yape / Plin**
- Botón "Agregar al carrito" con animación (la imagen vuela al carrito) y contador en el menú.
- Carrito con cantidades (respeta el stock), quitar productos y vaciar.
- Checkout simple: nombre, celular y dirección de entrega (solo delivery, tienda virtual); elige **Yape** o **Plin**, ve el QR con el monto exacto, paga y presiona "Ya pagué, confirmar pedido".
- Página de confirmación con código de pedido (PED-XXXXXX) y seguimiento del estado en vivo.
- "Mis pedidos": consulta por código.

**Panel de administrador** (`/admin`)
- Inicio de sesión con contraseña cifrada (hash).
- Agregar, editar y eliminar productos: nombre, descripción, categoría, precio, precio de promoción, stock, destacado, visible/oculto, tipo de animación e **imagen**.
- Interruptor rápido para activar/desactivar la promoción desde la tabla.
- Vista previa en vivo de la tarjeta mientras se edita.
- Cambio de contraseña del administrador.
- **Pedidos**: lista con filtros por estado y total de ventas; revisas en tu app de Yape/Plin que llegó el pago y cambias el estado
  (Pendiente → Pago confirmado → En camino → Entregado / Cancelado). Al confirmar el pago se descuenta
  el stock; si se cancela, se devuelve. Aviso en pantalla cuando llega un pedido nuevo.
- **Configuración y pagos**: nombre de la tienda, WhatsApp, costo de delivery, mensaje de pago,
  y cambiar los QR de Yape y Plin (más el número, opcional).

## Cómo ejecutarlo
Requisito: Python 3.9 o superior.

**Windows:** doble clic en `iniciar_windows.bat`

**Linux / Mac:** `./iniciar_linux_mac.sh`

**Manual:**
```bash
python -m venv venv
venv\Scripts\activate        # Windows
source venv/bin/activate     # Linux/Mac
pip install -r requirements.txt
python app.py
```
Abre **http://127.0.0.1:5000**

**Administrador por defecto:** usuario `admin` · contraseña `admin123` → cámbiala en el panel (🔑 Cambiar contraseña).

## Estructura
```
catalogo_belleza/
├── app.py                 # Aplicación Flask (rutas, BD SQLite, login, CRUD, API en vivo)
├── catalogo.db            # Se crea sola al primer arranque (con 6 productos de ejemplo)
├── requirements.txt
├── templates/
│   ├── base.html  index.html  _card.html  detalle.html  login.html  404.html
│   └── admin/ panel.html  form.html  clave.html
└── static/
    ├── css/style.css      # Diseño y animaciones
    ├── js/main.js         # Notificaciones en vivo, efecto 3D, vista previa
    ├── img/sin-imagen.svg
    ├── pagos/             # QR de Yape y Plin
    └── uploads/           # Imágenes subidas por el administrador
```

## Notas
- Configura tu número de WhatsApp en **Panel → Configuración y pagos** para que el cliente pueda avisarte de su pedido con un clic.
- Para reiniciar los datos, borra `catalogo.db` y vuelve a ejecutar.
- En producción define una clave secreta: `set SECRET_KEY=algo-largo-y-secreto` (Windows) o `export SECRET_KEY=...`.
- Desplegar en Render: Build `pip install -r requirements.txt gunicorn`, Start `gunicorn app:app`.
