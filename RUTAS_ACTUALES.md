# RUTAS ACTUALES - Contrato de la API (Dedika Studio Publisher)

Generado desde `app.url_map` del servidor real. Commit base: `4e7f3ce`. Total: **120 rutas**.

## Regla
Ninguna ruta de esta lista puede cambiar su **metodo**, su **ruta** ni la **forma de su respuesta**. Se pueden cambiar cosas por dentro, pero hacia afuera todo debe responder igual. Toda ruta nueva exige sesion iniciada (el `before_request` de `auth.py` ya lo hace para `/api/` y `/media/`).

Rutas publicas (sin login) hoy: `/api/auth/me`, `/api/auth/login`, `/api/auth/setup`, `/api/auth/logout` y las rutas de la pagina web (SPA): `/` y `/<path:path>`, que solo sirven el frontend. Ninguna mas, y no se agregan.

## Resumen por grupo

| Grupo | Rutas |
|---|---|
| `(no-api)` | 3 |
| `/api/accounts` | 1 |
| `/api/analytics` | 2 |
| `/api/assistant` | 3 |
| `/api/auth` | 8 |
| `/api/cache` | 1 |
| `/api/compare` | 2 |
| `/api/evaluation` | 1 |
| `/api/gema` | 11 |
| `/api/global` | 3 |
| `/api/jobs` | 3 |
| `/api/library` | 6 |
| `/api/notifications` | 1 |
| `/api/pages` | 1 |
| `/api/paginas` | 2 |
| `/api/publications` | 5 |
| `/api/publish` | 1 |
| `/api/registro` | 1 |
| `/api/salud` | 3 |
| `/api/stories` | 3 |
| `/api/super` | 11 |
| `/api/tiktok` | 29 |
| `/api/tokens` | 1 |
| `/api/tracking` | 1 |
| `/api/youtube` | 17 |

## Fuera de /api (3)

| Metodos | Ruta | Funcion |
|---|---|---|
| GET | `/` | `spa_index` |
| GET | `/<path:path>` | `spa_index` |
| GET | `/media/thumbnails/<path:filename>` | `media_thumbnail` |

## /api/accounts (1)

| Metodos | Ruta | Funcion |
|---|---|---|
| GET | `/api/accounts` | `api_accounts` |

## /api/analytics (2)

| Metodos | Ruta | Funcion |
|---|---|---|
| GET | `/api/analytics` | `api_analytics` |
| POST | `/api/analytics/refresh` | `api_analytics_refresh` |

## /api/assistant (3)

| Metodos | Ruta | Funcion |
|---|---|---|
| POST | `/api/assistant/chat` | `api_assistant_chat` |
| POST | `/api/assistant/clear-history` | `api_assistant_clear_history` |
| GET | `/api/assistant/history` | `api_assistant_history` |

## /api/auth (8)

| Metodos | Ruta | Funcion |
|---|---|---|
| POST | `/api/auth/login` (publica) | `auth_login` |
| POST | `/api/auth/logout` (publica) | `auth_logout` |
| GET | `/api/auth/me` (publica) | `auth_me` |
| POST | `/api/auth/password` | `auth_change_password` |
| POST | `/api/auth/setup` (publica) | `auth_setup` |
| GET | `/api/auth/users` | `auth_users` |
| POST | `/api/auth/users` | `auth_create_user` |
| PATCH | `/api/auth/users/<int:user_id>` | `auth_update_user` |

## /api/cache (1)

| Metodos | Ruta | Funcion |
|---|---|---|
| GET | `/api/cache/status` | `api_cache_status` |

## /api/compare (2)

| Metodos | Ruta | Funcion |
|---|---|---|
| GET | `/api/compare` | `api_compare` |
| POST | `/api/compare/refresh` | `api_compare_refresh` |

## /api/evaluation (1)

| Metodos | Ruta | Funcion |
|---|---|---|
| GET | `/api/evaluation` | `api_evaluation` |

## /api/gema (11)

| Metodos | Ruta | Funcion |
|---|---|---|
| POST | `/api/gema/apply-cancel` | `gema_nueva.apply_cancel` |
| POST | `/api/gema/apply-plan` | `gema_nueva.apply_plan` |
| GET | `/api/gema/conversations` | `gema_nueva.conv_list` |
| POST | `/api/gema/conversations` | `gema_nueva.conv_create` |
| GET | `/api/gema/conversations/<cid>` | `gema_nueva.conv_get` |
| DELETE | `/api/gema/conversations/<cid>` | `gema_nueva.conv_delete` |
| POST | `/api/gema/conversations/<cid>/message` | `gema_nueva.conv_message` |
| POST | `/api/gema/conversations/<cid>/rename` | `gema_nueva.conv_rename` |
| GET | `/api/gema/notes` | `gema_nueva.notes_list` |
| POST | `/api/gema/notes` | `gema_nueva.notes_create` |
| DELETE | `/api/gema/notes/<nid>` | `gema_nueva.notes_delete` |

