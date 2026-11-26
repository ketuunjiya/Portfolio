/* Admin dashboard: log in, add / edit / delete / reorder work and client projects, view enquiries.
   Everything here talks to /api/admin/*, which the server only allows after a password login. */
(() => {
  const app = document.getElementById("app");
  const topActions = document.getElementById("top-actions");
  const toastEl = document.getElementById("toast");
  const CATEGORIES_FALLBACK = { identity: "Brand identity", digital: "UI/UX", graphic: "Graphic design", motion: "Motion" };
  let state = { me: null, projects: [], categories: CATEGORIES_FALLBACK };

  function h(tag, attrs, ...kids) {
    const n = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v == null || v === false) continue;
      if (k === "class") n.className = v;
      else if (k === "text") n.textContent = v;
      else if (k === "value") n.value = v;
      else if (k === "checked") n.checked = !!v;
      else if (k.startsWith("on")) n.addEventListener(k.slice(2), v);
      else n.setAttribute(k, v === true ? "" : v);
    }
    for (const kid of kids.flat()) {
      if (kid == null || kid === false) continue;
      n.append(kid.nodeType ? kid : document.createTextNode(kid));
    }
    return n;
  }
  const splitTitle = (t) => { const m = t.match(/^(.*?)\s*\(([^)]+)\)\s*$/); return m ? m[1] : t; };

  let toastTimer;
  function toast(text) {
    toastEl.textContent = text;
    toastEl.classList.add("show");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => toastEl.classList.remove("show"), 2600);
  }

  async function api(method, path, body, raw) {
    const headers = { "X-Requested-With": "kp-admin" };
    let payload;
    if (raw) { payload = raw; headers["Content-Type"] = raw.type || "application/octet-stream"; }
    else if (body !== undefined) { payload = JSON.stringify(body); headers["Content-Type"] = "application/json"; }
    const r = await fetch("api/admin/" + path, { method, headers, body: payload, credentials: "same-origin" });
    let data = null;
    try { data = await r.json(); } catch (e) { /* not json */ }
    if (!r.ok) {
      const err = new Error((data && data.error) || "Something went wrong.");
      err.status = r.status;
      throw err;
    }
    return data;
  }

  const msg = (kind, text) => h("div", { class: "msg " + kind, role: kind === "err" ? "alert" : "status", text });

  // ------------------------------------------------------------ screens
  function screenNoServer() {
    topActions.replaceChildren();
    app.replaceChildren(h("div", { class: "card narrow" },
      h("h1", { text: "Start the server first" }),
      h("p", { class: "adm-lead" }, "The admin needs the portfolio server, because that is where the database lives. In VS Code, open a terminal and run ", h("code", { text: "python server.py" }), ", then open ", h("code", { text: "http://127.0.0.1:8000/admin.html" }), ".")));
  }

  function authForm({ title, lead, button, setup }) {
    topActions.replaceChildren(h("a", { class: "btn light small", href: "index.html", text: "View site" }));
    const pw = h("input", { type: "password", id: "pw", autocomplete: setup ? "new-password" : "current-password", required: true, minlength: setup ? "8" : null });
    const pw2 = setup ? h("input", { type: "password", id: "pw2", autocomplete: "new-password", required: true, minlength: "8" }) : null;
    const err = h("div");
    const submit = h("button", { class: "btn", type: "submit", text: button });
    const form = h("form", {
      onsubmit: async (e) => {
        e.preventDefault();
        err.replaceChildren();
        if (setup && pw.value !== pw2.value) { err.append(msg("err", "The two passwords do not match.")); return; }
        submit.disabled = true;
        try {
          await api("POST", setup ? "setup" : "login", { password: pw.value });
          await boot();
        } catch (ex) {
          err.append(msg("err", ex.message));
          submit.disabled = false;
        }
      },
    },
      err,
      h("label", { class: "field" }, h("span", { text: setup ? "New password" : "Password" }), pw, setup ? h("small", { text: "At least 8 characters. Only you will know it." }) : null),
      setup ? h("label", { class: "field" }, h("span", { text: "Repeat password" }), pw2) : null,
      submit);
    app.replaceChildren(h("div", { class: "card narrow" }, h("h1", { text: title }), h("p", { class: "adm-lead", text: lead }), form));
    pw.focus();
  }

  function topBar() {
    topActions.replaceChildren(
      h("a", { class: "btn light small", href: "index.html", text: "View site" }),
      h("button", { class: "btn small", type: "button", text: "Log out", onclick: async () => { await api("POST", "logout"); location.hash = ""; await boot(); } }));
  }

  function tabs(active) {
    const items = [["work", "Work"], ["clients", "Clients"], ["enquiries", "Enquiries"], ["account", "Account"]];
    return h("div", { class: "tabs", role: "tablist" }, items.map(([k, label]) =>
      h("button", { type: "button", role: "tab", "aria-pressed": String(k === active), text: label, onclick: () => (location.hash = "#list/" + k) })));
  }

  async function loadProjects() {
    const d = await api("GET", "projects");
    state.projects = d.projects;
    state.categories = d.categories || CATEGORIES_FALLBACK;
  }

  async function screenList(section, query = "") {
    topBar();
    if (!query) await loadProjects();
    const all = state.projects.filter((p) => p.section === section);
    const q = query.toLowerCase();
    const items = q ? all.filter((p) => p.title.toLowerCase().includes(q)) : all;
    const label = section === "work" ? "Work" : "Clients";
    const rows = items.length
      ? items.map((p, i) => h("div", { class: "row" },
          h("img", { src: p.cover, alt: "", loading: "lazy" }),
          h("div", null,
            h("h3", { text: splitTitle(p.title) }),
            h("p", null, h("span", { class: "tag", text: state.categories[p.category] || p.category }),
              p.published ? null : h("span", { class: "tag draft", text: "Draft" }),
              p.images.length + (p.images.length === 1 ? " gallery photo" : " gallery photos"))),
          h("div", { class: "row-actions" },
            q ? null : [
              h("button", { class: "btn light small", type: "button", "aria-label": "Move to top", title: "Move to top", disabled: i === 0, text: "⤒", onclick: () => move(p.id, "top", section) }),
              h("button", { class: "btn light small", type: "button", "aria-label": "Move up", disabled: i === 0, text: "↑", onclick: () => move(p.id, "up", section) }),
              h("button", { class: "btn light small", type: "button", "aria-label": "Move down", disabled: i === items.length - 1, text: "↓", onclick: () => move(p.id, "down", section) })],
            h("a", { class: "btn light small", href: "project.html?id=" + encodeURIComponent(p.id), text: "View" }),
            h("a", { class: "btn small", href: "#edit/" + p.id, text: "Edit" }),
            h("button", { class: "btn danger small", type: "button", text: "Delete", onclick: () => remove(p, section) }))))
      : [h("div", { class: "row-empty", text: q ? "Nothing matches your search." : `No ${label.toLowerCase()} yet. Add your first one.` })];
    const search = h("input", { class: "adm-search", type: "search", placeholder: `Search ${label.toLowerCase()}`, "aria-label": "Search projects", value: query,
      oninput: (e) => { const v = e.target.value; clearTimeout(search._t); search._t = setTimeout(async () => { await screenList(section, v.trim()); const el = document.querySelector(".adm-search"); el.focus(); el.setSelectionRange(v.length, v.length); }, 200); } });
    app.replaceChildren(
      h("h1", { text: "Your portfolio" }),
      h("p", { class: "adm-lead", text: "Everything you change here updates the public site straight away. Visitors never see these controls." }),
      tabs(section),
      h("div", { class: "bar" },
        h("h2", { text: `${label} (${all.length})` }),
        h("div", { class: "bar-right" }, all.length > 6 ? search : null,
          h("a", { class: "btn", href: "#new/" + section, text: section === "work" ? "+ Add work" : "+ Add client project" }))),
      h("div", { class: "rows" }, rows));
  }

  async function move(id, direction, section) {
    try { await api("POST", `projects/${encodeURIComponent(id)}/move`, { direction }); await screenList(section); toast(direction === "top" ? "Moved to top" : "Moved"); }
    catch (e) { toast(e.message); }
  }

  async function remove(p, section) {
    if (!confirm(`Delete "${splitTitle(p.title)}"? This also removes its uploaded images and cannot be undone.`)) return;
    try { await api("DELETE", "projects/" + encodeURIComponent(p.id)); toast("Deleted"); await screenList(section); }
    catch (e) { toast(e.message); }
  }

  async function screenEnquiries() {
    topBar();
    const { enquiries } = await api("GET", "enquiries");
    app.replaceChildren(
      h("h1", { text: "Your portfolio" }), h("p", { class: "adm-lead", text: "Messages sent through the contact form." }), tabs("enquiries"),
      h("div", { class: "rows" }, enquiries.length ? enquiries.map((q) =>
        h("article", { class: "enq" },
          h("header", null, h("h3", { text: q.name + " · " + q.type }), h("span", { class: "when", text: new Date(q.created_at.replace(" ", "T") + "Z").toLocaleString() })),
          h("p", { text: q.details }),
          h("button", { class: "btn danger small", type: "button", text: "Delete", onclick: async () => { if (confirm("Delete this enquiry?")) { await api("DELETE", "enquiries/" + q.id); screenEnquiries(); } } })))
        : [h("div", { class: "row-empty", text: "No enquiries yet." })]));
  }

  function siteCard() {
    const out = h("div");
    const input = h("input", { type: "text", placeholder: "https://yourname.com", inputmode: "url", autocomplete: "off" });
    const hint = h("p", { class: "adm-muted" });
    const show = (d) => {
      input.value = d.siteUrl || "";
      hint.replaceChildren("Sitemap for Google: ", h("code", { text: d.effective + "/sitemap.xml" }));
    };
    api("GET", "site").then((d) => { show(d); if (d.fromEnv) { input.disabled = true; out.append(msg("ok", "The address is set by the SITE_URL environment variable.")); } }).catch(() => {});
    const form = h("form", {
      onsubmit: async (e) => {
        e.preventDefault(); out.replaceChildren();
        try { show(await api("POST", "site", { siteUrl: input.value.trim() })); out.append(msg("ok", "Saved. Search engines will now see this address.")); }
        catch (ex) { out.append(msg("err", ex.message)); }
      },
    }, out,
      h("label", { class: "field" }, h("span", { text: "Website address" }), input,
        h("small", { text: "Your real domain once the site is online, for example https://ketupatel.com. Used for Google's canonical links, sitemap and social previews." })),
      h("button", { class: "btn", type: "submit", text: "Save address" }), hint);
    return h("div", { class: "card" }, h("h2", { text: "Website address (SEO)" }), form);
  }

  function screenAccount() {
    topBar();
    const out = h("div");
    const cur = h("input", { type: "password", autocomplete: "current-password", required: true });
    const nw = h("input", { type: "password", autocomplete: "new-password", required: true, minlength: "8" });
    const form = h("form", {
      onsubmit: async (e) => {
        e.preventDefault(); out.replaceChildren();
        try { await api("POST", "password", { current: cur.value, new: nw.value }); out.append(msg("ok", "Password changed.")); form.reset(); }
        catch (ex) { out.append(msg("err", ex.message)); }
      },
    }, out,
      h("label", { class: "field" }, h("span", { text: "Current password" }), cur),
      h("label", { class: "field" }, h("span", { text: "New password" }), nw, h("small", { text: "At least 8 characters." })),
      h("button", { class: "btn", type: "submit", text: "Change password" }));
    app.replaceChildren(h("h1", { text: "Your portfolio" }), h("p", { class: "adm-lead", text: "Password and backup." }), tabs("account"),
      h("div", { class: "editor-grid" },
        h("div", { class: "card" }, h("h2", { text: "Change password" }),
          state.me.passwordFromEnv ? h("p", { class: "adm-muted", text: "Your password is set with the ADMIN_PASSWORD environment variable, so it can only be changed there." }) : form),
        siteCard(),
        h("div", { class: "card" }, h("h2", { text: "Backup" }),
          h("p", { class: "adm-lead", text: "Download all projects and enquiries as a JSON file. The database itself is the file database/portfolio.sqlite3. Copy it to back up everything, including uploaded images in assets/uploads." }),
          h("a", { class: "btn", href: "api/admin/export", download: "portfolio-backup.json", text: "Download backup" }))));
  }

  // ------------------------------------------------------------- editor
  // Shrinks big photos in the browser before upload (keeps the site fast with 100 projects).
  async function prepare(file, maxEdge) {
    if (!/^image\/(jpeg|png|webp)$/.test(file.type)) return file; // GIFs are uploaded as they are
    try {
      const bmp = await createImageBitmap(file);
      const scale = Math.min(1, maxEdge / Math.max(bmp.width, bmp.height));
      if (scale === 1 && file.size < 1.2 * 1024 * 1024) { bmp.close && bmp.close(); return file; }
      const canvas = document.createElement("canvas");
      canvas.width = Math.round(bmp.width * scale);
      canvas.height = Math.round(bmp.height * scale);
      canvas.getContext("2d").drawImage(bmp, 0, 0, canvas.width, canvas.height);
      bmp.close && bmp.close();
      const blob = await new Promise((res) => canvas.toBlob(res, "image/webp", 0.86));
      return blob && blob.size < file.size ? blob : file;
    } catch (e) { return file; }
  }

  async function screenEditor(id, newSection) {
    topBar();
    await loadProjects();
    const existing = id ? state.projects.find((p) => p.id === id) : null;
    if (id && !existing) { app.replaceChildren(msg("err", "That project no longer exists."), h("a", { class: "btn light", href: "#list/work", text: "Back" })); return; }
    const p = existing || { section: newSection || "work", title: "", subtitle: "", category: "identity", description: "", cover: null, images: [], logo: null, published: true };
    const model = { cover: p.cover, images: [...p.images], logo: p.logo };

    const err = h("div");
    const title = h("input", { type: "text", maxlength: "120", required: true, value: p.title, id: "f-title" });
    const subtitle = h("input", { type: "text", maxlength: "200", value: p.subtitle });
    const category = h("select", null, Object.entries(state.categories).map(([k, v]) => h("option", { value: k, text: v })));
    category.value = p.category;
    const description = h("textarea", { maxlength: "8000", value: p.description });
    const published = h("input", { type: "checkbox", checked: p.published });
    const section = (v, label) => h("label", null, h("input", { type: "radio", name: "section", value: v, checked: p.section === v }), h("span", { text: label }));
    const sectionBox = h("div", { class: "seg" }, section("work", "Work"), section("clients", "Client project"));
    const coverBox = h("div", { class: "cover-box" });
    const thumbs = h("div", { class: "thumbs" });
    const logoBox = h("div", { class: "logo-prev" });
    const status = h("p", { class: "adm-muted", role: "status" });
    const coverStatus = h("p", { class: "adm-muted", role: "status" });

    function renderCover() {
      coverBox.replaceChildren(...(model.cover
        ? [h("img", { src: model.cover, alt: "Cover image preview" }),
           h("button", { class: "btn light small", type: "button", text: "Remove cover", onclick: () => { model.cover = null; renderCover(); } })]
        : [h("span", { class: "adm-muted", text: "No cover yet" })]));
    }
    function renderImages() {
      thumbs.replaceChildren(...model.images.map((src, i) => h("div", { class: "thumb" },
        h("img", { src, alt: `Photo ${i + 1}` }),
        h("div", null,
          h("button", { type: "button", "aria-label": "Move earlier", disabled: i === 0, text: "←", onclick: () => { [model.images[i - 1], model.images[i]] = [model.images[i], model.images[i - 1]]; renderImages(); } }),
          h("button", { type: "button", "aria-label": "Move later", disabled: i === model.images.length - 1, text: "→", onclick: () => { [model.images[i + 1], model.images[i]] = [model.images[i], model.images[i + 1]]; renderImages(); } }),
          h("button", { type: "button", "aria-label": "Remove photo", text: "✕", onclick: () => { model.images.splice(i, 1); renderImages(); } })))));
    }
    function renderLogo() {
      logoBox.replaceChildren(...(model.logo
        ? [h("img", { src: model.logo, alt: "Logo preview" }), h("button", { class: "btn light small", type: "button", text: "Remove logo", onclick: () => { model.logo = null; renderLogo(); } })]
        : []));
    }
    const LIMITS = { cover: 1600, images: 2200, logo: 900 };
    async function upload(files, target) {
      let list = [...files].filter((f) => f.type.startsWith("image/"));
      if (target !== "images") list = list.slice(0, 1);
      const st = target === "cover" ? coverStatus : status;
      if (!list.length) { st.textContent = "Choose image files (JPG, PNG, WebP or GIF)."; return; }
      for (let i = 0; i < list.length; i++) {
        st.textContent = list.length > 1 ? `Uploading ${i + 1} of ${list.length}…` : "Uploading…";
        try {
          const blob = await prepare(list[i], LIMITS[target]);
          const { url } = await api("POST", "upload", undefined, blob);
          if (target === "logo") { model.logo = url; renderLogo(); }
          else if (target === "cover") { model.cover = url; renderCover(); }
          else { model.images.push(url); renderImages(); }
        } catch (ex) { st.textContent = ""; err.replaceChildren(msg("err", `${list[i].name}: ${ex.message}`)); return; }
      }
      st.textContent = "Uploaded.";
    }
    const picker = (multiple, target, labelText) => {
      const input = h("input", { type: "file", accept: "image/*", multiple: multiple || null, hidden: true, onchange: () => { upload(input.files, target); input.value = ""; } });
      return [input, h("button", { class: "btn light small", type: "button", text: labelText, onclick: () => input.click() })];
    };
    const drop = h("div", { class: "drop" }, "Drag photos here, or", h("br"), ...picker(true, "images", "Choose photos"));
    ["dragenter", "dragover"].forEach((ev) => drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.add("over"); }));
    ["dragleave", "drop"].forEach((ev) => drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.remove("over"); }));
    drop.addEventListener("drop", (e) => upload(e.dataTransfer.files, "images"));

    const coverField = h("div", { class: "field" }, h("span", { text: "Cover image" }),
      h("div", { class: "cover-row" }, coverBox, h("div", null, ...picker(false, "cover", model.cover ? "Replace cover" : "Choose cover"), coverStatus)),
      h("small", { text: "Shown on the Work and Clients pages. A portrait image (4:5) looks best." }));
    const logoField = h("div", { class: "field" }, h("span", { text: "Client logo" }), ...picker(false, "logo", "Upload logo"), logoBox, h("small", { text: "Shown in the logo row on the Clients page. A PNG or WebP with a plain or transparent background works best." }));
    const syncLogoVisibility = () => { logoField.hidden = sectionBox.querySelector("input:checked").value !== "clients"; };
    sectionBox.addEventListener("change", syncLogoVisibility);

    const save = h("button", { class: "btn", type: "submit", text: existing ? "Save changes" : "Publish" });
    const form = h("form", {
      onsubmit: async (e) => {
        e.preventDefault();
        err.replaceChildren();
        if (!title.value.trim()) { err.append(msg("err", "Add a title.")); title.focus(); return; }
        if (!model.cover) { err.append(msg("err", "Add a cover image.")); return; }
        const sec = sectionBox.querySelector("input:checked").value;
        const body = { section: sec, title: title.value.trim(), subtitle: subtitle.value.trim(), category: category.value, description: description.value.trim(), cover: model.cover, images: model.images, logo: sec === "clients" ? model.logo : null, published: published.checked };
        save.disabled = true;
        try {
          if (existing) await api("PUT", "projects/" + encodeURIComponent(existing.id), body); else await api("POST", "projects", body);
          toast(existing ? "Saved" : "Published");
          location.hash = "#list/" + sec;
        } catch (ex) { err.append(msg("err", ex.message)); save.disabled = false; }
      },
    },
      err,
      h("div", { class: "editor-grid" },
        h("div", null,
          h("div", { class: "field" }, h("span", { text: "Section" }), sectionBox),
          h("label", { class: "field" }, h("span", { text: "Title" }), title, h("small", { text: "Tip: add the project type in brackets, like SORVAQ (CLOTHING BRAND DESIGN). It becomes the subtitle and helps Google understand the project." })),
          h("label", { class: "field" }, h("span", { text: "One-line summary" }), subtitle),
          h("label", { class: "field" }, h("span", { text: "Category" }), category, h("small", { text: "Controls the filter buttons on the Work page." })),
          logoField,
          h("label", { class: "field" }, h("span", { text: "Description" }), description, h("small", { text: "Leave a blank line between paragraphs. The first paragraph is used as the Google description, so start with what the project is and who it is for." }))),
        h("div", null,
          coverField,
          h("div", { class: "field" }, h("span", { text: "Gallery photos" }), drop, status, thumbs, h("small", { text: "Add as many as you like. They show on the project page after the cover. Use the arrows to reorder." })),
          h("label", { class: "check" }, published, h("span", null, "Published", h("br"), h("small", { class: "adm-muted", text: "Untick to keep it as a draft that only you can see." }))))),
      h("div", { class: "save-row" }, save, h("a", { class: "btn light", href: "#list/" + (existing ? existing.section : newSection || "work"), text: "Cancel" })));

    renderCover(); renderImages(); renderLogo(); syncLogoVisibility();
    app.replaceChildren(h("h1", { text: existing ? "Edit project" : "Add a project" }), h("p", { class: "adm-lead", text: existing ? "Changes appear on the site as soon as you save." : "It goes live as soon as you publish." }), form);
    title.focus();
  }

  // ------------------------------------------------------------- router
  async function route() {
    if (!state.me || !state.me.admin) return;
    const [kind, arg] = location.hash.replace(/^#/, "").split("/");
    try {
      if (kind === "new") return await screenEditor(null, arg === "clients" ? "clients" : "work");
      if (kind === "edit") return await screenEditor(decodeURIComponent(arg || ""));
      if (kind === "list" && arg === "enquiries") return await screenEnquiries();
      if (kind === "list" && arg === "account") return screenAccount();
      return await screenList(kind === "list" && arg === "clients" ? "clients" : "work");
    } catch (e) {
      if (e.status === 401) { await boot(); return; }
      app.replaceChildren(msg("err", e.message));
    }
  }

  async function boot() {
    try {
      const r = await fetch("api/admin/me", { credentials: "same-origin" });
      if (!(r.headers.get("content-type") || "").includes("json")) throw new Error("no server");
      state.me = await r.json();
    } catch (e) { screenNoServer(); return; }
    if (!state.me.configured) return authForm({ title: "Set your admin password", lead: "This is the first time the admin is opened. Choose a password. Only people who know it can add, edit or delete projects.", button: "Create password and log in", setup: true });
    if (!state.me.admin) return authForm({ title: "Log in", lead: "Only the site owner can manage projects.", button: "Log in" });
    await route();
  }

  window.addEventListener("hashchange", route);
  boot();
})();
