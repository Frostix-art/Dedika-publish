# Cobro de Agentes (decisión del dueño, 20/12/2026)

- Precio por persona y por mes, en MXN: **$199** = acceso total a Agentes con hasta **3 agentes**; **+$100** por cada agente extra (hasta 47 extra = 50 agentes).
- Código: `app/agentes_pago.py`. Tabla `agentes_planes` (una fila por persona). Pantalla: `src/components/PlanAgentes.jsx` (dentro de Agentes).
- Quién no paga: administradores. Con `AGENTES_COBRO=0` en Railway se apaga todo el cobro (por defecto está encendido).
- Quien ya tenía agentes NO pierde nada: agentes, flujos y actividad se conservan. Sin plan activo no puede crear agentes nuevos y sus llaves responden **402** hasta activar el plan. Al comprar no puede elegir menos extra de los que ya usa (3 incluidos + extra).
- Código de descuento del 100%: el mismo de Organizaciones (variable `CODIGOS_ORGANIZACIONES` de Railway), uso ilimitado, activa el plan sin Stripe.
- Stripe: mismas llaves y mismo webhook (`/api/pagos/webhook`, eventos checkout.session.completed y customer.subscription.updated/deleted). Los precios van en cada compra (price_data): no hay productos que crear. Metadata `tipo=agentes`.
- Rutas de la persona (sesión): `POST /api/agentes/plan/comprar` ({extra, codigo?}), `/plan/cambiar` ({extra}), `/plan/portal`. `GET /api/agentes` trae `plan` y `precios`.
- Cancelar: Configuración > «Planes de Organizaciones y Agentes» (`POST /api/organizaciones/cancelar` con `tipo: "agentes"`). Con Stripe sigue activo hasta el fin del periodo; con código termina al momento (el plan queda «vencido», los agentes se conservan).
- Stripe devuelve a `/cuenta?agentes=ok|cancelado`; la pantalla espera unos segundos a que el aviso de Stripe active el plan.


Códigos de descuento: cada código queda ligado al primer correo que lo usa (tabla codigos_canjes). Esa cuenta puede repetirlo en Organizaciones y en Agentes; las demás cuentas son rechazadas.
