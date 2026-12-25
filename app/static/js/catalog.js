const catalogs = {
  clients: ["Клиенты", "Клиент", ["name", "phone"]],
  couriers: ["Курьеры", "Курьер", ["name", "phone", "active"]],
  addresses: ["Адреса", "Адрес", ["district_id", "address"]],
  districts: ["Районы", "Район", ["name"]],
  tariffs: ["Тарифы", "Тариф", ["name", "base", "per_kg", "max_kg"]],
}
async function directory(type, id) {
  const [title, singular, fields] = catalogs[type]
  if (id) {
    const isNew = id === "new"
    const row = isNew ? { active: true } : await api(type + "/" + id)
    header(singular, `<a class="btn" href="#${type}">← ${title}</a>`)
    const controls = fields
      .map((k) => {
        if (k === "active")
          return `<label><input type="checkbox" name="active" ${row.active ? "checked" : ""}> На смене</label>`
        if (k === "district_id")
          return `<label>Район<select name="district_id" required>
            ${selectOptions(opts.districts, row.district_id)}
          </select></label>`
        if (k === "phone") return input(k, "Телефон", row.phone, 'type="tel" placeholder="+79001234567"')
        if (k === "name")
          return input(
            k,
            fields.includes("phone") ? "ФИО" : "Название",
            row[k],
            `minlength="2" maxlength="${fields.includes("phone") ? 100 : 80}"`,
          )
        if (k === "address") return input(k, "Улица, дом, квартира", row[k], 'minlength="3" maxlength="150"')
        return input(k, labels[k], row[k], `type="number" step="${k === "max_kg" ? ".001" : ".01"}" min="0"`)
      })
      .join("")
    view.innerHTML = `<form class="panel stack compact" id="entry">
          ${controls}
          <div class="actions"><button class="btn primary">Сохранить</button><a href="#${type}">Отмена</a></div>
          </form>`
    $("#entry").onsubmit = handle(async (form) => {
      const data = formData(form)
      if (!isNew) data.version = row.version
      if (type === "addresses") data.district_id = Number(data.district_id)
      if (type === "couriers") data.active = form.elements.active.checked
      const path = isNew ? type : type + "/" + id
      const result = await api(path, isNew ? "POST" : "PUT", data)
      const toOrder = type === "clients" && isNew && location.hash.endsWith("?order=1")
      location.hash = toOrder ? "new?client_id=" + result.id : type
    })
    return
  }
  header(title, `<a class="btn primary" href="#${type}/new">＋ Добавить</a>`)
  if (type === "clients") {
    view.innerHTML = `<details class="panel"><summary>Загрузка клиентов из CSV</summary>
          <form id="csv" class="filters"><input name="file" type="file" accept=".csv" required>
          <button class="btn">Импортировать</button></form>
          <span class="muted">UTF-8 · Заголовок name;phone · До 2 МБ</span></details>`
    $("#csv").onsubmit = handle(async (form) => {
      const result = await api("import", "POST", new FormData(form))
      await render()
      notice([`Добавлено ${result.count} · Отклонено ${result.errors.length}`, ...result.errors].join("\n"))
    })
  }
  function tools(row) {
    let extra = ""
    if (type === "clients")
      extra += `<a href="#new?client_id=${row.id}">Новый заказ</a><a href="#reports/3?client_id=${row.id}">Заказы</a>`
    return `<div class="tools">${extra}<a href="#${type}/${row.id}">Изменить</a>
          <button class="danger" data-delete="${row.id}" data-version="${row.version}">Удалить</button></div>`
  }
  await collection(type, type, "", {}, tools)
  for (const button of view.querySelectorAll("[data-delete]")) {
    button.onclick = handle(async () => {
      const data = button.dataset
      if (!confirm(button.textContent + " запись №" + data.delete + "?")) return
      await api(type + "/" + data.delete + "?version=" + data.version, "DELETE")
      await render()
    })
  }
}

async function reports(number) {
  const n = Number(number || 1)
  const titles = await api("reports")
  header("Отчеты", n === 8 ? '<button id="refresh" class="btn primary">Обновить выручку</button>' : "")
  const tabs = titles.map((title, i) => {
    const active = i + 1 === n ? "primary" : ""
    return `<a href="#reports/${i + 1}" class="btn ${active}">${esc(title)}</a>`
  })
  view.innerHTML = `<div class="tabs">${tabs.join("")}</div>`
  if (n === 8) {
    view.insertAdjacentHTML("beforeend", '<p class="muted">После оплаты обновите сводку выручки.</p>')
    $("#refresh").onclick = handle(async () => {
      await api("reports/refresh", "POST")
      await render()
      notice("Выручка обновлена")
    })
  }
  if (n === 4)
    view.insertAdjacentHTML("beforeend", '<p class="muted">Более пяти заказов без учета отмененных.</p>')
  const select =
    n === 3 ? `<select aria-label="Клиент" name="client_id">${selectOptions(opts.clients)}</select>` : ""
  const params = new URLSearchParams(location.hash.split("?")[1])
  const defaults = n === 3 && !params.has("client_id") ? { client_id: opts.clients[0]?.id || 1 } : {}
  await collection("reports/" + n, "reports", select, defaults)
}
