# Gema: cómo está organizada y qué falta portar

Gema es la asistente de Gemini dentro de Dedika. Todo su cerebro vive en `app/gema.py`, ordenado por secciones.
Los endpoints (chat, Contexto, Memoria) están en `app/gemini.py`, y el estado de las cuentas que ve en cada mensaje
lo arma `app/contexto.py`.

## Orden del prompt (gema.sistema)

1. IDENTIDAD: quién es y cómo habla.
2. CAPACIDADES: lo que puede y lo que todavía no puede hacer.
3. REGLAS: mandan siempre, incluso sobre las preferencias de la persona.
4. MAPA_APP: pantallas reales de la app. Se actualiza cada vez que cambia una pantalla.
5. GUIA_TEXTOS: cómo redacta títulos, descripciones y hashtags (Facebook, Instagram, TikTok, YouTube).
6. Contexto de la persona: nombre, tono e instrucciones (cambia el estilo, nunca las reglas).
7. Memoria permanente: reglas que la persona pidió recordar («recuerda que…»). Máximo 20 reglas de 400 caracteres.
8. Estado actual: grupos, cuentas y hora de la persona, leídos en ese momento. Va al final porque es lo más fresco.

## Qué se portó de la Gema anterior

- Identidad y trato (en español, breve y directa).
- La regla de que el estado actual manda sobre lo dicho antes en la conversación.
- La regla de que las horas son de la zona de la persona y no se convierten a UTC.
- La GUÍA DE TEXTOS (antes DESC_GUIDE), hecha general: ya no trae los temas ni hashtags de tres páginas fijas;
  el hashtag de marca sale del nombre del grupo y el tema lo dice la persona o su Contexto.
- Notas permanentes (antes «Nueva Gema»): prefijos «recuerda que», «aprende que» y «siempre debes».
- Personalidad por usuario (tono, nombre, instrucciones, tope de 1500 caracteres).

## Qué NO se portó todavía (y cuándo hacerlo)

Todo esto sigue funcionando en D:\dedika-studio-publisher. El texto original completo está en
`docs/gema_original/` (super_gema.py.txt y gema_nueva.py.txt). Se porta cuando exista la función real en la web.

- Planes de publicación (bloque `<SUPER_PLAN>`): Gema propone, la app publica solo al confirmar con un botón.
  Requiere: conexión real de Facebook, YouTube y TikTok para publicar, tarjeta de plan en el chat y ejecución con
  pasos por red. Reglas originales a conservar: máximo 30 elementos por plan; Facebook «now» solo si la persona lo pide
  y «later» con hora ISO local; minutos nunca redondos; YouTube título hasta 100 caracteres, privacidad «public» por
  defecto; TikTok una publicación por cuenta por día y «caption» hasta 2200 caracteres.
- «Reintentar»: si la persona dice que un video no salió o pide repetirlo, se le cree y no se discute con el registro.
- Cancelar programados (`<SUPER_CANCEL>`) y marcar como ya publicado (`<SUPER_MARK>`): mismos principios
  (Gema propone, el botón confirma, nunca dice «ya cancelé» ni «ya marqué»).
- Historias de Facebook y banco de historias reutilizables (clips que se sortean y no se agotan).
- Reels con página colaboradora (invitación por Graph API; «invited» no significa aceptada).
- Ritmo diario por página (PLAN_RULES): turno de la mañana (8:00 a 9:00) con el video atrasado, TikTok de 13:00 a 15:00
  y turno de la tarde (17:00 a 18:00) con el mismo video de TikTok. Era un acuerdo particular de las tres páginas
  anteriores: en la web debe volverse una configuración por grupo, no un texto fijo.
- Códigos por video (CE-014): requieren que la web tenga biblioteca de videos con código fijo.

## Cómo agregar una capacidad nueva

1. Construir la función en la app y probarla.
2. Actualizar CAPACIDADES (y quitar el «todavía NO puedes…» que ya no aplique).
3. Actualizar MAPA_APP si hay pantalla o botón nuevo.
4. Si necesita datos nuevos, agregarlos a `contexto.py` para que aparezcan en el estado actual.
5. Agregar la prueba en `tests/test_gemini_contexto.py`.
