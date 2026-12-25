import {LanguageProvider} from './i18n';
import {createRoot} from 'react-dom/client';
import App from './App';
import './styles.css';
import './studio.css';
import './hub.css';

createRoot(document.getElementById('root')!).render(
  <LanguageProvider><App /></LanguageProvider>,
);
