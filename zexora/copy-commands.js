document.querySelectorAll(".zx-command").forEach((card) => {
  const button = card.querySelector("button");
  const code = card.querySelector("code");
  const status = card.querySelector("[role=status]");
  button.hidden = false;
  button.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(code.textContent);
      status.textContent = "Команда скопирована";
    } catch {
      const range = document.createRange();
      range.selectNodeContents(code);
      const selection = window.getSelection();
      selection.removeAllRanges();
      selection.addRange(range);
      status.textContent = "Команда выделена. Скопируй её вручную.";
    }
  });
});
