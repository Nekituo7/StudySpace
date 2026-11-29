"use strict";

const themeButtons = document.querySelectorAll(".theme-toggle");
let savedTheme;
try { savedTheme = localStorage.getItem("studyspace-theme"); } catch {}
function setTheme(theme) {
  document.documentElement.dataset.theme = theme;
  themeButtons.forEach(button => {
    button.setAttribute("aria-label", theme === "dark" ? "Включить светлую тему" : "Включить тёмную тему");
    button.setAttribute("aria-pressed", String(theme === "dark"));
  });
}
const systemTheme = matchMedia("(prefers-color-scheme: dark)");
setTheme(savedTheme || (systemTheme.matches ? "dark" : "light"));
systemTheme.addEventListener("change", event => {
  if (!savedTheme) setTheme(event.matches ? "dark" : "light");
});
themeButtons.forEach(button => button.addEventListener("click", () => {
  savedTheme = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
  setTheme(savedTheme);
  try { localStorage.setItem("studyspace-theme", savedTheme); } catch {}
}));
const menu = document.querySelector(".menu-toggle");
const backdrop = document.querySelector(".menu-backdrop");
function closeMenu() {
  menu?.setAttribute("aria-expanded", "false");
  document.querySelector(".sidebar")?.classList.remove("menu-open");
  document.body.classList.remove("menu-is-open");
  if (document.querySelector(".app-shell")) document.querySelector(".app-shell").inert = false;
  if (backdrop) backdrop.hidden = true;
}
menu?.addEventListener("click", () => {
  if (menu.getAttribute("aria-expanded") === "true") return closeMenu();
  menu.setAttribute("aria-expanded", "true");
  document.querySelector(".sidebar").classList.add("menu-open");
  document.body.classList.add("menu-is-open");
  backdrop.hidden = false;
  document.querySelector(".app-shell").inert = true;
});
backdrop?.addEventListener("click", closeMenu);
document.addEventListener("keydown", event => {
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
document.querySelectorAll(".side-nav a, .account-link").forEach(link => link.addEventListener("click", closeMenu));
matchMedia("(min-width: 781px)").addEventListener("change", closeMenu);
const recovery = document.getElementById("recovery-dialog");
document.getElementById("open-recovery")?.addEventListener("click", () => {
  recovery.showModal();
  const login = document.getElementById("login").value;
  if (login) document.getElementById("reset-login").value = login;
});
document.getElementById("close-recovery")?.addEventListener("click", () => recovery.close());

function selectSection() {
  const workspace = document.querySelector(".workspace-grid");
  if (!workspace) return;
  const target = document.getElementById(decodeURIComponent(location.hash.slice(1)));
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
  if (target?.tagName === "DETAILS") target.open = true;
}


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

function revealAnchor() {
  selectSection();
  const id = decodeURIComponent(location.hash.slice(1));
  const target = document.getElementById(id);
  if (!target) return;
  if (target.tagName === "DETAILS") target.open = true;
  let parent = target.parentElement;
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
window.addEventListener("hashchange", () => {
  revealAnchor();
  window.scrollTo(0, 0);
  closeMenu();
});
revealAnchor();
document.querySelectorAll('a[href^="#"]').forEach(link => {
  link.addEventListener("click", () => {
    const target = document.getElementById(link.hash.slice(1));
    const titles = {homework:"Задания", tests:"Тесты и прогресс", schedule:"Расписание", students:"Мои ученики", "student-settings":"Доступ ученика"};
  const heading = document.querySelector(".topbar-title");
  if (heading) {
    heading.dataset.originalTitle ||= heading.textContent;
    heading.textContent = titles[selected?.id] || heading.dataset.originalTitle;
  }
  if (target?.tagName === "DETAILS") target.open = true;
  });
});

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
    if (objectUrl) URL.revokeObjectURL(objectUrl);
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
  window.addEventListener("pagehide", () => {
    if (recorder?.state === "recording") recorder.stop();
    release();
    if (objectUrl) URL.revokeObjectURL(objectUrl);
  });
});

function validateUploadSizes(form) {
  const inputs = [...form.querySelectorAll('input[type="file"]')];
  if (!inputs.length) return true;
  const limit = 25 * 1024 * 1024;
  const files = inputs.flatMap(input => [...input.files]);
  const oversized = files.find(file => file.size > limit);
  const message = oversized ? `Файл «${oversized.name}» превышает максимальный размер 25 МБ. Выберите файл поменьше.`
    : files.reduce((sum, file) => sum + file.size, 0) > limit ? "Общий размер файлов превышает 25 МБ. Уменьшите размер или количество файлов." : "";
  let notice = form.querySelector(".upload-size-error");
  if (!notice) {
    notice = document.createElement("p");
    notice.className = "notice error upload-size-error";
    notice.setAttribute("role", "alert");
    inputs[0].closest(".field").append(notice);
  }
  notice.textContent = message;
  notice.hidden = !message;
  inputs.forEach(input => input.setCustomValidity(message));
  return !message;
}
document.querySelectorAll('input[type="file"]').forEach(input => {
  input.addEventListener("change", () => validateUploadSizes(input.form));
});

document.querySelectorAll("form").forEach(form => {
  let submitting = false;
  form.addEventListener("submit", event => {
    if (event.defaultPrevented) return;
    if (!validateUploadSizes(form)) { event.preventDefault(); return; }
    if (form.dataset.confirm && !window.confirm(form.dataset.confirm)) {
      event.preventDefault();
      return;
    }
    if (submitting) { event.preventDefault(); return; }
    submitting = true;
    form.setAttribute("aria-busy", "true");
    form.querySelectorAll('button:not([type="button"])').forEach(button => { button.disabled = true; });
  });
  window.addEventListener("pageshow", () => {
    submitting = false;
    form.removeAttribute("aria-busy");
    form.querySelectorAll('button:not([type="button"])').forEach(button => { button.disabled = false; });
  });
});

document.getElementById("go-back")?.addEventListener("click", () => {
  if (history.length > 1) history.back();
  else location.assign("/");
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

if (questionsBox) window.addEventListener("pageshow", updateQuestionButtons);
