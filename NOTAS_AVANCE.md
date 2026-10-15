# Notas de avance (decisiones que no se deben perder)

## TikTok por BulkPublish: la publicación manual NO es el camino normal
- El objetivo de BulkPublish es **eliminar** el paso de subir a mano. Cada página de Facebook tiene su YouTube y su TikTok enlazados (por el nombre de la página, PAGE_n_NAME).
- "Manual" es solo el último recurso: cuando un video de plano no se puede subir por ninguna vía. Ahí se marca como manual.
- Pendiente para después: ese caso "manual" debe implementarse igual en **todas** las páginas y redes (Facebook, YouTube y TikTok), no solo en TikTok.
- Reglas vigentes: una API key = una cuenta de TikTok; una publicación al día por cuenta; las programadas se guardan en local y se publican a su hora; las directas salen al momento.
- Reintento: si el usuario pide repetir una publicación (porque falló o quedó sin confirmar), Gema usa `reintentar: true` y no se bloquea.
- Gema lee el estado real (biblioteca de Facebook, publicaciones de TikTok, subidas de YouTube), no solo el JSON del registro.
