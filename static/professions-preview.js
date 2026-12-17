// Page script for professions-preview.html: reads professions.json once and draws the preview. Relative URL, proxy-safe like chat.js.
import { renderPreview, validatePalette } from './profession-palette.js';

const root = document.getElementById('palette-root');
const status = document.getElementById('palette-status');

fetch('professions.json')
  .then((r) => {
    if (!r.ok) throw new Error('HTTP ' + r.status);
    return r.json();
  })
  .then((data) => {
    renderPreview(root, data);
    const problems = validatePalette(data);
    status.textContent = problems.length ? 'Check the palette: ' + problems.join('; ') : 'The owner approves these previews before the final colours are set.';
  })
  .catch((e) => {
    status.textContent = 'The colour list could not be read (' + e.message + '). Reload the page to try again.';
  });
