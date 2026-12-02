import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import { defineConfig } from 'vite'
import { mkdirSync } from 'node:fs'
import { homedir } from 'node:os'
import { dirname, join } from 'node:path'

// Base de datos del DEMO local: solo existe en el servidor de desarrollo (`npm run dev`, apply: 'serve'); nunca entra al build ni a Railway.
// Guarda en una SQLite fuera del repo el estado del demo (grupos, cuentas de muestra, agentes...) para que no se borre al recargar.
// Ruta: variable DK_DEMO_DB, o %USERPROFILE%\dedika_local\dedika_demo.sqlite. Para empezar de cero: abrir /__demo/reiniciar.
function demoDb() {
  return {
    name: 'dedika-demo-db',
    apply: 'serve',
    async configureServer(server) {
      let db
      try {
        const { DatabaseSync } = await import('node:sqlite')
        const ruta = process.env.DK_DEMO_DB || join(homedir(), 'dedika_local', 'dedika_demo.sqlite')
        mkdirSync(dirname(ruta), { recursive: true })
        db = new DatabaseSync(ruta)
        db.exec('CREATE TABLE IF NOT EXISTS demo_estado (clave TEXT PRIMARY KEY, valor TEXT NOT NULL, actualizado TEXT NOT NULL)')
        server.config.logger.info(`  Base del demo: ${ruta}`)
      } catch (e) {
        server.config.logger.warn(`  Base del demo no disponible (${e.message}): el demo seguirá en memoria.`)
        return
      }
      const todo = () => Object.fromEntries(db.prepare('SELECT clave, valor FROM demo_estado').all().map((r) => [r.clave, JSON.parse(r.valor)]))
      const guardar = db.prepare('INSERT INTO demo_estado (clave, valor, actualizado) VALUES (?, ?, ?) ON CONFLICT(clave) DO UPDATE SET valor = excluded.valor, actualizado = excluded.actualizado')
      const json = (res, codigo, cuerpo) => { res.statusCode = codigo; res.setHeader('Content-Type', 'application/json'); res.end(JSON.stringify(cuerpo)) }

      server.middlewares.use('/__demo/reiniciar', (_req, res) => {
        db.exec('DELETE FROM demo_estado')
        res.statusCode = 302; res.setHeader('Location', '/cuenta'); res.end()
      })
      server.middlewares.use('/__demo/todo', (req, res) => {
        if (req.method === 'GET') return json(res, 200, todo())
        if (req.method !== 'PUT') return json(res, 405, { error: 'metodo' })
        const partes = []; let tam = 0
        req.on('data', (c) => { tam += c.length; if (tam > 8 * 1024 * 1024) req.destroy(); else partes.push(c) })
        req.on('end', () => {
          try {
            const datos = JSON.parse(Buffer.concat(partes).toString('utf8'))
            if (!datos || typeof datos !== 'object' || Array.isArray(datos)) return json(res, 400, { error: 'forma' })
            const ahora = new Date().toISOString()
            db.exec('BEGIN')
            try { for (const [k, v] of Object.entries(datos)) guardar.run(String(k).slice(0, 120), JSON.stringify(v), ahora); db.exec('COMMIT') } catch (e) { db.exec('ROLLBACK'); throw e }
            json(res, 200, { ok: true })
          } catch { json(res, 400, { error: 'datos' }) }
        })
      })
    },
  }
}

// Flask sirve lo compilado desde static_dist (ver app/__init__.py). Se sube compilado al repo.
export default defineConfig({
  plugins: [react(), tailwindcss(), demoDb()],
  build: { outDir: 'static_dist', emptyOutDir: true },
  server: { host: '0.0.0.0', port: 3000, proxy: { '/api': 'http://localhost:8000' } },
})
