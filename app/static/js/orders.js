const newButton = '<a class="btn primary" href="#new">＋ Новый заказ</a>'
const orderLink = '<a class="btn" href="#orders">← К заказам</a>'

async function orderList() {
  header("Заказы", newButton)
  const select = `<select aria-label="Статус" name="status"><option value="">Все статусы</option>
       <option value="working">В работе</option>${Object.entries(states)
         .map(([k, v]) => option(k, v))
         .join("")}</select>`
  const filters = `${select}<select name="district_id" aria-label="Район доставки"><option value="">Все районы</option>
        ${selectOptions(opts.districts)}</select><label>С <input type="date" name="since"></label>
        <label>По <input type="date" name="until"></label>`
  await collection("orders", "orders", filters)
}

function parcel(item = {}) {
  return `<div class="parcel">
        ${input("description", "Содержимое", item.description, 'maxlength="100" placeholder="Документы"')}
        ${input("weight", "Вес, кг", item.weight, 'type="number" step=".001" min=".001" max="1000"')}
        <button type="button" class="btn remove" aria-label="Убрать посылку">×</button></div>`
}

async function orderForm(id) {
  const o = id ? await api("orders/" + id) : {}
  header(id ? "Изменить заказ №" + id : "Новый заказ", orderLink)
  const selected = o.client_id || new URLSearchParams(location.hash.split("?")[1]).get("client_id")
  const client = `<label>Клиент<select name="client_id" required>
        <option value="">Выберите клиента</option>${selectOptions(opts.clients, selected)}</select></label>
        <a href="#clients/new?order=1">Добавить клиента</a>`
  const address = (key, title, district) => `<h2>${title}</h2>
      <label>Район<select name="${key}_district" required><option value="">Выберите район</option>
      ${selectOptions(opts.districts, district)}</select></label>
      ${input(key, "Улица, дом, квартира", o[key], 'minlength="3" maxlength="150" placeholder="ул. Лесная, д. 5"')}`
  view.innerHTML = `<form class="split align-start" id="orderForm">
      <div class="stack"><section class="panel stack">${client}
      ${address("pickup", "Откуда забрать", o.pickup_district_id)}
      ${address("dropoff", "Куда доставить", o.district_id)}
      <label>Комментарий<textarea name="comment" rows="2" maxlength="300"
        placeholder="Например, код домофона">${esc(o.comment)}</textarea></label>
      </section>
      <section class="panel stack"><div class="between"><h2>Посылки</h2>
        <button class="btn" type="button" id="add">+ Добавить</button></div>
      <div class="stack" id="parcels">${(o.items || [{}]).map(parcel).join("")}</div></section></div>
      <section class="panel stack"><h2>Тариф доставки</h2>
      ${opts.tariffs
        .map(
          (t, i) => `<label class="choice">
        <input type="radio" name="tariff_id" value="${t.id}" required
               ${o.tariff_id === t.id || (!id && !i) ? "checked" : ""}>
      <span><b>${esc(t.name)}</b> · до ${+t.max_kg} кг<br>
      <span class="muted">${money(t.base)} + ${money(t.per_kg)}/кг</span></span></label>`,
        )
        .join("")}
      <div class="between"><b>Общий вес</b><strong id="weight"></strong></div>
      <span class="muted">Текущие цены и лимиты веса действуют при оформлении,
        смене тарифа или изменении состава посылок.</span>
      <button class="btn primary">${id ? "Сохранить изменения" : "Оформить заказ"}</button></section>
      </form>`
  const parcels = $("#parcels")
  const update = () => {
    const grams = Array.from(parcels.querySelectorAll("[name=weight]")).reduce(
      (n, f) => n + Math.round(Number(f.value) * 1000),
      0,
    )
    $("#weight").textContent = (grams / 1000).toLocaleString("ru-RU") + " кг"
    for (const button of parcels.querySelectorAll(".remove")) button.disabled = parcels.children.length === 1
    $("#add").disabled = parcels.children.length >= 50
  }
  $("#add").onclick = () => {
    parcels.insertAdjacentHTML("beforeend", parcel())
    update()
  }
  parcels.onclick = (e) => {
    if (e.target.matches(".remove") && parcels.children.length > 1) {
      e.target.closest(".parcel").remove()
      update()
    }
  }
  parcels.oninput = update
  update()
  $("#orderForm").onsubmit = handle(async (form) => {
    const data = formData(form)
    const place = (key) => ({ address: data[key], district_id: Number(data[key + "_district"]) })
    const items = Array.from(parcels.children, (row) => ({
      description: row.querySelector("[name=description]").value,
      weight: row.querySelector("[name=weight]").value,
    }))
    const result = await api(id ? "orders/" + id : "orders", id ? "PUT" : "POST", {
      version: o.version,
      client_id: Number(data.client_id),
      tariff_id: Number(data.tariff_id),
      comment: data.comment,
      pickup: place("pickup"),
      dropoff: place("dropoff"),
      items,
    })
    location.hash = "detail/" + result.id
  })
}

