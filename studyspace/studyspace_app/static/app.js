"use strict";

let savedTheme;
try { savedTheme = localStorage.getItem("studyspace-theme"); } catch {}
function setTheme(theme) {
  document.documentElement.dataset.theme = theme;
  document.querySelectorAll(".theme-toggle").forEach(button => {
    button.setAttribute("aria-label", theme === "dark" ? "Включить светлую тему" : "Включить тёмную тему");
    button.setAttribute("aria-pressed", String(theme === "dark"));
  });
}
const systemTheme = matchMedia("(prefers-color-scheme: dark)");
setTheme(savedTheme || (systemTheme.matches ? "dark" : "light"));
systemTheme.addEventListener("change", event => {
  if (!savedTheme) setTheme(event.matches ? "dark" : "light");
});
document.addEventListener("click", event => {
  if (!event.target.closest(".theme-toggle")) return;
  savedTheme = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
  setTheme(savedTheme);
  try { localStorage.setItem("studyspace-theme", savedTheme); } catch {}
});
function closeMenu() {
  const menu = document.querySelector(".menu-toggle");
  const backdrop = document.querySelector(".menu-backdrop");
  menu?.setAttribute("aria-expanded", "false");
  document.querySelector(".sidebar")?.classList.remove("menu-open");
  document.body.classList.remove("menu-is-open");
  if (document.querySelector(".app-shell")) document.querySelector(".app-shell").inert = false;
  if (backdrop) backdrop.hidden = true;
}
document.addEventListener("keydown", event => {
  const menu = document.querySelector(".menu-toggle");
  if (event.key === "Tab" && menu?.getAttribute("aria-expanded") === "true") {
    const controls = [...document.querySelectorAll(".sidebar a, .sidebar button")].filter(el => el.getClientRects().length);
    const first = controls[0], last = controls.at(-1);
    if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
    else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
  }
  if (event.key === "Escape" && menu?.getAttribute("aria-expanded") === "true") {
    closeMenu(); menu.focus();
  }
});
matchMedia("(min-width: 781px)").addEventListener("change", closeMenu);
function anchorTarget() {
  try { return document.getElementById(decodeURIComponent(location.hash.slice(1))); }
  catch { return null; }
}

function selectSection(target) {
  const workspace = document.querySelector(".workspace-grid");
  if (!workspace) return;
  const sections = [...workspace.querySelectorAll("#homework, #tests, #schedule, #progress, #student-settings, #students, #add-student")];
  let selected = sections.find(section => section === target || section.contains(target));
  if (selected?.id === "add-student") selected = document.getElementById("students");
  if (selected?.id === "progress") selected = document.getElementById("tests");
  workspace.classList.add("tabbed-workspace");
  workspace.classList.toggle("learning-results", selected?.id === "tests");
  sections.forEach(section => {
    section.hidden = section !== selected && !(selected?.id === "students" && section.id === "add-student") && !(selected?.id === "tests" && section.id === "progress");
  });
  document.querySelectorAll(".hero, .metric-grid, .quote-card, .tip-card, .overview-agenda").forEach(el => { el.hidden = !!selected; });
  workspace.hidden = !selected;
  document.querySelectorAll(".side-nav a").forEach(link => {
    const samePage = link.pathname === location.pathname;
    const active = samePage && (selected ? link.hash === "#" + selected.id : !link.hash);
    link.classList.toggle("active", active);
    if (active) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  });
  const titles = {homework:"Задания", tests:"Тесты и прогресс", schedule:"Расписание", students:"Мои ученики", "student-settings":"Доступ ученика"};
  const heading = document.querySelector(".topbar-title");
  if (heading) {
    heading.dataset.originalTitle ||= heading.textContent;
    heading.textContent = titles[selected?.id] || heading.dataset.originalTitle;
  }
}


