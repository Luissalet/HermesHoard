// In the copy that is kept: hear the recording a paragraph comes from, and turn the days with the arrow keys.
(function () {
  let sound = null, on = null;
  document.addEventListener("click", function (e) {
    const b = e.target.closest(".pg-oir");
    if (!b) return;
    if (on === b && sound && !sound.paused) { sound.pause(); return; }
    if (sound) sound.pause();
    if (on !== b) { sound = new Audio(b.dataset.a); on = b; }
    sound.onplay = function () { b.setAttribute("aria-pressed", "true"); };
    sound.onpause = sound.onended = function () { b.setAttribute("aria-pressed", "false"); };
    sound.play();
  });
  document.addEventListener("keydown", function (e) {
    if (e.key !== "ArrowRight" && e.key !== "ArrowLeft" || e.ctrlKey || e.metaKey || e.altKey) return;
    const pages = [].slice.call(document.querySelectorAll(".tapa,.pg")), next = pages.filter(function (p) { const y = p.getBoundingClientRect().top; return e.key === "ArrowRight" ? y > 40 : y < -40; });
    const to = e.key === "ArrowRight" ? next[0] : next[next.length - 1];
    if (to) { e.preventDefault(); to.scrollIntoView(); }
  });
})();
