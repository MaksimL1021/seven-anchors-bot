/* Mini App «7 телесных якорей».
   Вся логика открытия практик проверяется на бэкенде — фронт лишь отображает
   присланное состояние. Аудио запрашивается через защищённый эндпоинт с initData. */

const tg = window.Telegram ? window.Telegram.WebApp : null;
const initData = tg ? tg.initData : "";

if (tg) {
  tg.ready();
  tg.expand();
}

const $ = (sel, root = document) => root.querySelector(sel);

function showError(msg) {
  const el = $("#error");
  el.textContent = msg;
  el.classList.remove("hidden");
}

function formatCountdown(ms) {
  if (ms <= 0) return "скоро";
  const totalMin = Math.ceil(ms / 60000);
  const h = Math.floor(totalMin / 60);
  const m = totalMin % 60;
  if (h > 0) return `${h} ч ${m} мин`;
  return `${m} мин`;
}

let state = null;
const timers = [];

function renderDay(day, links) {
  const tpl = $("#day-template").content.cloneNode(true);
  const article = $(".day", tpl);
  $(".day__badge", tpl).textContent = day.day;
  $(".day__title", tpl).textContent = day.title;

  if (!day.unlocked) {
    article.classList.add("day--locked");
    $(".day__lock", tpl).hidden = false;
    $(".day__locked", tpl).hidden = false;
    const timerEl = $(".day__timer", tpl);
    const unlockAt = day.unlock_at ? new Date(day.unlock_at).getTime() : null;
    const tick = () => {
      if (!unlockAt) { timerEl.textContent = "…"; return; }
      const left = unlockAt - Date.now();
      if (left <= 0) {
        timerEl.textContent = "готово — обновите";
        return;
      }
      timerEl.textContent = formatCountdown(left);
    };
    tick();
    timers.push(setInterval(tick, 30000));
    return article;
  }

  // Открытый день
  const introEl = $(".day__intro", tpl);
  if (day.intro) introEl.textContent = day.intro; else introEl.remove();

  $(".day__howto-text", tpl).textContent = day.how_to || "";

  // Задание может отсутствовать (день 6) — прячем блок целиком.
  if (day.task) {
    $(".day__task-text", tpl).textContent = day.task;
  } else {
    $(".day__task", tpl).remove();
  }

  const outroEl = $(".day__outro", tpl);
  if (day.outro) outroEl.textContent = day.outro; else outroEl.remove();

  if (day.has_audio && day.audio_url) {
    const playBtn = $(".btn--play", tpl);
    const audio = $(".day__audio", tpl);
    playBtn.hidden = false;
    playBtn.addEventListener("click", () => {
      // initData передаём как _auth — бэкенд проверит и подпись, и разблокировку.
      audio.src = `/api${day.audio_url}?_auth=${encodeURIComponent(initData)}`;
      audio.hidden = false;
      playBtn.hidden = true;
      audio.play().catch(() => {});
    });
  }

  // День 5: доп. текст + кнопка «Поговорить»
  if (day.has_talk_button) {
    const talk = $(".day__talk", tpl);
    talk.hidden = false;
    $(".day__talk-text", tpl).textContent = day.talk_text || "";
    $(".day__talk-btn", tpl).href = links.talk || "#";
  }

  return article;
}

function render() {
  $("#how-to-use").textContent = state.how_to_use || "";

  const daysRoot = $("#days");
  daysRoot.innerHTML = "";
  timers.forEach(clearInterval);
  timers.length = 0;

  for (const day of state.days) {
    daysRoot.appendChild(renderDay(day, state.links || {}));
  }

  // Финальный экран — только когда открыты все дни.
  const final = $("#final");
  if (state.all_unlocked) {
    final.classList.remove("hidden");
    $("#final-text").textContent = state.final_screen_text || "";
    $("#demo-btn").href = (state.links && state.links.demo) || "#";
  } else {
    final.classList.add("hidden");
  }
}

async function load() {
  try {
    const res = await fetch("/api/practices", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ initData }),
    });
    if (res.status === 401) { showError("Не удалось подтвердить вход. Откройте практики из бота."); return; }
    if (res.status === 404) { showError("Профиль не найден. Начните с бота командой /start."); return; }
    if (!res.ok) { showError("Ошибка загрузки. Попробуйте позже."); return; }
    state = await res.json();
    render();
  } catch (e) {
    showError("Нет соединения. Проверьте интернет и попробуйте снова.");
  }
}

load();
// Периодически обновляем состояние (вдруг открылась новая практика).
setInterval(load, 60000);
