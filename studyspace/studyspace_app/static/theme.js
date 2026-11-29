(() => {
  let theme;
  try { theme = localStorage.getItem("studyspace-theme"); } catch {}
  const dark = theme === "dark" || (theme !== "light" && matchMedia("(prefers-color-scheme: dark)").matches);
  document.documentElement.dataset.theme = dark ? "dark" : "light";

  let anchor;
  try { anchor = decodeURIComponent(location.hash.slice(1)); } catch { return; }
  const aliases = { "add-student": "students", progress: "tests", "new-homework": "homework", "new-test": "tests" };
  const section = /^homework-\d+$/.test(anchor) ? "homework" : (Object.hasOwn(aliases, anchor) ? aliases[anchor] : anchor);
  if (["students", "schedule", "homework", "tests", "student-settings"].includes(section)) {
    document.documentElement.dataset.initialSection = section;
  }
})();
