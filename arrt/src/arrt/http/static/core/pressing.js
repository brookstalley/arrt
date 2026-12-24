/* Whether a click is an ordinary one, and so the page's to answer. With another button, or
 * a key held, it is the browser's: a new tab or window, or a download. */
export function plainPress(event) {
  return event.button === 0 && !(event.metaKey || event.ctrlKey || event.shiftKey || event.altKey);
}
