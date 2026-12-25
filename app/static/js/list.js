const labels = {
  id: "№",
  created_at: "Создан",
  client: "Клиент",
  pickup: "Откуда",
  dropoff: "Куда",
  courier: "Курьер",
  cost: "Сумма",
  status: "Статус",
  name: "Название",
  phone: "Телефон",
  active: "На смене",
  district: "Район",
  address: "Адрес",
  base: "Цена, ₽",
  per_kg: "За кг, ₽",
  max_kg: "Лимит, кг",
  availability: "Состояние",
}
const states = {
  new: "Создан",
  assigned: "Назначен",
  transit: "В пути",
  delivered: "Доставлен",
  cancelled: "Отменен",
}
const badge = (status) => `<span class="state ${esc(status)}">${esc(states[status])}</span>`
const option = (id, title, selected) =>
  `<option value="${esc(id)}" ${String(id) === String(selected) ? "selected" : ""}>${esc(title)}</option>`
const selectOptions = (list, selected) =>
  list.map((r) => option(r.id, r.name + (r.phone ? " · " + r.phone : ""), selected)).join("")
const input = (name, title, value = "", extra = "") =>
  `<label>${title}<input required name="${name}" value="${esc(value)}" ${extra}></label>`
function cell(key, value, type) {
  if (value === null) return "-"
  if (["status", "Статус"].includes(key)) return badge(value)
  if (["created_at", "Создан"].includes(key)) return dateText(value)
  if (key === "Дата") return esc(value.split("-").reverse().join("."))
  if (key === "cost") return money(value)
  if (key === "Заказ" || (key === "id" && type === "orders"))
    return `<a href="#detail/${+value}">№${+value}</a>`
  if (typeof value === "boolean") return value ? "Да" : "Нет"
  return esc(value)
}

function table(result, type, actions, compact = false) {
  const headers = result.headers
  const heading = headers
    .map((key, i) => {
      const title = key === "name" && ["clients", "couriers"].includes(type) ? "ФИО" : labels[key] || key
      const arrow = result.sort === i + 1 ? (result.direction === "asc" ? " ↑" : " ↓") : ""
      return compact ? `<th>${title}</th>` : `<th><a href="#" data-sort="${i + 1}">${title}${arrow}</a></th>`
    })
    .join("")
  const rows = result.data
    .slice(0, compact ? 7 : 12)
    .map(
      (row) => `<tr>
      ${headers.map((key) => `<td>${cell(key, row[key], type)}</td>`).join("")}
      ${actions ? `<td class="action-cell">${actions(row)}</td>` : ""}</tr>`,
    )
    .join("")
  const pager = compact
    ? ""
    : `<div class="between pager">
      <span>Записей ${result.count} · Страница ${result.page} из ${result.pages}</span>
      <div class="actions">
      ${result.page > 1 ? `<button class="btn" data-page="${result.page - 1}">Назад</button>` : ""}
      ${result.page < result.pages ? `<button class="btn" data-page="${result.page + 1}">Далее</button>` : ""}
      </div>
    </div>`
  return `<div class="scroll"><table><thead><tr>${heading}${actions ? "<th>Действия</th>" : ""}</tr></thead>
    <tbody>${rows || '<tr><td colspan="12">Записей нет</td></tr>'}</tbody></table></div>${pager}`
}

async function collection(path, type, extra = "", fixed = {}, actions = null) {
  const params = new URLSearchParams(location.hash.split("?")[1])
  const anchor = location.hash.split("?")[0]
  const filter = `<form class="filters inset" id="filters">
        <input aria-label="Поиск" type="search" maxlength="100" name="q" placeholder="Поиск"
               value="${esc(params.get("q"))}">
        ${extra}<button class="btn primary">Найти</button><a href="${esc(anchor)}">Сбросить</a></form>`
  const query = new URLSearchParams({ ...Object.fromEntries(params), ...fixed })
  view.insertAdjacentHTML("beforeend", `<div class="panel plain">${filter}</div>`)
  const filters = $("#filters")
  for (const field of filters.elements) if (params.has(field.name)) field.value = params.get(field.name)
  const update = () => (location.hash = anchor + "?" + params.toString())
  filters.onsubmit = handle((form) => {
    params.delete("page")
    for (const [key, value] of new FormData(form)) value ? params.set(key, value) : params.delete(key)
    update()
  })
  const result = await api(path + "?" + query)
  if (!filters.isConnected) return
  filters.insertAdjacentHTML("afterend", table(result, type, actions))
  for (const el of view.querySelectorAll("[data-sort],[data-page]")) {
    el.onclick = handle(() => {
      if (el.dataset.sort) {
        const sort = +el.dataset.sort
        params.set("sort", sort)
        params.set("direction", sort === result.sort && result.direction === "asc" ? "desc" : "asc")
      }
      params.set("page", el.dataset.page || 1)
      update()
    })
  }
}