function revealAnchor() {
  const target = anchorTarget();
  selectSection(target);
  if (target?.tagName === "DETAILS") target.open = true;
  let parent = target?.parentElement;
  while (parent) {
    if (parent.tagName === "DETAILS") parent.open = true;
    parent = parent.parentElement;
  }
  document.querySelectorAll(".section-tabs a").forEach(link => {
    const active = link.hash === location.hash;
    link.classList.toggle("active", active);
    if (active) link.setAttribute("aria-current", "location");
    else link.removeAttribute("aria-current");
  });
}
function initializePage() {
  const lifetime = new AbortController();
  const { signal } = lifetime;
  setTheme(document.documentElement.dataset.theme);
  const menu = document.querySelector(".menu-toggle");
  const backdrop = document.querySelector(".menu-backdrop");
  menu?.addEventListener("click", () => {
    if (menu.getAttribute("aria-expanded") === "true") return closeMenu();
    menu.setAttribute("aria-expanded", "true");
    document.querySelector(".sidebar").classList.add("menu-open");
    document.body.classList.add("menu-is-open");
    backdrop.hidden = false;
    document.querySelector(".app-shell").inert = true;
  });
  backdrop?.addEventListener("click", closeMenu);
  const recovery = document.getElementById("recovery-dialog");
  document.getElementById("open-recovery")?.addEventListener("click", () => {
    recovery.showModal();
    const login = document.getElementById("login").value;
    if (login) document.getElementById("reset-login").value = login;
  });
  document.getElementById("close-recovery")?.addEventListener("click", () => recovery.close());

  // All dynamic strings below are application constants; user content stays in Jinja.
  document.querySelectorAll(".password-toggle").forEach(button => {
    button.addEventListener("click", () => {
      const input = document.getElementById(button.getAttribute("aria-controls"));
      const visible = input.type === "password";
      input.type = visible ? "text" : "password";
      button.setAttribute("aria-pressed", String(visible));
      button.setAttribute("aria-label", visible ? "Скрыть пароль" : "Показать пароль");
    });
  });

  document.querySelectorAll(".dismiss-notice").forEach(button => {
    button.addEventListener("click", () => button.closest(".notice").remove());
  });

  const search = document.getElementById("student-search");
  if (search) {
    search.addEventListener("input", () => {
      const term = search.value.trim().toLocaleLowerCase("ru");
      const cards = [...document.querySelectorAll("[data-student]")];
      cards.forEach(card => { card.hidden = !card.dataset.student.toLocaleLowerCase("ru").includes(term); });
      document.getElementById("search-empty").hidden = !cards.length || cards.some(card => !card.hidden);
    });
  }

  const questionsBox = document.getElementById("questions");
  const more = document.getElementById("more");
  let questionCount = questionsBox?.children.length ?? 0;
  function addQuestion() {
    if (!questionsBox || questionCount >= 20) return;
    const i = ++questionCount;
    const question = document.createElement("fieldset");
    question.className = "question-card panel";
    question.innerHTML = `<legend>Вопрос ${i}</legend>
      <div class="field"><label for="q${i}">Вопрос</label><input id="q${i}" name="q${i}" maxlength="1000" required></div>
      <div class="form-grid">${[0, 1, 2, 3].map(j => `<div class="field"><label for="o${i}_${j}">Вариант ${j + 1}</label><input id="o${i}_${j}" name="o${i}_${j}" maxlength="500" required></div>`).join("")}</div>
      <div class="field"><label for="c${i}">Номер правильного варианта</label><select id="c${i}" name="c${i}">${[0, 1, 2, 3].map(j => `<option value="${j}">${j + 1}</option>`).join("")}</select></div>`;
    if (questionsBox.hasAttribute("data-edit-questions")) {
      const remove = document.createElement("button");
      remove.type = "button";
      remove.className = "button secondary danger";
      remove.dataset.removeQuestion = "";
      remove.textContent = "Удалить вопрос";
      question.append(remove);
    }
    questionsBox.append(question);
    updateQuestionButtons();
    if (i > 1) question.querySelector("input").focus();
  }
  function updateQuestionButtons() {
    more.disabled = questionCount >= 20;
    questionsBox.querySelectorAll("[data-remove-question]").forEach(button => {
      button.disabled = questionCount <= 1;
    });
  }
  if (questionsBox) {
    if (!questionCount) addQuestion();
    updateQuestionButtons();
    more.addEventListener("click", addQuestion);
    questionsBox.addEventListener("click", event => {
      const button = event.target.closest("[data-remove-question]");
      if (!button || questionCount <= 1) return;
      button.closest("fieldset").remove();
      questionCount--;
      [...questionsBox.children].forEach((card, index) => {
        const number = index + 1;
        card.querySelector("legend").textContent = `Вопрос ${number}`;
        for (const element of card.querySelectorAll("[id], [name], [for]")) {
          for (const attr of ["id", "name", "for"]) {
            const value = element.getAttribute(attr);
            if (value) element.setAttribute(attr, value.replace(/^([qoc])\d+/, (_, prefix) => prefix + number));
          }
        }
      });
      updateQuestionButtons();
      more.focus();
    });
  }

  const testForm = document.getElementById("test-form");
  if (testForm) {
    testForm.addEventListener("change", () => {
      const total = testForm.querySelectorAll("fieldset").length;
      const answered = testForm.querySelectorAll('input[type="radio"]:checked').length;
      document.getElementById("test-count").textContent = `Ответов: ${answered} из ${total}`;
      document.getElementById("test-progress").value = answered;
    });
  }

  let activeRecorder = null;
  document.querySelectorAll(".record").forEach(button => {
    const form = button.closest("form");
    const stop = form.querySelector(".stop");
    const status = form.querySelector(".recstatus");
    const input = form.querySelector('[name="audio"]');
    const player = form.querySelector(".record-preview");
    let recorder, stream, timer, objectUrl, starting = false;
    const release = () => {
      clearTimeout(timer);
      stream?.getTracks().forEach(track => track.stop());
      button.disabled = false;
      stop.disabled = true;
      button.classList.remove("is-recording");
      if (activeRecorder === recorder) activeRecorder = null;
    };
    if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder || !window.DataTransfer) {
      button.disabled = true;
      status.textContent = "Запись недоступна в этом браузере. Прикрепите готовый аудиофайл.";
      return;
    }
    button.addEventListener("click", async () => {
      if (starting || activeRecorder) {
        status.textContent = "Сначала остановите текущую запись.";
        return;
      }
      starting = true;
      button.disabled = true;
      status.textContent = "Ожидаем разрешение на доступ к микрофону…";
      try {
        stream = await navigator.mediaDevices.getUserMedia({ audio: true });
        if (signal.aborted) { release(); return; }
        const preferred = ["audio/webm;codecs=opus", "audio/mp4", "audio/ogg;codecs=opus"].find(type => MediaRecorder.isTypeSupported(type));
        recorder = new MediaRecorder(stream, preferred ? { mimeType: preferred } : undefined);
        activeRecorder = recorder;
        const chunks = [];
        let bytes = 0;
        recorder.ondataavailable = event => {
          if (event.data.size) {
            chunks.push(event.data);
            bytes += event.data.size;
            if (bytes > 20 * 1024 * 1024 && recorder.state === "recording") recorder.stop();
          }
        };
        recorder.onstop = () => {
          if (signal.aborted) return;
          try {
            const type = recorder.mimeType || "audio/webm";
            const ext = type.includes("mp4") ? "m4a" : type.includes("ogg") ? "ogg" : "webm";
            const blob = new Blob(chunks, { type });
            if (!blob.size || blob.size > 20 * 1024 * 1024) throw new Error("Recording size");
            const transfer = new DataTransfer();
            transfer.items.add(new File([blob], `recording.${ext}`, { type }));
            input.files = transfer.files;
            input.dispatchEvent(new Event("change", { bubbles: true }));
            if (objectUrl) URL.revokeObjectURL(objectUrl);
            objectUrl = URL.createObjectURL(blob);
            player.src = objectUrl;
            player.hidden = false;
            status.textContent = "Запись готова. Прослушайте её и нажмите «Отправить ответ».";
          } catch {
            status.textContent = "Не удалось подготовить запись. Прикрепите аудиофайл вручную.";
          } finally { release(); }
        };
        recorder.onerror = () => {
          status.textContent = "Ошибка записи. Попробуйте ещё раз или прикрепите аудиофайл.";
          release();
        };
        recorder.start(1000);
        stop.disabled = false;
        button.classList.add("is-recording");
        status.textContent = "Идёт запись… Максимальная длительность — 2 минуты.";
        timer = setTimeout(() => { if (recorder.state === "recording") recorder.stop(); }, 120000);
      } catch {
        release();
        status.textContent = "Микрофон недоступен. Разрешите доступ или прикрепите готовый аудиофайл.";
      } finally { starting = false; }
    });
    stop.addEventListener("click", () => {
      if (recorder?.state === "recording") {
        stop.disabled = true;
        recorder.stop();
      }
    });
    input.addEventListener("change", () => {
      if (objectUrl) {
        URL.revokeObjectURL(objectUrl);
        status.textContent = "Запишите ответ или загрузите готовый аудиофайл.";
      }
      objectUrl = null;
      player.removeAttribute("src");
      player.hidden = true;
    });
    form.addEventListener("submit", event => {
      if (starting || recorder?.state === "recording") {
        event.preventDefault();
        status.textContent = "Остановите запись перед отправкой ответа.";
      }
    });
    function releaseRecording() {
      if (recorder?.state === "recording") recorder.stop();
      release();
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    }
    window.addEventListener("pagehide", releaseRecording, { signal });
    signal.addEventListener("abort", releaseRecording, { once: true });
  });

  document.querySelectorAll('input[type="file"]').forEach(input => {
    const picker = document.createElement("div");
    picker.className = "file-picker";
    const browse = document.createElement("span");
    browse.className = "file-browse";
    const browseText = document.createElement("span");
    browseText.textContent = "Выбрать файл";
    browseText.setAttribute("aria-hidden", "true");
    const selection = document.createElement("div");
    selection.className = "file-selection";
    selection.setAttribute("aria-live", "polite");
    input.before(picker);
    browse.append(browseText, input);
    picker.append(browse, selection);
    let canEditFiles = false;
    try { canEditFiles = !!new DataTransfer().items; } catch {}
    let selected = Array.from(input.files);

    function updateSelection() {
      browseText.textContent = input.multiple && selected.length && canEditFiles ? "Добавить файлы"
        : input.multiple ? "Выбрать файлы" : "Выбрать файл";
      selection.replaceChildren();
      const names = selected.length ? selected.map(file => file.name) : ["Файлы не выбраны"];
      if (!input.multiple && !selected.length) names[0] = "Файл не выбран";
      names.forEach((name, index) => {
        const row = document.createElement("div");
        row.className = "file-selection-row";
        const filename = document.createElement("span");
        filename.className = "file-name";
        filename.textContent = name;
        row.append(filename);
        if (selected.length && (canEditFiles || index === names.length - 1)) {
          const clear = document.createElement("button");
          clear.className = "icon-button file-clear";
          clear.type = "button";
          clear.textContent = "×";
          clear.title = canEditFiles ? `Убрать файл «${name}»` : "Убрать выбранные файлы";
          clear.setAttribute("aria-label", clear.title);
          clear.addEventListener("click", () => {
            if (canEditFiles && selected.length > 1) {
              setFiles(selected.filter((_, fileIndex) => fileIndex !== index));
            } else input.value = "";
            input.dispatchEvent(new Event("change", { bubbles: true }));
            input.focus();
          });
          row.append(clear);
        }
        selection.append(row);
      });
    }
    function setFiles(files) {
      const transfer = new DataTransfer();
      files.forEach(file => transfer.items.add(file));
      input.files = transfer.files;
    }
    updateSelection();
    input.addEventListener("change", event => {
      const picked = Array.from(input.files);
      if (event.isTrusted && input.multiple && canEditFiles && selected.length && picked.length) {
        const signature = file => JSON.stringify([file.name, file.size, file.lastModified]);
        const combined = new Map([...selected, ...picked].map(file => [signature(file), file]));
        setFiles([...combined.values()]);
      }
      selected = Array.from(input.files);
      updateSelection();
      validateUploadSizes(input.form);
    });
  });
  document.querySelectorAll('.current-attachments input[type="checkbox"]').forEach(box => {
    box.addEventListener("change", () => validateUploadSizes(box.form));
  });

  document.getElementById("go-back")?.addEventListener("click", () => {
    if (history.length > 1) history.back();
    else document.querySelector(".error-page a[href]")?.click();
  });

  document.querySelectorAll(".student-picker").forEach(picker => {
    const boxes = [...picker.querySelectorAll('input[type="checkbox"]')];
    const dropdown = picker.querySelector("details");
    const summary = dropdown?.querySelector("summary");
    const validate = () => {
      const count = boxes.filter(box => box.checked).length;
      boxes[0]?.setCustomValidity(count ? "" : "Выберите хотя бы одного ученика.");
      if (summary) summary.textContent = count ? `Выбрано: ${count}` : "Выбрать учеников";
    };
    boxes[0]?.addEventListener("invalid", () => { if (dropdown) dropdown.open = true; });
    picker.addEventListener("change", validate);
    validate();
  });

  if (questionsBox) window.addEventListener("pageshow", updateQuestionButtons, { signal });
  return () => lifetime.abort();
}

