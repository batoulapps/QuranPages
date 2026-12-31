// the copy buttons of all code on a page
document.addEventListener("click", async ({ target }) => {
  if (!target.matches(".code button")) return;
  try {
    await navigator.clipboard.writeText(target.closest(".code").querySelector("pre").textContent);
    target.textContent = "Copied";
  } catch {
    target.textContent = "Copying didn't work";
  }
  setTimeout(() => (target.textContent = "Copy"), 2000);
});
