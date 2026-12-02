// Service worker: atajo de teclado (Alt+Shift+F) que ordena rellenar la pestaña activa.
chrome.commands.onCommand.addListener(async (command) => {
  if (command !== "fill-page") return;
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  if (tab && tab.id != null) chrome.tabs.sendMessage(tab.id, { type: "fill" });
});
