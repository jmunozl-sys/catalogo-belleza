/* ============ Utilidades generales ============ */
document.querySelectorAll('.flash').forEach(f => setTimeout(() => f.classList.add('salir'), 4500));

function toast(html, tipo = 'info', ms = 6000) {
  const zona = document.getElementById('toasts');
  const t = document.createElement('div');
  t.className = `toast toast-${tipo}`;
  const contenido = /^\s*<(img|div)/.test(html) ? html : `<div>${html}</div>`;
  t.innerHTML = contenido + '<button class="cerrar">×</button>';
  t.querySelector('.cerrar').onclick = () => t.remove();
  zona.appendChild(t);
  setTimeout(() => { t.classList.add('salir'); setTimeout(() => t.remove(), 500); }, ms);
}

function escapar(s) {
  const d = document.createElement('div');
  d.textContent = s ?? '';
  return d.innerHTML;
}

/* ============ Efecto 3D / zoom que sigue al mouse ============ */
function activarZoom(box) {
  if (!box) return;
  const img = box.querySelector('img');
  box.addEventListener('mousemove', e => {
    const r = box.getBoundingClientRect();
    const x = (e.clientX - r.left) / r.width - 0.5;
    const y = (e.clientY - r.top) / r.height - 0.5;
    img.style.transform = `perspective(700px) rotateY(${x * 18}deg) rotateX(${-y * 18}deg) scale(1.08)`;
  });
  box.addEventListener('mouseleave', () => { img.style.transform = ''; });
}

function activarTarjetas(raiz = document) {
  raiz.querySelectorAll('.card .card-img').forEach(activarZoom);
  // aparición escalonada al hacer scroll
  const obs = new IntersectionObserver(entradas => {
    entradas.forEach(en => {
      if (en.isIntersecting) { en.target.classList.add('visible'); obs.unobserve(en.target); }
    });
  }, { threshold: 0.1 });
  raiz.querySelectorAll('.card:not(.visible)').forEach((c, i) => {
    c.style.transitionDelay = `${(i % 8) * 70}ms`;
    obs.observe(c);
  });
}
activarTarjetas();

/* ============ Catálogo en vivo (aviso cuando se actualiza un producto) ============ */
function iniciarCatalogoEnVivo(ultimo, vistaFiltrada) {
  const grid = document.getElementById('grid');
  const textos = { nuevo: '🆕 Nuevo producto', actualizado: '✨ Producto actualizado', eliminado: '🗑 Producto retirado' };

  async function revisar() {
    try {
      const r = await fetch(`/api/cambios?desde=${ultimo}`, { cache: 'no-store' });
      const data = await r.json();
      ultimo = data.ultimo;
      // si un mismo producto cambió varias veces, procesar solo el último cambio
      const porProducto = new Map();
      data.cambios.forEach(c => porProducto.set(c.producto_id, c));
      for (const c of porProducto.values()) await aplicarCambio(c);
    } catch (e) { /* servidor no disponible: reintentar luego */ }
  }

  async function aplicarCambio(c) {
    const p = c.producto;
    const visible = p && p.activo;
    let html = `<strong>${textos[c.accion] || 'Cambio'}</strong><br>${escapar(c.nombre)}`;
    if (visible) {
      const precio = p.en_promocion
        ? `<s>S/ ${p.precio.toFixed(2)}</s> <b class="txt-promo">S/ ${p.precio_promo.toFixed(2)}</b> 🔥`
        : `S/ ${p.precio.toFixed(2)}`;
      html = `<img src="${p.imagen_url}?t=${Date.now()}" alt="">
              <div><strong>${textos[c.accion]}</strong><br>${escapar(p.nombre)}<br><small>${precio}</small></div>`;
    }
    toast(html, c.accion === 'eliminado' || !visible ? 'warning' : 'success');

    const existente = grid.querySelector(`.card[data-id="${c.producto_id}"]`);
    if (!visible) {
      if (existente) { existente.classList.add('saliendo'); setTimeout(() => existente.remove(), 600); }
      return;
    }
    if (vistaFiltrada && !existente) return; // no insertar en búsquedas filtradas
    const r = await fetch(`/api/producto/${c.producto_id}/card`, { cache: 'no-store' });
    if (!r.ok) return;
    const tmp = document.createElement('div');
    tmp.innerHTML = (await r.text()).trim();
    const nueva = tmp.firstElementChild;
    if (existente) existente.replaceWith(nueva);
    else { document.getElementById('vacio')?.remove(); grid.prepend(nueva); }
    activarTarjetas(grid);
    nueva.classList.add('visible');
    nueva.scrollIntoView({ behavior: 'smooth', block: 'center' });
    setTimeout(() => {
      nueva.classList.remove('card-recien');
      nueva.querySelector('.badge-nuevo')?.remove();
    }, 8000);
  }

  setInterval(revisar, 4000);
}

