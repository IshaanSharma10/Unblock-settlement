import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import Merchant from './Merchant.jsx'
import Reviewer from './Reviewer.jsx'
import './styles.css'

const Screen = location.pathname.startsWith('/reviewer') ? Reviewer : Merchant

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <Screen />
  </StrictMode>,
)