function validateUploadSizes(form) {
  const inputs = [...form.querySelectorAll('input[type="file"]')];
  if (!inputs.length) return true;
  const limit = 25 * 1024 * 1024;
  const files = inputs.flatMap(input => [...input.files]);
  const maximum = Number(form.querySelector("[data-max-files]")?.dataset.maxFiles);
  const retained = form.querySelectorAll('.current-attachments input[type="checkbox"]:not(:checked)').length;
  const oversized = files.find(file => file.size > limit);
  const message = files.length + retained > maximum ? `Можно прикрепить до ${maximum} файлов. Уберите лишние вложения.`
    : oversized ? `Файл «${oversized.name}» превышает максимальный размер 25 МБ. Выберите файл поменьше.`
    : files.reduce((sum, file) => sum + file.size, 0) > limit ? "Общий размер файлов превышает 25 МБ. Уменьшите размер или количество файлов." : "";
  let notice = form.querySelector(".upload-size-error");
  if (!notice && message) {
    notice = document.createElement("p");
    notice.className = "notice error upload-size-error";
    notice.setAttribute("role", "alert");
    inputs[0].closest(".field").append(notice);
  }
  if (notice) {
    notice.textContent = message;
    notice.hidden = !message;
  }
  inputs.forEach(input => input.setCustomValidity(message));
  return !message;
}

