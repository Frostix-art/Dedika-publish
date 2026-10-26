import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './tema.js'
import './index.css'
import './oscuro.css'
import App from './App.jsx'
import BotonIdioma from './i18n/BotonIdioma.jsx'
import { iniciarTraduccion } from './i18n/index.js'

iniciarTraduccion()

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <App />
    <BotonIdioma />
  </StrictMode>,
)
