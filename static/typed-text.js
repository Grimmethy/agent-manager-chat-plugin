// What is typed in a chat's message box and not sent yet, kept per chat. The page mounts its panes anew on every redraw (multi-chat.js render),
// and a new pane starts with an empty box, so without this the text was lost. In memory only: it does not outlive the page.
export function createTypedText() {
  const texts = new Map();
  return {
    // Remembers the box of one chat; an empty box forgets it.
    keep(chatId, text) {
      if (!chatId) return;
      if (text) texts.set(chatId, text);
      else texts.delete(chatId);
    },
    // The box a chat opens with. `typed` was written before any chat was shown and stays when the chat has nothing of its own.
    open(chatId, prevId, typed) {
      return texts.get(chatId) || (prevId ? '' : typed) || '';
    },
  };
}

export const typedText = createTypedText();
