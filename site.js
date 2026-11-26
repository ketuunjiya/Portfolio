/* Work, Clients and Project pages.
   Data comes from the database through /api/projects. If the server is not running,
   it falls back to portfolio-snapshot.js (a copy the server keeps up to date),
   so the pages still show your work under Live Server or a double-click.
   Admin controls are only added to the page after the server confirms an admin login. */
(() => {
  const base = new URL(".", document.currentScript.src);
  const url = (p) => (!p ? "" : /^(https?:|data:)/.test(p) ? p : new URL(p.replace(/^\//, ""), base).href);
  const page = document.body.dataset.page;
  if (!["work", "clients", "project"].includes(page)) return;

  const WORK_PAGE = 12;     // work cards shown at first, and added by each "Show more"
  const CLIENT_PAGE = 6;    // client rows shown at first, and added by each "Show more"
  const WALL_LIMIT = 18;    // logos shown before "Show all logos"
  const SEARCH_FROM = 9;    // show the search box once there are more projects than this

  function h(tag, attrs, ...kids) {
    const n = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v == null || v === false) continue;
      if (k === "class") n.className = v;
      else if (k === "text") n.textContent = v;
      else if (k.startsWith("on")) n.addEventListener(k.slice(2), v);
      else n.setAttribute(k, v === true ? "" : v);
    }
    for (const kid of kids.flat()) {
      if (kid == null || kid === false) continue;
      n.append(kid.nodeType ? kid : document.createTextNode(kid));
    }
    return n;
  }

  // "SORVAQ (CLOTHING BRAND DESIGN)" -> { name: "SORVAQ", kind: "Clothing brand design" }
  function split(title) {
    const m = title.match(/^(.*?)\s*\(([^)]+)\)\s*$/);
    if (!m) return { name: title, kind: "" };
    const k = m[2].trim().toLowerCase();
    return { name: m[1].trim(), kind: k.charAt(0).toUpperCase() + k.slice(1) };
  }
  const img = (src, alt, cls) => h("img", { src: url(src), alt, class: cls, loading: "lazy", decoding: "async" });
  const projectHref = (p) => url("project.html") + "?id=" + encodeURIComponent(p.id);
  // The cover comes first, then the gallery photos.
  const allImages = (p) => [...new Set([p.cover, ...(p.images || [])].filter(Boolean))];

  async function getJSON(path) {
    const r = await fetch(url(path), { cache: "no-store", credentials: "same-origin" });
    const type = r.headers.get("content-type") || "";
    if (!r.ok || !type.includes("json")) throw new Error("not json");
    return r.json();
  }

  async function loadData() {
    try {
      return { data: await getJSON("api/projects"), live: true };
    } catch (e) {
      if (window.KP_SNAPSHOT) return { data: window.KP_SNAPSHOT, live: false };
      throw e;
    }
  }

  async function checkAdmin(live) {
    if (!live) return false;
    try {
      return !!(await getJSON("api/admin/me")).admin;
    } catch (e) {
      return false;
    }
  }

  function adminBar(items) {
    const bar = h("div", { class: "admin-bar", role: "region", "aria-label": "Admin tools" }, h("span", { text: "Admin" }));
    items.forEach((it) => bar.append(h("a", { href: it.href, text: it.text })));
    bar.append(
      h("button", {
        type: "button", text: "Log out",
        onclick: async () => {
          await fetch(url("api/admin/logout"), { method: "POST", headers: { "X-Requested-With": "kp-admin" } });
          location.reload();
        },
      })
    );
    document.body.append(bar);
  }
  const editPill = (p) => h("a", { class: "edit-pill", href: url("admin.html") + "#edit/" + p.id, text: "Edit", "aria-label": "Edit " + p.title });

  function emptyState(section, isAdmin) {
    const label = section === "work" ? "work" : "client projects";
    return h("div", { class: "empty" },
      h("p", { text: `No ${label} published yet.` }),
      isAdmin ? h("a", { class: "button", href: url("admin.html") + "#new/" + section, text: "Add the first one" }) : null);
  }

  // "Show more" button + a small "Showing x of y" line.
  function moreControls(box, total, shownCount, step, onMore, noun) {
    const kids = [];
    if (total > step || shownCount < total) kids.push(h("p", { class: "shown", text: `Showing ${Math.min(shownCount, total)} of ${total} ${noun}` }));
    if (shownCount < total) kids.push(h("button", { class: "more-btn", type: "button", text: `Show more (${total - shownCount} left)`, onclick: onMore }));
    box.replaceChildren(...kids);
  }

  function searchBox(el, count, onInput) {
    if (!el) return;
    el.hidden = count < SEARCH_FROM;
    el.addEventListener("input", () => onInput(el.value.trim().toLowerCase()));
  }

  // ---------------------------------------------------------------- Work
  function renderWork(data, isAdmin) {
    const items = data.projects.filter((p) => p.section === "work");
    const grid = document.querySelector(".work-grid");
    const filters = document.querySelector(".filters");
    const more = document.querySelector(".more-wrap");
    const search = document.querySelector(".search");
    const toolbar = document.querySelector(".toolbar");
    if (!items.length) {
      toolbar.hidden = true;
      grid.replaceWith(emptyState("work", isAdmin));
      return;
    }
    let filter = "all", query = "", shown = WORK_PAGE;
    const counts = {};
    items.forEach((p) => (counts[p.category] = (counts[p.category] || 0) + 1));
    const cats = Object.keys(data.categories).filter((c) => counts[c]);
    const buttons = [["all", "All work", items.length], ...cats.map((c) => [c, data.categories[c], counts[c]])];
    filters.hidden = buttons.length < 3;
    filters.replaceChildren(...buttons.map(([key, label, n], i) => h("button", {
      type: "button", "data-filter": key, "aria-pressed": String(i === 0),
      onclick: () => {
        filter = key; shown = WORK_PAGE;
        filters.querySelectorAll("button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.filter === key)));
        draw();
      },
    }, label, h("span", { class: "n", text: String(n) }))));
    toolbar.hidden = filters.hidden && items.length < SEARCH_FROM;

    const matches = (p) => (filter === "all" || p.category === filter) &&
      (!query || `${p.title} ${p.subtitle} ${data.categories[p.category] || ""}`.toLowerCase().includes(query));

    const card = (p) => {
      const t = split(p.title);
      const n = allImages(p).length;
      return h("article", { class: "work-card", "data-category": p.category },
        h("a", { href: projectHref(p), "aria-label": "View " + t.name },
          h("figure", null, img(p.cover, t.name + ": " + (t.kind || data.categories[p.category] || "design project")),
            n > 1 ? h("span", { class: "count", text: n + " images" }) : null),
          h("div", { class: "cap" }, h("h2", { text: t.name }), h("p", { text: t.kind || data.categories[p.category] || "" }))),
        isAdmin ? editPill(p) : null);
    };

    function draw(focusFrom) {
      const list = items.filter(matches);
      grid.replaceChildren(...list.slice(0, shown).map(card));
      if (!list.length) {
        more.replaceChildren(h("p", { class: "shown", text: "No work matches your search." }));
        return;
      }
      moreControls(more, list.length, shown, WORK_PAGE, () => {
        const before = shown;
        shown += WORK_PAGE;
        draw(before);
      }, "projects");
      if (focusFrom != null) grid.children[focusFrom]?.querySelector("a")?.focus();
    }
    searchBox(search, items.length, (q) => { query = q; shown = WORK_PAGE; draw(); });
    draw();
  }

  // ------------------------------------------------------------- Clients
  function excerpt(text, n = 190) {
    const first = (text || "").split(/\n\s*\n/)[0].trim();
    return first.length > n ? first.slice(0, n).replace(/\s+\S*$/, "") + "…" : first;
  }

  function renderClients(data, isAdmin) {
    const items = data.projects.filter((p) => p.section === "clients");
    const wall = document.querySelector(".logo-wall");
    const wallMore = document.querySelector(".wall-more");
    const list = document.querySelector(".case-list");
    const more = document.querySelector(".more-wrap");
    const stats = document.querySelector(".clients-stats");
    const search = document.querySelector(".search");
    if (!items.length) {
      wall.remove();
      document.querySelector(".toolbar").hidden = true;
      list.replaceWith(emptyState("clients", isAdmin));
      return;
    }
    if (stats) stats.textContent = items.length === 1 ? "1 client project" : items.length + " client projects";
    let query = "", shown = CLIENT_PAGE, wallAll = false;
    const matches = (p) => !query || `${p.title} ${p.subtitle}`.toLowerCase().includes(query);

    const tile = (p) => {
      const t = split(p.title);
      return h("a", { class: "logo-tile", href: projectHref(p), "aria-label": t.name, title: t.name },
        p.logo ? img(p.logo, t.name + " logo") : h("span", { text: t.name }));
    };
    const row = (p) => {
      const t = split(p.title);
      const pics = allImages(p).slice(0, 3);
      return h("article", { class: "case-row", id: "c-" + p.id },
        h("div", { class: "case-text" },
          h("h2", { text: t.name }),
          t.kind ? h("p", { class: "kind", text: t.kind }) : null,
          p.subtitle ? h("p", { class: "sub", text: p.subtitle }) : null,
          h("p", { class: "blurb", text: excerpt(p.description) }),
          h("a", { class: "button", href: projectHref(p) }, "View project", h("span", { text: "↗", "aria-hidden": "true" })),
          isAdmin ? editPill(p) : null),
        h("div", { class: "case-strip n" + pics.length },
          pics.map((src, i) => h("a", { href: projectHref(p), tabindex: i ? "-1" : null, "aria-hidden": i ? "true" : null },
            img(src, i ? "" : t.name + ": " + (t.kind || "client project"))))));
    };

    function draw(focusFrom) {
      const found = items.filter(matches);
      const tiles = wallAll ? found : found.slice(0, WALL_LIMIT);
      wall.replaceChildren(...tiles.map(tile));
      wallMore.replaceChildren(found.length > WALL_LIMIT
        ? h("button", { class: "more-btn small", type: "button", text: wallAll ? "Show fewer logos" : `Show all ${found.length} logos`, onclick: () => { wallAll = !wallAll; draw(); } })
        : null);
      list.replaceChildren(...found.slice(0, shown).map(row));
      if (!found.length) {
        more.replaceChildren(h("p", { class: "shown", text: "No clients match your search." }));
        return;
      }
      moreControls(more, found.length, shown, CLIENT_PAGE, () => {
        const before = shown;
        shown += CLIENT_PAGE;
        draw(before);
      }, "client projects");
      if (focusFrom != null) list.children[focusFrom]?.querySelector(".button")?.focus();
    }
    searchBox(search, items.length, (q) => { query = q; shown = CLIENT_PAGE; draw(); });
    draw();
  }

  // ------------------------------------------------------------- Project
  function lightbox(images, alt) {
    const dlg = h("dialog", { class: "lightbox", "aria-label": "Image viewer" });
    const pic = h("img", { alt });
    const count = h("span", { class: "lb-count" });
    let i = 0;
    const show = (n) => {
      i = (n + images.length) % images.length;
      pic.src = url(images[i]);
      count.textContent = `${i + 1} of ${images.length}`;
    };
    dlg.append(
      h("button", { class: "lb-close", type: "button", "aria-label": "Close", text: "✕", onclick: () => dlg.close() }),
      images.length > 1 ? h("button", { class: "lb-prev", type: "button", "aria-label": "Previous image", text: "←", onclick: () => show(i - 1) }) : null,
      pic,
      images.length > 1 ? h("button", { class: "lb-next", type: "button", "aria-label": "Next image", text: "→", onclick: () => show(i + 1) }) : null,
      count
    );
    dlg.addEventListener("click", (e) => { if (e.target === dlg) dlg.close(); });
    dlg.addEventListener("keydown", (e) => {
      if (e.key === "ArrowRight" && images.length > 1) show(i + 1);
      if (e.key === "ArrowLeft" && images.length > 1) show(i - 1);
    });
    document.body.append(dlg);
    return (n) => { show(n); dlg.showModal(); };
  }

  function paragraphs(text) {
    return (text || "").split(/\n\s*\n/).map((s) => s.trim()).filter(Boolean).map((s) => h("p", { text: s }));
  }

  function setMeta(name, content) {
    let m = document.head.querySelector(`meta[name="${name}"]`);
    if (!m) { m = document.createElement("meta"); m.name = name; document.head.append(m); }
    m.content = content;
  }

  function renderProject(data, isAdmin, extraDrafts) {
    const main = document.querySelector("main");
    const params = new URLSearchParams(location.search);
    const all = extraDrafts || data.projects;
    const p = all.find((x) => (params.get("id") ? x.id === params.get("id") : params.get("legacy") ? x.legacy === params.get("legacy") : false));
    if (!p) {
      main.replaceChildren(h("a", { class: "back", href: url("work.html"), text: "← Back to work" }),
        h("div", { class: "empty" }, h("p", { text: "This project could not be found. It may have been removed." }),
          h("a", { class: "button", href: url("work.html"), text: "See all work" })));
      return;
    }
    const t = split(p.title);
    const label = t.kind || data.categories[p.category] || "Design";
    document.title = `${t.name}: ${label} | Ketu Patel`;
    setMeta("description", excerpt(p.description, 155) || p.subtitle || "");
    const pics = allImages(p);
    const open = lightbox(pics, t.name);
    const sameSection = all.filter((x) => x.section === p.section);
    const next = sameSection.length > 1 ? sameSection[(sameSection.findIndex((x) => x.id === p.id) + 1) % sameSection.length] : null;
    const nt = next && split(next.title);

    main.replaceChildren(
      h("a", { class: "back", href: url(p.section === "work" ? "work.html" : "clients.html"), text: "← Back to " + (p.section === "work" ? "work" : "clients") }),
      h("div", { class: "proj-head" },
        h("h1", { text: t.name }),
        t.kind ? h("p", { class: "kind", text: t.kind }) : null,
        p.subtitle ? h("p", { class: "sub", text: p.subtitle }) : null,
        p.published === false ? h("p", { class: "draft", text: "Draft: only you can see this." }) : null),
      h("div", { class: "proj-gallery" + (pics.length === 1 ? " single" : "") },
        pics.map((src, i) => h("button", { type: "button", "aria-label": `Enlarge image ${i + 1} of ${pics.length}`, onclick: () => open(i) },
          img(src, `${t.name}: ${label}, image ${i + 1} of ${pics.length}`)))),
      h("section", { class: "proj-body" },
        h("div", { class: "proj-text" }, h("h2", { text: "About the project" }), paragraphs(p.description)),
        h("aside", { class: "proj-meta" },
          h("dl", null,
            h("dt", { text: "Category" }), h("dd", { text: data.categories[p.category] || p.category }),
            h("dt", { text: "Section" }), h("dd", { text: p.section === "work" ? "Personal work" : "Client project" })),
          h("a", { class: "button", href: url("contact.html") }, "Discuss a project", h("span", { text: "↗", "aria-hidden": "true" })))),
      next ? h("a", { class: "next-project", href: projectHref(next) },
        h("span", null, h("small", { text: "Next project" }), h("strong", { text: nt.name })),
        img(next.cover, "")) : null
    );
    if (isAdmin) adminBar([{ href: url("admin.html") + "#edit/" + p.id, text: "Edit this project" }, { href: url("admin.html"), text: "Dashboard" }]);
  }

  // ---------------------------------------------------------------- init
  (async () => {
    try {
      const { data, live } = await loadData();
      const isAdmin = await checkAdmin(live);
      if (page === "work") {
        renderWork(data, isAdmin);
        if (isAdmin) adminBar([{ href: url("admin.html") + "#new/work", text: "Add work" }, { href: url("admin.html"), text: "Dashboard" }]);
      } else if (page === "clients") {
        renderClients(data, isAdmin);
        if (isAdmin) adminBar([{ href: url("admin.html") + "#new/clients", text: "Add client project" }, { href: url("admin.html"), text: "Dashboard" }]);
      } else {
        let drafts = null;
        if (isAdmin) { try { drafts = (await getJSON("api/admin/projects")).projects; } catch (e) { /* use public list */ } }
        renderProject(data, isAdmin, drafts);
      }
    } catch (e) {
      const target = document.querySelector(".work-grid, .case-list, main");
      target.replaceChildren(h("div", { class: "empty" },
        h("p", { text: "The projects could not be loaded." }),
        h("p", { class: "hint", text: "Start the site with: python server.py, then open http://127.0.0.1:8000" })));
    }
  })();
})();
