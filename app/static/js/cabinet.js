const view = $("#view")
let opts

function header(title, actions = "") {
  $("#heading").textContent = title
  $("#actions").innerHTML = actions
  document.title = title + " · Маяк"
}

function chart(data) {
  const peak = Math.max(1, ...data.chart.map((day) => Number(day.total)))
  const bars = data.chart.map(
    (day) => `<div class="bar" title="${money(day.total)}">
      <b>${Math.round(day.total)}</b><div style="height:${(day.total / peak) * 107}px"></div>
      <span>${day.day.slice(5).split("-").reverse().join(".")}</span></div>`,
  )
  const available = data.available.map(
    (c) => `<div class="person">
      <span class="avatar">${esc(c.name[0])}</span>${esc(c.name)}<span class="dot"></span>
    </div>`,
  )
  return `<div class="split">
    <section class="panel">
      <div class="between"><h2>Выручка</h2><a href="#reports/8">Открыть отчет →</a></div>
      <p class="muted">Последние 7 дней с оплатой · ₽</p>
      <div class="chart">${bars.join("") || "Пока нет оплат"}</div>
    </section>
    <section class="panel">
      <div class="between"><h2>Свободные курьеры</h2><a href="#reports/2">Все →</a></div>
      ${available.join("") || "Нет свободных курьеров"}
    </section>
  </div>`
}

async function home() {
  const data = await api("overview")
  header("Обзор", newButton)
  const cards = [
    ["Новые заказы", "waiting", "orders?status=new"],
    ["В работе", "working", "orders?status=working"],
    ["Доставлено", "done", "orders?status=delivered"],
    ["Курьеры свободны", "free", "reports/2"],
  ]
  const icons = ["orders", "couriers", "reports", "clients"]
  const metrics = cards.map(
    ([key, field, link], i) =>
      `<a class="panel metric" href="#${link}">
        ${key}<b>${data.stats[field]}</b>
        <i>${document.querySelector("#" + icons[i] + "Icon").innerHTML}</i></a>`,
  )
  const result = await api("orders")
  view.innerHTML = `<div class="metrics">${metrics.join("")}</div>${chart(data)}
    <section class="panel plain"><div class="inset between"><h2>Последние заказы</h2>
    <a href="#orders">Все заказы →</a></div>${table(result, "orders", null, true)}</section>`
}

async function render() {
  notice()
  view.replaceChildren()
  const route = location.hash.slice(1).split("?")[0] || "home"
  if (!/^[a-z]+(\/(new|[1-9][0-9]*))?$/.test(route)) throw new Error("Неверный адрес")
  const [section, id] = route.split("/")
  opts = await api("options")
  for (const link of document.querySelectorAll("nav a"))
    link.classList.toggle("selected", link.hash === "#" + section)
  if (section === "home") await home()
  else if (section === "detail") await detail(id)
  else if (["new", "edit"].includes(section)) await orderForm(id)
  else if (section === "orders") await orderList()
  else if (section === "reports") await reports(id)
  else if (Object.hasOwn(catalogs, section)) await directory(section, id)
  else throw new Error("Страница недоступна")
}

function navigate() {
  window.scrollTo(0, 0)
  render().catch((error) => notice(error.message, true))
}
window.onhashchange = navigate
window.addEventListener("pageshow", (event) => {
  if (event.persisted) navigate()
})
navigate()