## /api/global (3)

| Metodos | Ruta | Funcion |
|---|---|---|
| GET | `/api/global/calendar` | `global_stats.global_calendar` |
| GET | `/api/global/evaluation` | `global_stats.global_evaluation` |
| GET | `/api/global/overview` | `global_stats.global_overview` |

## /api/jobs (3)

| Metodos | Ruta | Funcion |
|---|---|---|
| GET | `/api/jobs` | `gema_nueva.jobs_list` |
| GET | `/api/jobs/<jid>` | `gema_nueva.jobs_get` |
| POST | `/api/jobs/<jid>/retry-step` | `gema_nueva.retry_step` |

## /api/library (6)

| Metodos | Ruta | Funcion |
|---|---|---|
| GET | `/api/library` | `api_library` |
| DELETE | `/api/library/<int:entry_id>` | `api_library_delete` |
| POST | `/api/library/<int:entry_id>/mark-published` | `api_library_mark_published` |
| POST | `/api/library/<int:entry_id>/schedule` | `api_library_schedule` |
| POST | `/api/library/apply-mark-published` | `api_library_apply_mark_published` |
| POST | `/api/library/apply-plan` | `api_library_apply_plan` |

## /api/notifications (1)

| Metodos | Ruta | Funcion |
|---|---|---|
| GET | `/api/notifications/collab` | `api_notifications_collab` |

## /api/pages (1)

| Metodos | Ruta | Funcion |
|---|---|---|
| GET | `/api/pages/health` | `api_pages_health` |

## /api/paginas (2)

| Metodos | Ruta | Funcion |
|---|---|---|
| GET | `/api/paginas` | `paginas.paginas_listar` |
| POST | `/api/paginas/enlace` | `paginas.paginas_enlazar` |

## /api/publications (5)

| Metodos | Ruta | Funcion |
|---|---|---|
| GET | `/api/publications` | `api_publications` |
| GET | `/api/publications/<int:pub_id>` | `api_publication_detail` |
| POST | `/api/publications/<int:pub_id>/collab-accepted` | `api_publication_collab_accepted` |
| POST | `/api/publications/<int:pub_id>/collab-invite` | `api_publication_collab_invite` |
| POST | `/api/publications/<int:pub_id>/collab-undo` | `api_publication_collab_undo` |

## /api/publish (1)

| Metodos | Ruta | Funcion |
|---|---|---|
| POST | `/api/publish` | `api_publish` |

## /api/registro (1)

| Metodos | Ruta | Funcion |
|---|---|---|
| GET | `/api/registro/videos` | `api_registro_videos` |

## /api/salud (3)

| Metodos | Ruta | Funcion |
|---|---|---|
| GET | `/api/salud` | `gema_nueva.salud` |
| POST | `/api/salud/run-coherence-check` | `gema_nueva.salud_coherencia` |
| POST | `/api/salud/toggle-dry-run` | `gema_nueva.salud_toggle` |

## /api/stories (3)

| Metodos | Ruta | Funcion |
|---|---|---|
| GET | `/api/stories/overdue` | `api_stories_overdue` |
| POST | `/api/stories/overdue/discard` | `api_stories_overdue_discard` |
| POST | `/api/stories/overdue/publish` | `api_stories_overdue_publish` |

## /api/super (11)

| Metodos | Ruta | Funcion |
|---|---|---|
| POST | `/api/super/apply` | `super_gema.super_apply` |
| POST | `/api/super/cancel-apply` | `super_gema.super_cancel_apply` |
| POST | `/api/super/chat` | `super_gema.super_chat` |
| POST | `/api/super/clear` | `super_gema.super_clear` |
| GET | `/api/super/history` | `super_gema.super_history` |
| GET | `/api/super/jobs/<jid>` | `super_gema.super_job` |
| GET | `/api/super/library` | `super_gema.super_library` |
| POST | `/api/super/plan` | `super_gema.super_plan` |
| POST | `/api/super/tiktok-done` | `super_gema.super_tiktok_done` |
| GET | `/api/super/yt-queue` | `super_gema.yt_queue_list` |
| POST | `/api/super/yt-queue/cancel` | `super_gema.yt_queue_cancel` |

## /api/tiktok (29)