{
  const appliedMarkup = new WeakMap();
  let pending = false, expiredBadge, dismissalPending = false, revision = 0;

  function showNotifications(badge, list, { count, html }) {
    if (badge && badge.textContent !== String(count)) badge.textContent = count;
    if (list?.isConnected && typeof html === "string" && html !== appliedMarkup.get(list)) {
      list.innerHTML = html;
      appliedMarkup.set(list, html);
    }
  }

  async function updateNotifications() {
    if (pending || dismissalPending || document.hidden) return;
    const notificationBadge = document.querySelector("[data-notification-updates]");
    if (!notificationBadge || notificationBadge === expiredBadge) return;
    const list = document.getElementById("notification-list");
    const url = new URL(notificationBadge.dataset.notificationUpdates, location.href);
    if (list) url.searchParams.set("list", "1");
    pending = true;
    const requestedRevision = revision;
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 10000);
    try {
      const response = await fetch(url, { signal: controller.signal });
      if (response.status === 401) {
        expiredBadge = notificationBadge;
        return;
      }
      if (!response.ok) return;
      const payload = await response.json();
      if (!notificationBadge.isConnected || requestedRevision !== revision) return;
      const canRefreshList = list && !list.contains(document.activeElement) && !list.querySelector("form[aria-busy]");
      showNotifications(notificationBadge, canRefreshList ? list : null, payload);
    } catch {
      // Keep the existing notifications while the connection is unavailable.
    } finally {
      clearTimeout(timeout);
      pending = false;
    }
  }

  document.addEventListener("submit", async event => {
    const form = event.target;
    if (event.defaultPrevented || !form.matches("form[data-notification-dismiss]")) return;
    const list = form.closest("#notification-list");
    if (!list) return;
    event.preventDefault();
    if (dismissalPending) return;

    dismissalPending = true;
    revision++;
    const cardIndex = [...list.querySelectorAll(".notification-card")].indexOf(form.closest(".notification-card"));
    const buttons = [...list.querySelectorAll("[data-notification-dismiss] button:enabled")];
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 10000);
    list.querySelector("[data-dismiss-error]")?.remove();
    list.setAttribute("aria-busy", "true");
    buttons.forEach(button => { button.disabled = true; });
    let focusTarget = event.submitter;
    try {
      const response = await fetch(form.action, {
        method: "POST",
        headers: { Accept: "application/json" },
        body: new FormData(form),
        signal: controller.signal,
      });
      if (!response.ok || response.redirected) throw new Error("Dismissal failed");
      const payload = await response.json();
      if (list.isConnected) {
        showNotifications(document.querySelector("[data-notification-updates]"), list, payload);
        const remaining = list.querySelectorAll(".notification-card [data-notification-dismiss] button");
        focusTarget = remaining[Math.min(Math.max(cardIndex, 0), remaining.length - 1)] || list;
        if (focusTarget === list) list.tabIndex = -1;
      }
    } catch {
      if (list.isConnected) {
        const notice = document.createElement("p");
        notice.className = "notice error";
        notice.dataset.dismissError = "";
        notice.setAttribute("role", "alert");
        notice.textContent = "Не удалось отметить уведомление. Попробуйте ещё раз.";
        list.prepend(notice);
      }
    } finally {
      clearTimeout(timeout);
      dismissalPending = false;
      list.removeAttribute("aria-busy");
      buttons.forEach(button => { button.disabled = false; });
      if (document.activeElement === document.body) focusTarget?.focus({ preventScroll: true });
    }
  }, { capture: true });

  setInterval(updateNotifications, 30000);
  document.addEventListener("visibilitychange", updateNotifications);
  window.addEventListener("online", updateNotifications);
}

