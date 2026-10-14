# Dedika Studio — Publicador

Panel web integral desarrollado en **React** (Vite + Tailwind CSS v4) para la publicación, programación asistida y analítica multirred sincronizada en **Facebook**, **YouTube** y **TikTok**, con el asistente inteligente **Super Gema**.

## Características Principales

1. **Super Gema (Asistente Multirred)**
   - Chat interactivo que analiza el semáforo de días cubiertos en Facebook, YouTube y TikTok.
   - Generación de planes de publicación listos para confirmar con un solo clic.
   - Recordatorio y registro de publicaciones manuales en TikTok.

2. **Gestión de Páginas y Canales Enlazados (`/paginas`)**
   - Configuración de páginas maestras de Facebook con sus respectivos canales de YouTube y cuentas de TikTok enlazadas.
   - Enlace y desenlace dinámico con detección de sugerencias por coincidencia de nombre.

3. **Biblioteca Multimedia (`/biblioteca`)**
   - Inventario centralizado de videos con estados (`pendiente`, `programado`, `publicado`).
   - Programación de fecha y hora por red y página.

4. **Calendario Global (`/calendario`)**
   - Vista cronológica multirred de publicaciones programadas y pasadas.

5. **Publicación Unificada (`/publicar`)**
   - Formulario para publicar directamente Reels en Facebook con opción de colaborador, subir Shorts/videos a YouTube o registrar TikToks.

6. **Centro de Análisis y Comparador (`/analisis`, `/comparador`, `/evaluacion`)**
   - Comparación de páginas a 7, 14, 28 y 90 días con seguidores, alcance, interacciones y mejores horas.
   - Informes estratégicos de evaluación con KPIs y recomendaciones accionables.

7. **Notificaciones y Alertas Globales**
   - Campanita de invitaciones de colaboración en Reels de Facebook (aceptar y deshacer).
   - Detección y gestión de historias vencidas con opciones para publicar ahora o descartar.
   - Alerta en tiempo real de estado de tokens por página.

8. **Equipo y Seguridad (`/equipo`, `/configuracion`)**
   - Gestión de usuarios y roles del equipo con activación/desactivación y cambio de credenciales.
   - Monitoreo de estado de caché.

## Desarrollo y Ejecución

```bash
# Instalar dependencias
npm install

# Iniciar servidor de desarrollo en puerto 3000
npm run dev

# Compilar para producción
npm run build
```