function operations(o) {
  const fresh = o.status === "new"
  const buttons = []
  if (fresh) {
    buttons.push(
      opts.couriers.length
        ? `<form data-action="assign" class="stack">
          <label>Свободные курьеры<select name="courier_id">${selectOptions(opts.couriers)}</select></label>
          <button class="btn primary">Назначить курьера</button></form>`
        : "Нет свободных курьеров",
    )
  }
  if (o.status === "assigned")
    buttons.push('<form data-action="transit"><button class="btn primary">Отправить в путь</button></form>')
  if (o.status === "transit")
    buttons.push(`<form data-action="complete" class="stack">
        ${input("amount", "Сумма оплаты, ₽", o.cost, 'type="number" min=".01" step=".01"')}
        <label>Способ оплаты<select name="method">
          <option value="card">Карта</option><option value="cash">Наличные</option>
        </select></label>
        <button class="btn primary">Оплатить и завершить</button></form>`)
  if (fresh || o.status === "assigned")
    buttons.push('<form data-action="cancel"><button class="btn warn">Отменить заказ</button></form>')
  if (fresh) buttons.push('<form data-action="delete"><button class="danger">Удалить заказ</button></form>')
  return buttons.length ? `<section class="panel stack"><h2>Действия</h2>${buttons.join("")}</section>` : ""
}

async function detail(id) {
  const url = "orders/" + id
  const o = await api(url)
  const edit = o.status === "new" ? `<a class="btn primary" href="#edit/${o.id}">Изменить</a>` : ""
  header("Заказ №" + o.id, orderLink + edit)
  const history = o.history.map(
    (h) =>
      `<div class="between">${badge(h.status)}<span class="muted">${dateText(h.changed_at)}</span></div>`,
  )
  const payment = o.payment
    ? `<div class="notice">
        Оплачено ${o.payment.method === "card" ? "картой" : "наличными"} · ${dateText(o.payment.paid_at)}
      </div>`
    : ""
  view.innerHTML = `<div class="split align-start"><div class="stack">
    <section class="panel stack">
    <div class="between"><h2>${esc(o.client)}</h2>${badge(o.status)}</div>
    <div class="muted">${esc(o.phone)} · ${dateText(o.created_at)}</div>
    <div class="route"><div><span>Откуда · ${esc(o.pickup_area)}</span>${esc(o.pickup)}</div>
    <div><span>Куда · ${esc(o.district)}</span>${esc(o.dropoff)}</div></div>
    ${o.comment ? `<p>${esc(o.comment)}</p>` : ""}
    <div class="between">Курьер<b>${esc(o.courier || "Не назначен")}</b></div></section>
    <section class="panel stack"><h2>Посылки</h2>
    ${o.items.map((p) => `<div class="between">${esc(p.description)}<b>${+p.weight} кг</b></div>`).join("")}
    <div class="between total">${esc(o.tariff)}<h2>${money(o.cost)}</h2></div>
    ${payment}
    </section></div>
    <div class="stack">${operations(o)}
    <section class="panel stack"><h2>История заказа</h2>
    ${history.join("")}
    </section></div></div>`
  for (const form of view.querySelectorAll("[data-action]")) {
    form.onsubmit = handle(async () => {
      const action = form.dataset.action
      if (
        ["delete", "cancel"].includes(action) &&
        !confirm(action === "delete" ? "Удалить заказ безвозвратно?" : "Отменить доставку?")
      )
        return
      if (action === "delete") {
        await api(url + "?version=" + o.version, "DELETE")
        location.hash = "orders"
        return
      }
      const body = formData(form)
      if (action === "assign") body.courier_id = Number(body.courier_id)
      await api(url + "/" + action, "POST", body)
      await render()
    })
  }
}
