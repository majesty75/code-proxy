import '@fontsource-variable/inter'
import '@fontsource/ibm-plex-mono/400.css'
import './theme.css'
import './app.css'
import { createRoot } from 'react-dom/client'
import { App } from './App'

// A file dropped next to a drop box must not replace this page.
for (const type of ['dragover', 'drop']) window.addEventListener(type, (e) => e.preventDefault())

createRoot(document.getElementById('root')!).render(<App />)
