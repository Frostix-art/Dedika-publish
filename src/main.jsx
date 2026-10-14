import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'
import './index.css'
import App from './App.jsx'
import { AuthGate } from './auth.jsx'
import { initMockFetchInterceptor } from './mockService.js'

// Inicializar interceptor de API simulada para desarrollo y ejecución en navegador
initMockFetchInterceptor()

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <BrowserRouter>
      <AuthGate>
        <App />
      </AuthGate>
    </BrowserRouter>
  </StrictMode>,
)
