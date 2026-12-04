(() => {
  "use strict";

  const body = document.body;
  const root = body.dataset.root || ".";
  const readKey = "harrison-p5-read";
  const recentKey = "harrison-p5-recent";
  const fontKey = "harrison-p5-font";
  const scrollKey = chapter => `harrison-p5-scroll-${chapter}`;
  const $ = (selector, scope = document) => scope.querySelector(selector);
  const $$ = (selector, scope = document) => Array.from(scope.querySelectorAll(selector));

  const escapeHtml = value => String(value ?? "")
    .replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;").replaceAll("'", "&#39;");

  const readSet = () => {
    try { return new Set(JSON.parse(localStorage.getItem(readKey) || "[]").map(Number)); }
    catch { return new Set(); }
  };
  const saveReadSet = set => {
    localStorage.setItem(readKey, JSON.stringify([...set].sort((a, b) => a - b)));
    updateProgressUI();
  };
  const recent = () => {
    try { return JSON.parse(localStorage.getItem(recentKey) || "[]").map(Number); }
    catch { return []; }
  };
  const addRecent = number => {
    const next = [Number(number), ...recent().filter(n => n !== Number(number))].slice(0, 6);
    localStorage.setItem(recentKey, JSON.stringify(next));
  };

  function updateProgressUI() {
    const read = readSet();
    const total = Number(body.dataset.totalChapters || 119);
    const percent = Math.min(100, Math.round((read.size / total) * 100));
    $$("[data-read-count]").forEach(el => { el.textContent = String(read.size); });
    $$("[data-progress-percent]").forEach(el => { el.textContent = `${percent}%`; });
    $$("[data-progress-ring]").forEach(el => { el.style.setProperty("--value", String(percent)); });
    $$("[data-chapter-card]").forEach(card => {
      card.classList.toggle("is-read", read.has(Number(card.dataset.chapter)));
    });
  }

  function setupReadToggle() {
    const toggle = $("[data-read-toggle]");
    if (!toggle) return;
    const number = Number(toggle.dataset.chapter);
    const sync = () => {
      const isRead = readSet().has(number);
      toggle.setAttribute("aria-pressed", String(isRead));
      toggle.textContent = isRead ? "✓ Marked as read" : "Mark chapter read";
      toggle.classList.toggle("btn-primary", !isRead);
      toggle.classList.toggle("btn-ghost", isRead);
    };
    toggle.addEventListener("click", () => {
      const set = readSet();
      if (set.has(number)) set.delete(number); else set.add(number);
      saveReadSet(set);
      sync();
    });
    sync();
  }

  function setupRecent() {
    const standalone = $("[data-recent-list]");
    if (!standalone) return;
    const numbers = recent();
    if (!numbers.length) {
      standalone.innerHTML = '<li><span class="muted">No chapters visited yet.</span></li>';
      return;
    }
    fetch(`${root}/data/chapters-lite.json`).then(r => r.json()).then(data => {
      const byNumber = new Map(data.chapters.map(c => [c.number, c]));
      standalone.innerHTML = numbers.map(n => {
        const c = byNumber.get(n);
        if (!c) return "";
        return `<li><a href="${escapeHtml(root)}/${escapeHtml(c.url)}?resume=1"><span>${c.number} — ${escapeHtml(c.title)}</span><b>${escapeHtml(c.section_title)}</b></a></li>`;
      }).join("");
    }).catch(() => {
      standalone.innerHTML = '<li><span class="muted">Recent chapters are available after the site data loads.</span></li>';
    });
  }

  function setupRandomWard() {
    $$("[data-random-chapter]").forEach(button => {
      button.addEventListener("click", async () => {
        const output = $("[data-ward-result]");
        try {
          const response = await fetch(`${root}/data/chapters-lite.json`);
          const data = await response.json();
          const current = Number(body.dataset.chapter || 0);
          const pool = data.chapters.filter(c => c.number !== current);
          const pick = pool[Math.floor(Math.random() * pool.length)];
          if (output) {
            output.innerHTML = `<span class="mono-label">Today’s ward round</span><br><a href="${escapeHtml(root)}/${escapeHtml(pick.url)}">Chapter ${pick.number} — ${escapeHtml(pick.title)}</a>`;
          } else {
            location.href = `${root}/${pick.url}`;
          }
        } catch {
          if (output) output.textContent = "Chapter data could not be loaded.";
        }
      });
    });
    const continueLink = $("[data-continue-reading]");
    if (continueLink) {
      const last = recent()[0];
      if (last) {
        fetch(`${root}/data/chapters-lite.json`).then(r => r.json()).then(data => {
          const c = data.chapters.find(item => item.number === last);
          if (c) {
            continueLink.href = `${root}/${c.url}?resume=1`;
            continueLink.classList.remove("is-hidden");
            continueLink.textContent = `Resume ${c.number} — ${c.title}`;
          }
        }).catch(() => {});
      }
    }
  }

  function scoreMatch(chapter, query) {
    const q = query.toLowerCase();
    const title = chapter.title.toLowerCase();
    const section = chapter.section_title.toLowerCase();
    const headings = (chapter.headings || []).join(" ").toLowerCase();
    const text = (chapter.body || chapter.summary || "").toLowerCase();
    let score = 0;
    if (title.includes(q)) score += 120;
    if (title.startsWith(q)) score += 60;
    if (section.includes(q)) score += 32;
    if (headings.includes(q)) score += 24;
    const positions = [];
    let from = 0;
    while (positions.length < 4) {
      const index = text.indexOf(q, from);
      if (index < 0) break;
      positions.push(index);
      from = index + q.length;
    }
    score += positions.length * 8;
    return { score, positions };
  }

  function snippet(text, position, query) {
    const plain = String(text || "").replace(/\s+/g, " ").trim();
    if (!plain) return "";
    const at = Math.max(0, position - 110);
    let excerpt = plain.slice(at, at + 280);
    if (at > 0) excerpt = `…${excerpt}`;
    if (at + 280 < plain.length) excerpt = `${excerpt}…`;
    const escaped = escapeHtml(excerpt);
    const pattern = new RegExp(`(${query.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")})`, "ig");
    return escaped.replace(pattern, "<mark>$1</mark>");
  }

  function setupSearch() {
    const dialog = $("#search-dialog");
    if (!dialog) return;
    const input = $("#site-search");
    const results = $("#search-results");
    let corpus = null;
    let loading = false;
    let timer = 0;

    const open = () => {
      if (!dialog.open) dialog.showModal();
      window.setTimeout(() => input?.focus(), 25);
      load();
    };
    const load = () => {
      if (corpus || loading) return;
      loading = true;
      results.innerHTML = '<li class="search-empty">Indexing the atlas…</li>';
      fetch(`${root}/data/search.json`)
        .then(r => r.json())
        .then(data => { corpus = data.chapters; render(input.value); })
        .catch(() => { results.innerHTML = '<li class="search-empty">Search data could not be loaded.</li>'; })
        .finally(() => { loading = false; });
    };
    const render = query => {
      const q = query.trim();
      if (!q) {
        results.innerHTML = '<li class="search-empty">Search chapters, syndromes, organisms, drugs, or clinical signs.</li>';
        return;
      }
      if (!corpus) return;
      const ranked = corpus.map(chapter => ({ chapter, ...scoreMatch(chapter, q) }))
        .filter(item => item.score > 0)
        .sort((a, b) => b.score - a.score)
        .slice(0, 14);
      if (!ranked.length) {
        results.innerHTML = `<li class="search-empty">No chapter matched “${escapeHtml(q)}”. Try an organism, syndrome, or drug name.</li>`;
        return;
      }
      results.innerHTML = ranked.map(({ chapter, positions }) => {
        const pos = positions.length ? positions[0] : 0;
        const source = chapter.body || chapter.summary || "";
        return `<li><a href="${escapeHtml(root)}/${escapeHtml(chapter.url)}"><strong>${chapter.number} — ${escapeHtml(chapter.title)}</strong><span>${chapter.section_number ? `S${String(chapter.section_number).padStart(2, "0")} · ` : ""}${escapeHtml(chapter.section_title)}</span><p>${snippet(source, pos, q)}</p></a></li>`;
      }).join("");
    };

    $$("[data-open-search]").forEach(button => button.addEventListener("click", open));
    input?.addEventListener("input", () => {
      window.clearTimeout(timer);
      timer = window.setTimeout(() => render(input.value), 90);
    });
    input?.addEventListener("keydown", event => {
      if (event.key === "Enter") {
        const first = $("a", results);
        if (first) first.click();
      }
    });
    dialog.addEventListener("click", event => { if (event.target === dialog) dialog.close(); });
    document.addEventListener("keydown", event => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        open();
      }
    });
  }

  function setupAtlas() {
    const grid = $("[data-atlas-grid]");
    if (!grid) return;
    const cards = $$("[data-chapter-card]", grid);
    const search = $("#atlas-search");
    const sort = $("#atlas-sort");
    const count = $("[data-atlas-count]");
    const empty = $("[data-atlas-empty]");
    const chips = $$("[data-section-filter]");
    const params = new URLSearchParams(location.search);
    let section = params.get("section") || "all";

    const apply = () => {
      const q = (search?.value || "").trim().toLowerCase();
      const selected = section;
      let visible = 0;
      cards.forEach(card => {
        const title = (card.dataset.title || "").toLowerCase();
        const text = (card.dataset.search || "").toLowerCase();
        const cardSection = card.dataset.section;
        const matchesSection = selected === "all" || cardSection === selected;
        const matchesSearch = !q || title.includes(q) || text.includes(q);
        const show = matchesSection && matchesSearch;
        card.classList.toggle("is-hidden", !show);
        if (show) visible += 1;
      });
      if (count) count.textContent = `${visible} chapter${visible === 1 ? "" : "s"}`;
      if (empty) empty.classList.toggle("is-visible", visible === 0);
    };
    const updateChips = () => chips.forEach(chip => chip.setAttribute("aria-pressed", String(chip.dataset.sectionFilter === section)));
    chips.forEach(chip => chip.addEventListener("click", () => {
      section = chip.dataset.sectionFilter;
      updateChips();
      const next = new URL(location.href);
      if (section === "all") next.searchParams.delete("section"); else next.searchParams.set("section", section);
      history.replaceState(null, "", next);
      apply();
    }));
    search?.addEventListener("input", apply);
    sort?.addEventListener("change", () => {
      const mode = sort.value;
      const sorted = [...cards].sort((a, b) => {
        if (mode === "title") return a.dataset.title.localeCompare(b.dataset.title);
        if (mode === "figures") return Number(b.dataset.figures) - Number(a.dataset.figures);
        return Number(a.dataset.chapter) - Number(b.dataset.chapter);
      });
      sorted.forEach(card => grid.appendChild(card));
      apply();
    });
    updateChips();
    apply();
  }

  function setupTabs() {
    const tabsRoot = $("[data-tabs]");
    if (!tabsRoot) return;
    const tabs = $$("[role=tab]", tabsRoot);
    const panels = $$("[role=tabpanel]");
    const activate = (name, updateHash = true) => {
      const tab = tabs.find(item => item.dataset.tab === name) || tabs[0];
      if (!tab) return;
      const target = tab.dataset.tab;
      tabs.forEach(item => {
        const active = item === tab;
        item.setAttribute("aria-selected", String(active));
        item.tabIndex = active ? 0 : -1;
      });
      panels.forEach(panel => {
        const active = panel.dataset.panel === target;
        panel.classList.toggle("is-active", active);
        panel.hidden = !active;
      });
      if (updateHash) history.replaceState(null, "", `#${target}`);
      const activePanel = panels.find(panel => panel.dataset.panel === target);
      if (activePanel) {
        const headerHeight = $(".site-header")?.offsetHeight || 0;
        const toolbarHeight = $(".reading-toolbar")?.offsetHeight || 0;
        const panelTop = activePanel.getBoundingClientRect().top + window.scrollY;
        window.scrollTo({ top: Math.max(0, panelTop - headerHeight - toolbarHeight - 8), behavior: "smooth" });
      }
    };
    tabs.forEach((tab, index) => {
      tab.addEventListener("click", () => activate(tab.dataset.tab));
      tab.addEventListener("keydown", event => {
        if (!["ArrowRight", "ArrowLeft", "Home", "End"].includes(event.key)) return;
        event.preventDefault();
        let next = index;
        if (event.key === "ArrowRight") next = (index + 1) % tabs.length;
        if (event.key === "ArrowLeft") next = (index - 1 + tabs.length) % tabs.length;
        if (event.key === "Home") next = 0;
        if (event.key === "End") next = tabs.length - 1;
        tabs[next].focus();
        activate(tabs[next].dataset.tab);
      });
    });
    const initial = location.hash.replace("#", "");
    if (["orient", "read", "visuals", "recall", "source"].includes(initial)) activate(initial, false);
    window.addEventListener("hashchange", () => {
      const name = location.hash.replace("#", "");
      if (["orient", "read", "visuals", "recall", "source"].includes(name)) activate(name, false);
    });
    $$("[data-goto-tab]").forEach(button => button.addEventListener("click", () => activate(button.dataset.gotoTab)));
  }

  function setupFontTools() {
    const stored = Number(localStorage.getItem(fontKey) || 1);
    const apply = value => {
      const clamped = Math.max(0.82, Math.min(1.35, value));
      document.documentElement.style.setProperty("--reader-scale", String(clamped));
      localStorage.setItem(fontKey, String(clamped));
    };
    apply(stored);
    $$("[data-font-action]").forEach(button => button.addEventListener("click", () => {
      const current = Number(localStorage.getItem(fontKey) || 1);
      const action = button.dataset.fontAction;
      if (action === "reset") apply(1);
      else apply(current + (action === "inc" ? 0.07 : -0.07));
    }));
  }

  function setupReader() {
    const chapter = body.dataset.chapter;
    if (!chapter) return;
    addRecent(chapter);
    const progress = $("#read-progress");
    let frame = 0;
    const update = () => {
      frame = 0;
      const doc = document.documentElement;
      const max = doc.scrollHeight - window.innerHeight;
      const ratio = max > 0 ? Math.min(1, Math.max(0, window.scrollY / max)) : 0;
      if (progress) progress.style.width = `${(ratio * 100).toFixed(2)}%`;
    };
    window.addEventListener("scroll", () => {
      if (!frame) frame = requestAnimationFrame(update);
    }, { passive: true });
    update();
    if (new URLSearchParams(location.search).get("resume") === "1") {
      const saved = Number(localStorage.getItem(scrollKey(chapter)) || 0);
      if (saved > 0) window.setTimeout(() => window.scrollTo({ top: saved, behavior: "smooth" }), 250);
    }
    window.addEventListener("pagehide", () => localStorage.setItem(scrollKey(chapter), String(Math.round(window.scrollY))));
    $$("[data-collapse-sections]").forEach(button => button.addEventListener("click", () => {
      const sections = $$(".chapter-section");
      const shouldOpen = sections.some(section => !section.open);
      sections.forEach(section => { section.open = shouldOpen; });
      button.textContent = shouldOpen ? "Collapse sections" : "Expand sections";
    }));
  }

  function setupQuiz() {
    $$("[data-quiz]").forEach(form => {
      form.addEventListener("submit", event => {
        event.preventDefault();
        let correct = 0;
        const questions = $$("[data-quiz-question]", form);
        questions.forEach(question => {
          const selected = $("input:checked", question);
          const feedback = $(".quiz-feedback", question);
          const answer = question.dataset.correct;
          question.classList.remove("is-correct", "is-wrong");
          if (!selected) {
            feedback.textContent = "Choose one answer.";
            feedback.className = "quiz-feedback is-wrong";
            return;
          }
          const isCorrect = selected.value === answer;
          question.classList.add(isCorrect ? "is-correct" : "is-wrong");
          feedback.textContent = isCorrect ? `Correct — ${question.dataset.explanation}` : `Review — ${question.dataset.explanation}`;
          feedback.className = `quiz-feedback ${isCorrect ? "is-correct" : "is-wrong"}`;
          if (isCorrect) correct += 1;
        });
        const score = $("[data-quiz-score]", form);
        if (score) score.textContent = `${correct}/${questions.length} grounded recall checks`;
      });
    });
  }


  function setupFigureGallery() {
    const gallery = $("[data-figure-gallery]");
    if (!gallery) return;
    const tiles = $$("[data-figure-tile]", gallery);
    const search = $("#figure-search");
    const chapter = $("#figure-chapter");
    const count = $("[data-figure-count]");
    const empty = $("[data-figure-empty]");
    const apply = () => {
      const q = (search?.value || "").trim().toLowerCase();
      const selected = chapter?.value || "all";
      let visible = 0;
      tiles.forEach(tile => {
        const matchesChapter = selected === "all" || tile.dataset.chapter === selected;
        const matchesSearch = !q || (tile.dataset.title || "").toLowerCase().includes(q);
        const show = matchesChapter && matchesSearch;
        tile.classList.toggle("is-hidden", !show);
        if (show) visible += 1;
      });
      if (count) count.textContent = `${visible} figure${visible === 1 ? "" : "s"}`;
      if (empty) empty.classList.toggle("is-visible", visible === 0);
    };
    search?.addEventListener("input", apply);
    chapter?.addEventListener("change", apply);
    apply();
  }

  function setupLightbox() {
    const dialog = $("#lightbox");
    if (!dialog) return;
    const image = $("img", dialog);
    const caption = $("figcaption", dialog);
    const label = $("[data-lightbox-label]", dialog);
    let opener = null;
    $$("[data-lightbox-src]").forEach(button => button.addEventListener("click", () => {
      opener = button;
      image.src = button.dataset.lightboxSrc;
      image.alt = button.dataset.lightboxAlt || "Textbook figure plate";
      caption.textContent = button.dataset.lightboxCaption || "";
      if (label) label.textContent = button.dataset.lightboxLabel || "Figure plate";
      dialog.showModal();
    }));
    dialog.addEventListener("close", () => { if (opener) opener.focus({ preventScroll: true }); });
    dialog.addEventListener("click", event => { if (event.target === dialog) dialog.close(); });
  }

  function init() {
    updateProgressUI();
    setupReadToggle();
    setupRecent();
    setupRandomWard();
    setupSearch();
    setupAtlas();
    setupTabs();
    setupFontTools();
    setupReader();
    setupQuiz();
    setupFigureGallery();
    setupLightbox();
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
