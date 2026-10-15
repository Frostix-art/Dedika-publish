# Respaldo de ENCRYPTION_KEY (Etapa 2)

Los tokens OAuth de YouTube y TikTok se guardan cifrados con Fernet cuando existe la
variable `ENCRYPTION_KEY`. **Si esa clave se pierde, los tokens guardados quedan
irrecuperables** y hay que reconectar cada canal y cada cuenta desde la app.

## Generar la clave (una sola vez)

```
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Copia el resultado (44 caracteres terminados en `=`) y ponlo en Railway > Variables como
`ENCRYPTION_KEY`. No la subas a git ni la pegues en el chat.

## Respaldo FUERA de Railway (obligatorio)

Guarda una copia de la clave en al menos DOS lugares que no sean Railway:
1. Un gestor de contrasenas (Bitwarden, 1Password, etc.).
2. Un papel o archivo cifrado en un lugar fisico distinto a tu PC.

Railway no te deja volver a ver una variable si alguien la borra por error: sin respaldo
externo no hay forma de recuperarla.

## Orden seguro para activar el cifrado

1. Respalda la base: `pg_dump` desde tu PC con la conexion publica de la base (no desde el
   contenedor de Railway).
2. Define `ENCRYPTION_KEY` en Railway y despliega. Al obtener el candado, la instancia
   cifra los tokens existentes UNA sola vez (marca `crypto_tokens_v1` en `migration_status`).
3. Comprueba en la app que publicar y refrescar tokens siguen funcionando.
4. Las columnas NO se borran; los valores cifrados llevan el prefijo `enc:v1:`.

## Si algo sale mal (reversa)

Con la MISMA clave: `python crypto_tokens.py rollback` devuelve los tokens a texto plano y
borra la marca. Despues puedes quitar `ENCRYPTION_KEY`.

## Si la clave se perdio o es otra

El log mostrara `ENCRYPTION_KEY incorrecta` y publicar fallara con un error claro (nunca se
usa texto cifrado como si fuera un token). Solucion: reconectar los canales de YouTube y las
cuentas de TikTok desde la app; los tokens nuevos se guardan cifrados con la clave nueva.

## Rotar la clave

Hoy no esta soportado. Para cambiarla: `rollback` con la clave vieja, definir la nueva y
reiniciar para que la migracion cifre de nuevo.