let disposePage = initializePage();
revealAnchor();

const shell = document.getElementById("page-shell");
let renderedUrl = new URL(location.href);
let navigation;

function pageKey(url) {
  return url.pathname + url.search;
}

function showSection() {
  revealAnchor();
  const target = anchorTarget();
  if (target?.matches("details, article")) target.scrollIntoView({ behavior: "instant" });
  else window.scrollTo({ top: 0, behavior: "instant" });
}

function pageError(container, message) {
  container.querySelector("[data-navigation-error]")?.remove();
  const notice = document.createElement("p");
  notice.className = "notice error";
  notice.dataset.navigationError = "";
  notice.setAttribute("role", "alert");
  notice.tabIndex = -1;
  container.prepend(notice);
  notice.textContent = message;
  notice.focus();
}

async function fetchPage(url, body, signal) {
  for (let redirects = 0; redirects < 8; redirects++) {
    if (url.origin !== location.origin) throw new Error("Unexpected destination");
    const response = await fetch(url, {
      method: body ? "POST" : "GET", body, signal,
      headers: { "X-StudySpace-Navigation": "1", Accept: "text/html" },
    });
    const next = response.headers.get("X-StudySpace-Location");
    if (next && response.status === 204) {
      url = new URL(next, url);
      body = undefined;
      continue;
    }
    if (response.redirected) url = new URL(response.url);
    if (url.origin !== location.origin || !response.headers.get("Content-Type")?.includes("text/html")) {
      throw new Error("Unexpected page response");
    }
    const page = new DOMParser().parseFromString(await response.text(), "text/html");
    return { page, url, ok: response.ok };
  }
  throw new Error("Too many redirects");
}

