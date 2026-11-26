/* Shared behaviour: "Book a call" dialog and the contact form. */
(() => {
  function wireDialog(dialog, openers) {
    if (!dialog) return;
    openers.forEach((b) => b.addEventListener("click", () => dialog.showModal()));
    dialog.querySelector(".close")?.addEventListener("click", () => dialog.close());
    dialog.addEventListener("click", (e) => {
      if (e.target !== dialog) return;
      const r = dialog.getBoundingClientRect();
      if (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom) dialog.close();
    });
  }
  wireDialog(document.getElementById("call-dialog"), document.querySelectorAll("[data-call]"));

  const form = document.getElementById("brief");
  if (!form) return;
  form.addEventListener("input", (e) => e.target.setCustomValidity?.(""));
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const name = form.elements.name;
    const details = form.elements.details;
    [name, details].forEach((f) => f.setCustomValidity(f.value.trim() ? "" : "Please fill in this field."));
    if (!form.reportValidity()) return;

    const d = new FormData(form);
    const message = `Hi Ketu! I’m ${d.get("name").trim()}.\n\nProject: ${d.get("type")}\n\n${d.get("details").trim()}\n\nI’d like to discuss this project with you.`;
    const link = document.getElementById("whatsapp-enquiry");
    link.href = "https://wa.me/917778004027?text=" + encodeURIComponent(message);
    const status = document.querySelector("#brief-result [role=status]");
    const button = form.querySelector("[type=submit]");
    button.disabled = true;
    try {
      const response = await fetch("/api/enquiries", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(Object.fromEntries(d)),
      });
      if (!response.ok) throw new Error("save failed");
      status.textContent = "Your enquiry has been saved. Open WhatsApp to send your message too.";
      form.reset();
    } catch (err) {
      // Still let the visitor reach you: WhatsApp does not need the database.
      status.textContent = "Your enquiry could not be saved here, but you can send it on WhatsApp.";
    } finally {
      link.hidden = false;
      document.getElementById("brief-result").hidden = false;
      button.disabled = false;
    }
  });
})();