| Metodos | Ruta | Funcion |
|---|---|---|
| DELETE | `/api/tiktok/accounts/<open_id>` | `tiktok.tiktok_remove` |
| GET | `/api/tiktok/analytics` | `tiktok.tiktok_analytics` |
| POST | `/api/tiktok/analytics/refresh` | `tiktok.tiktok_analytics_refresh` |
| POST | `/api/tiktok/assistant/chat` | `tiktok.tiktok_gema_chat` |
| POST | `/api/tiktok/assistant/clear` | `tiktok.tiktok_gema_clear` |
| GET | `/api/tiktok/assistant/history` | `tiktok.tiktok_gema_history` |
| GET | `/api/tiktok/callback` | `tiktok.tiktok_callback` |
| GET | `/api/tiktok/compare` | `tiktok.tiktok_compare` |
| GET | `/api/tiktok/creator-info` | `tiktok.tiktok_creator_info` |
| GET | `/api/tiktok/evaluation` | `tiktok.tiktok_evaluation_get` |
| POST | `/api/tiktok/evaluation` | `tiktok.tiktok_evaluation_save` |
| POST | `/api/tiktok/folders` | `tiktok.tiktok_set_folder` |
| GET | `/api/tiktok/history` | `tiktok.tiktok_history` |
| DELETE | `/api/tiktok/history/<int:draft_id>` | `tiktok.tiktok_history_delete` |
| POST | `/api/tiktok/inbox/send` | `tiktok.tiktok_inbox_send` |
| GET | `/api/tiktok/jobs/<job_id>` | `tiktok.tiktok_job` |
| GET | `/api/tiktok/library` | `tiktok.tiktok_library` |
| GET | `/api/tiktok/login` | `tiktok.tiktok_login` |
| POST | `/api/tiktok/login-chrome` | `tiktok.tiktok_login_chrome` |
| GET | `/api/tiktok/manual` | `tiktok_manual.tiktok_manual_lista` |
| POST | `/api/tiktok/manual/marcar` | `tiktok_manual.tiktok_manual_marcar` |
| POST | `/api/tiktok/manual/sync` | `tiktok_manual.tiktok_manual_sync` |
| GET | `/api/tiktok/media/<int:lib_id>` | `tiktok.tiktok_media` |
| GET | `/api/tiktok/panel` | `tiktok.tiktok_panel` |
| GET | `/api/tiktok/pending` | `tiktok.tiktok_pending` |
| GET | `/api/tiktok/pending-media/<path:name>` | `tiktok.tiktok_pending_media` |
| POST | `/api/tiktok/pick-folder` | `tiktok.tiktok_pick_folder` |
| GET | `/api/tiktok/status` | `tiktok.tiktok_status` |
| POST | `/api/tiktok/upload-draft` | `tiktok.tiktok_upload_draft` |

## /api/tokens (1)

| Metodos | Ruta | Funcion |
|---|---|---|
| GET | `/api/tokens/status` | `api_tokens_status` |

## /api/tracking (1)

| Metodos | Ruta | Funcion |
|---|---|---|
| GET | `/api/tracking` | `api_tracking` |

## /api/youtube (17)

| Metodos | Ruta | Funcion |
|---|---|---|
| GET | `/api/youtube/analytics` | `youtube.youtube_analytics` |
| POST | `/api/youtube/analytics/refresh` | `youtube.youtube_analytics_refresh` |
| POST | `/api/youtube/assistant/chat` | `youtube.youtube_gema_chat` |
| POST | `/api/youtube/assistant/clear` | `youtube.youtube_gema_clear` |
| GET | `/api/youtube/assistant/history` | `youtube.youtube_gema_history` |
| GET | `/api/youtube/callback` | `youtube.youtube_callback` |
| DELETE | `/api/youtube/channels/<channel_id>` | `youtube.youtube_remove` |
| POST | `/api/youtube/folders` | `youtube.youtube_set_folder` |
| GET | `/api/youtube/history` | `youtube.youtube_history` |
| DELETE | `/api/youtube/history/<int:hid>` | `youtube.youtube_history_delete` |
| GET | `/api/youtube/jobs/<job_id>` | `youtube.youtube_job` |
| GET | `/api/youtube/login` | `youtube.youtube_login` |
| POST | `/api/youtube/login-chrome` | `youtube.youtube_login_chrome` |
| GET | `/api/youtube/pending` | `youtube.youtube_pending` |
| POST | `/api/youtube/pick-folder` | `youtube.youtube_pick_folder` |
| GET | `/api/youtube/status` | `youtube.youtube_status` |
| POST | `/api/youtube/upload` | `youtube.youtube_upload` |
