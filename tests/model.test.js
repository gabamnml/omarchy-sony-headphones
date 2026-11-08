// Bar label tests for Model.js. Run with: node --test tests/
const test = require("node:test")
const assert = require("node:assert")
const fs = require("node:fs")
const path = require("node:path")
const vm = require("node:vm")

const M = {}
// Model.js is a QML library; drop its `.pragma library` line so plain node can load it.
const source = fs.readFileSync(path.join(__dirname, "..", "Model.js"), "utf8").replace(/^\.pragma .*$/m, "")
vm.runInNewContext(source, M)

const connected = (extra) => Object.assign({ connected: true, name: "WH-1000XM4", nc_mode: "noise-cancelling", battery: 80 }, extra)

test("model name is shortened to the XM generation", () => {
  assert.strictEqual(M.modelShort("WH-1000XM4"), "XM4")
  assert.strictEqual(M.modelShort("WH-1000XM5"), "XM5")
  assert.strictEqual(M.modelShort("wh-1000xm3"), "XM3")
  assert.strictEqual(M.modelShort("Some Other Headset"), "Sony")
  assert.strictEqual(M.modelShort(undefined), "Sony")
})

test("markup-shaped names never reach the bar", () => {
  assert.strictEqual(M.modelShort('<img src="https://example.invalid/x">'), "Sony")
  assert.strictEqual(M.modelShort("<b>XM4</b>"), "XM4")
})

test("label carries the mode", () => {
  assert.strictEqual(M.barLabel(connected(), true, ""), "XM4 NC")
  assert.strictEqual(M.barLabel(connected({ nc_mode: "ambient-sound" }), true, ""), "XM4 AMB")
  assert.strictEqual(M.barLabel(connected({ nc_mode: "wind-noise-reduction" }), true, ""), "XM4 WIND")
  assert.strictEqual(M.barLabel(connected({ nc_mode: "off" }), true, ""), "XM4 OFF")
  assert.strictEqual(M.barLabel(connected({ nc_mode: "mystery" }), true, ""), "XM4")
})

test("battery shows only when low and enabled", () => {
  assert.strictEqual(M.barLabel(connected({ battery: 80 }), true, ""), "XM4 NC")
  assert.strictEqual(M.barLabel(connected({ battery: 20 }), true, ""), "XM4 NC 20%")
  assert.strictEqual(M.barLabel(connected({ battery: 5 }), false, ""), "XM4 NC")
  assert.strictEqual(M.batteryLow(connected({ battery: 21 })), false)
  assert.strictEqual(M.batteryLow(connected({ battery: null })), false)
  assert.strictEqual(M.batteryLow({ connected: false, battery: 5 }), false)
})

test("disconnected keeps the last known model", () => {
  assert.strictEqual(M.barLabel({ connected: false }, true, "WH-1000XM4"), "XM4")
  assert.strictEqual(M.barLabel(null, true, ""), "Sony")
})