/* ============ Vista previa del formulario de producto ============ */
function iniciarVistaPrevia() {
  const f = document.getElementById('form-producto');
  const $ = id => document.getElementById(id);
  const val = n => f.elements[n];

  function render() {
    $('prev-nombre').textContent = val('nombre').value || 'Nombre del producto';
    $('prev-descripcion').textContent = val('descripcion').value;
    $('prev-categoria').textContent = val('categoria').value || 'General';
    const precio = parseFloat(val('precio').value) || 0;
    const promo = parseFloat(val('precio_promo').value) || 0;
    const enPromo = val('en_promocion').checked && promo > 0 && promo < precio;
    $('prev-precios').innerHTML = enPromo
      ? `<span class="precio-antes">S/ ${precio.toFixed(2)}</span><span class="precio precio-oferta">S/ ${promo.toFixed(2)}</span>`
      : `<span class="precio">S/ ${precio.toFixed(2)}</span>`;
    const badge = $('prev-badge');
    badge.style.display = enPromo ? '' : 'none';
    if (enPromo) badge.textContent = `-${Math.round(100 - promo / precio * 100)}% OFERTA`;
    const box = $('prev-img-box');
    box.className = box.className.replace(/anim-\S+/, '') + ' anim-' + val('animacion').value;
  }

  f.addEventListener('input', render);
  f.addEventListener('change', render);
  $('input-imagen').addEventListener('change', e => {
    const file = e.target.files[0];
    if (file) {
      const img = $('prev-img');
      img.src = URL.createObjectURL(file);
      img.classList.remove('pop'); void img.offsetWidth; img.classList.add('pop');
    }
  });
  activarZoom($('prev-img-box'));
  render();
}

/* ============ Carrito: agregar con animación "vuela al carrito" ============ */
document.addEventListener('click', async e => {
  const btn = e.target.closest('[data-agregar]');
  if (!btn || btn.disabled) return;
  const id = btn.dataset.agregar;
  const inputCant = btn.dataset.cantidadDe && document.getElementById(btn.dataset.cantidadDe);
  const cantidad = inputCant ? Math.max(1, +inputCant.value || 1) : 1;
  btn.disabled = true;
  try {
    const r = await fetch('/carrito/agregar', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ id, cantidad })
    });
    const data = await r.json();
    if (data.ok) {
      volarAlCarrito(btn);
      actualizarContadorCarrito(data.cantidad);
      toast(`<div>🛒 ${escapar(data.msg)}<br><a href="/carrito" class="link-toast">Ver carrito →</a></div>`, 'success', 3500);
      btn.classList.add('agregado');
      const txt = btn.innerHTML; btn.innerHTML = '✔ Agregado';
      setTimeout(() => { btn.innerHTML = txt; btn.classList.remove('agregado'); }, 1500);
    } else {
      toast(escapar(data.msg), 'warning');
    }
  } catch { toast('No se pudo agregar. Intenta de nuevo.', 'warning'); }
  btn.disabled = false;
});

function actualizarContadorCarrito(n) {
  const c = document.getElementById('carrito-cant');
  if (!c) return;
  c.textContent = n;
  c.classList.toggle('oculto', !n);
  c.classList.remove('salto'); void c.offsetWidth; c.classList.add('salto');
}