async function openPage(url, { body, form, historyChange = false } = {}) {
  navigation?.abort();
  const controller = new AbortController();
  navigation = controller;
  const timeout = setTimeout(() => controller.abort("timeout"), body ? 120000 : 15000);
  const busy = form || shell;
  const buttons = [...(form?.querySelectorAll('button:not([type="button"]):enabled') || [])];
  busy.setAttribute("aria-busy", "true");
  buttons.forEach(button => { button.disabled = true; });
  busy.querySelector("[data-navigation-error]")?.remove();

  try {
    const result = await fetchPage(url, body, controller.signal);
    if (controller.signal.aborted) throw new Error("Navigation cancelled");
    const next = result.page.getElementById("page-shell");
    if (!next) throw new Error("Page unavailable");
    const error = result.page.querySelector(".error-page p")?.textContent;
    if (form && !result.ok && error) {
      pageError(form, error);
      return;
    }
    if (result.url.href !== location.href) {
      if (historyChange) history.replaceState(null, "", result.url);
      else history.pushState(null, "", result.url);
    }
    renderedUrl = result.url;
    closeMenu();
    disposePage();
    shell.replaceChildren(...next.childNodes);
    document.body.classList.toggle("guest", result.page.body.classList.contains("guest"));
    document.title = result.page.title;
    disposePage = initializePage();
    const main = shell.querySelector("#main");
    main.tabIndex = -1;
    main.focus({ preventScroll: true });
    showSection();
  } catch {
    if (controller.signal.aborted && controller.signal.reason !== "timeout") return;
    if (historyChange) history.replaceState(null, "", renderedUrl);
    pageError(form || shell.querySelector("#main"), form
      ? "Не удалось получить ответ. Проверьте результат перед повторной отправкой."
      : "Не удалось открыть страницу. Попробуйте ещё раз.");
  } finally {
    clearTimeout(timeout);
    if (busy !== shell || navigation === controller) busy.removeAttribute("aria-busy");
    buttons.forEach(button => { button.disabled = false; });
  }
}

