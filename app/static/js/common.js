const $ = (selector) => document.querySelector(selector)
const esc = (value) =>
  String(value ?? "").replace(
    /[&<>"']/g,
    (char) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[char],
  )
const money = (value) => Number(value).toLocaleString("ru-RU", { maximumFractionDigits: 2 }) + " ₽"
const dateText = (value) =>
  new Date(value).toLocaleString("ru-RU", {
    timeZone: "Europe/Moscow",
    dateStyle: "short",
    timeStyle: "short",
  })
const formData = (form) => Object.fromEntries(new FormData(form))

async function api(path, method = "GET", body) {
  const headers = { "X-Requested-With": "Mayak" }
  if (body && !(body instanceof FormData)) {
    headers["Content-Type"] = "application/json"
    body = JSON.stringify(body)
  }
  const result = await fetch("/api/" + path, { method, headers, body, cache: "no-store" })
  if (result.status === 204) return
  const data = await result.json()
  if (!result.ok) throw new Error(data.detail || "Не удалось выполнить операцию")
  return data
}

function notice(text = "", error = false) {
  const el = $("#message")
  if (!el) return
  el.className = error ? "notice problem" : "notice"
  el.textContent = text
  if (text) el.scrollIntoView({ block: "nearest" })
}

function handle(fn) {
  return async (event) => {
    event.preventDefault()
    const control = event.submitter || event.currentTarget
    control.disabled = true
    notice()
    try {
      await fn(event.currentTarget)
    } catch (err) {
      notice(err.message, true)
    } finally {
      control.disabled = false
    }
  }
}