function volarAlCarrito(origen) {
  const destino = document.getElementById('carrito-btn');
  const card = origen.closest('.card, .detalle-grid');
  const img = card && card.querySelector('img');
  if (!img || !destino) return;
  const a = img.getBoundingClientRect(), b = destino.getBoundingClientRect();
  const clon = img.cloneNode();
  clon.className = 'img-volando';
  Object.assign(clon.style, { left: a.left + 'px', top: a.top + 'px', width: a.width + 'px', height: a.height + 'px' });
  document.body.appendChild(clon);
  requestAnimationFrame(() => {
    Object.assign(clon.style, {
      left: (b.left + b.width / 2 - 15) + 'px', top: (b.top + b.height / 2 - 15) + 'px',
      width: '30px', height: '30px', opacity: '.3', transform: 'rotate(360deg)'
    });
  });
  setTimeout(() => { clon.remove(); destino.classList.add('sacudir'); setTimeout(() => destino.classList.remove('sacudir'), 600); }, 800);
}

/* ============ Checkout: elegir Yape / Plin y delivery ============ */
function iniciarCheckout() {
  const f = document.getElementById('form-checkout');
  function render() {
    const metodo = f.querySelector('input[name=metodo_pago]:checked')?.value || 'yape';
    document.getElementById('qr-yape').hidden = metodo !== 'yape';
    document.getElementById('qr-plin').hidden = metodo !== 'plin';
    const q = document.getElementById('qr-' + metodo);
    q.classList.remove('pop-in'); void q.offsetWidth; q.classList.add('pop-in');
  }
  f.querySelectorAll('input[name=metodo_pago]').forEach(i => i.addEventListener('change', render));
  f.addEventListener('submit', () => {
    const b = document.getElementById('btn-confirmar');
    b.disabled = true; b.textContent = 'Enviando pedido...';
  });
  render();
}

/* ============ Seguimiento del pedido en vivo ============ */
function seguirPedido(codigo, estado) {
  const orden = ['pendiente', 'pagado', 'enviado', 'entregado'];
  function pintar(est) {
    const lt = document.getElementById('linea-tiempo');
    lt.classList.toggle('cancelado', est === 'cancelado');
    const idx = orden.indexOf(est);
    lt.querySelectorAll('.lt-paso').forEach((p, i) => p.classList.toggle('hecho', i <= idx));
  }
  pintar(estado);
  setInterval(async () => {
    try {
      const d = await (await fetch(`/api/pedido/${codigo}/estado`, { cache: 'no-store' })).json();
      if (d.ok && d.estado !== estado) {
        estado = d.estado;
        const el = document.getElementById('estado-pedido');
        el.className = `estado estado-${estado} salto`;
        el.textContent = d.texto;
        pintar(estado);
        toast(`<strong>📦 Tu pedido cambió de estado</strong><br>${escapar(d.texto)}`, estado === 'cancelado' ? 'warning' : 'success', 8000);
      }
    } catch { }
  }, 5000);
}

/* ============ Admin: aviso de pedidos nuevos ============ */
function vigilarPedidosAdmin(pendientes) {
  let ultimoId = null;
  setInterval(async () => {
    try {
      const d = await (await fetch('/admin/api/pendientes', { cache: 'no-store' })).json();
      if (ultimoId !== null && d.ultimo && d.ultimo.id > ultimoId) {
        toast(`<div><strong>🔔 ¡Nuevo pedido!</strong><br>${escapar(d.ultimo.codigo)} · ${escapar(d.ultimo.cliente)}<br>
               <b>S/ ${d.ultimo.total.toFixed(2)}</b> · <a class="link-toast" href="/admin/pedidos">Ver pedidos →</a></div>`, 'success', 12000);
      }
      ultimoId = d.ultimo ? d.ultimo.id : 0;
      document.querySelectorAll('.pill').forEach(p => p.textContent = d.pendientes);
    } catch { }
  }, 6000);
}
