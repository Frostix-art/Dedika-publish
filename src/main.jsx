import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './tema.js'
import './index.css'
import './oscuro.css'
import App from './App.jsx'
import BotonIdioma from './i18n/BotonIdioma.jsx'
import { iniciarTraduccion } from './i18n/index.js'
import { cargarDemo } from './demoDb.js'

iniciarTraduccion()

// En `npm run dev` primero se lee la base de la prueba local (para que no se borre al recargar); en producción no hace nada.
cargarDemo().finally(() => {
  createRoot(document.getElementById('root')).render(
    <StrictMode>
      <App />
      <BotonIdioma />
    </StrictMode>,
  )
})