document.addEventListener("click", event => {
  if (event.defaultPrevented || event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
  const link = event.target.closest("a[href]");
  if (!link || link.target || link.hasAttribute("download")) return;
  const url = new URL(link.href);
  if (url.origin !== location.origin) return;
  event.preventDefault();
  if (link.classList.contains("skip-link")) {
    const main = shell.querySelector("#main");
    main.tabIndex = -1;
    main.focus();
    return;
  }
  closeMenu();
  if (pageKey(url) !== pageKey(renderedUrl)) {
    openPage(url);
    return;
  }
  navigation?.abort();
  shell.removeAttribute("aria-busy");
  if (url.href !== location.href) history.pushState(null, "", url);
  renderedUrl = url;
  showSection();
});

document.addEventListener("submit", event => {
  if (event.defaultPrevented) return;
  const form = event.target;
  const submitter = event.submitter;
  const url = new URL(submitter?.getAttribute("formaction") ?? form.action, location.href);
  const method = (submitter?.getAttribute("formmethod") || form.method).toLowerCase();
  if (url.origin !== location.origin || form.target || (method !== "post" && method !== "get")) return;
  event.preventDefault();
  if (form.hasAttribute("aria-busy") || !validateUploadSizes(form)
      || (form.dataset.confirm && !window.confirm(form.dataset.confirm))) return;
  const data = new FormData(form, submitter || undefined);
  if (method === "get") url.search = new URLSearchParams(data).toString();
  openPage(url, { form, body: method === "post" ? data : undefined });
});

window.addEventListener("popstate", () => {
  const url = new URL(location.href);
  if (pageKey(url) !== pageKey(renderedUrl)) {
    openPage(url, { historyChange: true });
    return;
  }
  navigation?.abort();
  shell.removeAttribute("aria-busy");
  renderedUrl = url;
  showSection();
});
