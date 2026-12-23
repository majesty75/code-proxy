import '@fontsource-variable/geist'
import '@fontsource-variable/jetbrains-mono'
import './styles/theme.css'
import './styles/workbench.css'
import './styles/charts.css'
import './styles/features.css'
import { createRoot } from 'react-dom/client'
import { App } from './app/App'

for (const type of ['dragover', 'drop']) window.addEventListener(type, (event) => event.preventDefault())
createRoot(document.getElementById('root')!).render(<App />)
