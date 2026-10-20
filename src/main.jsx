import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './tema.js'
import './index.css'
import './oscuro.css'
import App from './App.jsx'

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
