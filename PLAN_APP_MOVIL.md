# Plan: app móvil de solo lectura para Eter Publisher

Estado: PLANEADO (paso 0 hecho). Última actualización: 2026-10-01.
Cómo usar este archivo: trabaja UNA fase a la vez, marca las casillas al terminar y anota en el "Registro" al final qué se hizo y qué sigue. Así no se pierde el hilo entre sesiones.

## Objetivo
Ver desde el celular, en cualquier lugar, el estado de las páginas (semáforo, días cubiertos con negativos, estadísticas) y hablar con Gema. NO publicar desde el celular por ahora: publicar sigue siendo solo desde la PC.

## Decisiones tomadas (no re-discutir sin motivo)
- La PC sigue siendo la única que publica y programa. El token de publicar y el App Secret NUNCA salen de la PC.
- Sin servidor en la nube, sin Railway, sin Google Drive, sin subir videos.
- La PC genera un `datos.json` y lo sube a un repositorio PRIVADO de GitHub cada 15 a 30 min.
- App móvil hecha con Expo (React Native). El usuario tiene experiencia con Expo Go.
- Las llaves (Gemini, token de Facebook de SOLO LECTURA, token de lectura de GitHub) las escribe el usuario en la pantalla Configuración de la app y se guardan con `expo-secure-store`.
- Las reglas de Gema viven en un solo lugar: se incluyen dentro de `datos.json` y la app las usa como prompt.

## Arquitectura
PC (server.py + .env) --genera--> datos.json --git push (token de escritura, solo en la PC)--> repo privado GitHub
App Expo --lee datos.json (token de lectura fine-grained, en el celular)--> pantallas
App Expo --Graph API (token de página SOLO LECTURA)--> estadísticas de Facebook
App Expo --API de Gemini (llave con tope de gasto)--> chat de Gema

## Reglas de seguridad (obligatorias)
- Repo de datos: privado. Nunca subir `.env`, `eter.db`, `media/`, tokens ni el App Secret.
- Token de Facebook para el celular: generado aparte, SOLO con `pages_show_list`, `pages_read_engagement`, `read_insights`. Sin `pages_manage_posts`. Un token con permiso de publicar puede publicar aunque solo se use para leer.
- Token de GitHub de la PC: fine-grained, solo ese repo, solo "Contents: write". Token de GitHub del celular: fine-grained, solo ese repo, solo "Contents: read".
- Llave de Gemini del celular: con tope de gasto y revocable. Mejor una llave distinta a la de la PC.
- En la app: nada de llaves en el código ni en variables `EXPO_PUBLIC_*` (se empaquetan). Solo SecureStore. Bloqueo con huella o cara (`expo-local-authentication`).
- Si se pierde el celular: revocar el token de GitHub de lectura, el token de Facebook de lectura y la llave de Gemini.

## Esquema propuesto de datos.json (v1, se puede ajustar en la Fase 1)
```
{
  "version": 1,
  "generado_en": "2026-10-01T12:00:00-06:00",
  "gema_prompt": "<reglas del semáforo y de Gema, mismo texto que usa server.py>",
  "paginas": [
    {
      "nombre": "Cine Express",
      "page_id": "<ID de la página>",
      "semaforo": "verde | naranja | rojo | muerte",
      "dias_adelante": 4,
      "ultima_fecha_cubierta": "2026-10-05",
      "pendientes": 3,
      "programados": 4,
      "publicados_recientes": [ { "fecha": "2026-09-30", "tipo": "video", "titulo": "..." } ],
      "faltan_para_3_dias": 0
    }
  ]
}
```
Nunca incluir tokens, rutas de archivos privados ni llaves en este archivo.

## Fases (una a la vez)

### Fase 0: plan (ESTE ARCHIVO)
- [x] Plan escrito dentro del proyecto y enlazado desde CLAUDE.md

### Fase 1: generar y subir datos.json desde la PC
- [ ] Revisar en server.py cómo se calcula el semáforo (endpoint /api/pages/health) y reutilizarlo
- [ ] Crear `tools\export_datos.py` que arma datos.json con el esquema de arriba y lo guarda en `D:\eter-music-publisher\export\`
- [ ] Incluir el texto de las reglas de Gema en `gema_prompt` leyéndolo del mismo lugar que usa server.py (una sola fuente)
- [ ] Crear el repo privado en GitHub (p. ej. `eter-datos`) y el token fine-grained de escritura
- [ ] Guardar ese token en el `.env` de la PC (nunca en archivos del proyecto)
- [ ] Subir con `git push` o con la API de contenidos de GitHub; probar a mano
- [ ] Programar la tarea cada 15 a 30 min (Programador de tareas de Windows o hilo del servidor)
- [ ] Verificar: el archivo en GitHub se actualiza y no contiene secretos

### Fase 2: app Expo de solo lectura
- [ ] Crear el proyecto Expo en `D:\eter-music-publisher\mobile\`
- [ ] Pantalla Configuración: campos para token de GitHub (lectura), repo y archivo; guardado en SecureStore
- [ ] Descargar y mostrar datos.json con la hora de la última actualización y aviso si es viejo
- [ ] Pantalla principal: tarjeta por página con color del semáforo y días (incluidos negativos)
- [ ] Guardar el último dato en caché para verlo sin señal
- [ ] Bloqueo con huella o cara

### Fase 3: estadísticas de Facebook en la app
- [ ] Generar el token de Facebook de SOLO LECTURA (aparte del de publicar) y verificar que no tenga `pages_manage_posts`
- [ ] Campo en Configuración para pegarlo (o escanear un QR mostrado por la PC)
- [ ] Pantalla de estadísticas por página (usar métricas vigentes de Meta; `page_impressions` ya no existe)

### Fase 4: chat con Gema en la app
- [ ] Campo de llave de Gemini en Configuración
- [ ] Chat que usa `gema_prompt` + el estado de `datos.json` como contexto
- [ ] Solo sugerencias; aplicar un plan sigue siendo desde la PC

### Fase 5: uso diario
- [ ] Compilación propia con EAS (APK en Android; en iOS hace falta cuenta de desarrollador de Apple)
- [ ] Icono y nombre de la app

### Más adelante (opcional, no hacer sin pedirlo)
- Cola de órdenes: el celular deja una orden y la PC la recoge y la ejecuta.
- Subir archivos a la nube (Drive, R2) para publicar sin la PC.

## Pendientes por decidir
- Cada cuánto subir datos (15 o 30 min).
- Si el QR de configuración vale la pena frente a pegar los tokens a mano.
- Dónde se guarda el historial del chat de Gema en el celular.
- Si las demás páginas (Dedika Studio, etc.) entran desde el inicio o después; hoy solo está Cine Express.

## Registro (anotar aquí cada avance, lo más nuevo arriba)
- 2026-10-01: plan creado. Siguiente paso: Fase 1.
