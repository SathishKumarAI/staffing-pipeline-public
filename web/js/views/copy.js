/* The one clipboard handler. Registered once and used by every view that
   renders `copyable()` from core.js — a second implementation would be a
   second place for the "Copied" state to get out of step. */

import { toast } from '../core.js';
import { click } from '../actions.js';

click.copyval = async (value, b) => {
  try {
    await navigator.clipboard.writeText(value);
  } catch {
    // Clipboard access can be refused; say so rather than looking like it worked.
    return toast('The browser would not let the page write to the clipboard.', true);
  }
  // The tick replaces the icon for a moment. A button that changes width when
  // pressed shifts the row under the pointer, so both glyphs are the same box.
  const use = b.querySelector('use');
  use.setAttribute('href', '#i-check');
  b.classList.add('copied');
  setTimeout(() => {
    use.setAttribute('href', '#i-copy');
    b.classList.remove('copied');
  }, 1400);
};
