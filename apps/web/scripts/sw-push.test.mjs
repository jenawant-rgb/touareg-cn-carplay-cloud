import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import vm from "node:vm";

const source = await readFile(
  new URL("../public/sw.js", import.meta.url),
  "utf8",
);

function loadWorker(extra = {}) {
  const listeners = {};
  const shown = [];
  const focused = [];
  const opened = [];
  const self = {
    addEventListener(type, handler) {
      (listeners[type] ||= []).push(handler);
    },
    registration: {
      showNotification(title, options) {
        shown.push({ title, options });
        return Promise.resolve();
      },
      pushManager: extra.pushManager,
    },
    clients: {
      async matchAll() {
        return extra.windows || [];
      },
      async openWindow(url) {
        opened.push(url);
        return { url };
      },
    },
    location: { origin: "https://garage.example" },
  };
  vm.runInNewContext(
    source,
    {
      self,
      URL,
      Uint8Array,
      atob: globalThis.atob,
      fetch: extra.fetch || (async () => ({ ok: false })),
      Promise,
      setTimeout,
    },
    { filename: "sw.js" },
  );
  async function dispatch(type, event) {
    const waits = [];
    for (const handler of listeners[type] || []) {
      handler({
        ...event,
        waitUntil(promise) {
          waits.push(promise);
        },
      });
    }
    await Promise.all(waits);
  }
  return { dispatch, shown, focused, opened };
}

test("push shows the server reminder and keeps its tag", async () => {
  const worker = loadWorker();
  await worker.dispatch("push", {
    data: {
      json: () => ({
        title: "云·途锐",
        body: "停车时车窗未关",
        tag: "open:123",
        url: "/",
      }),
    },
  });
  assert.equal(worker.shown.length, 1);
  assert.equal(worker.shown[0].title, "云·途锐");
  assert.equal(worker.shown[0].options.body, "停车时车窗未关");
  assert.equal(worker.shown[0].options.tag, "open:123");
  assert.equal(worker.shown[0].options.data.url, "/");
  assert.equal(worker.shown[0].options.icon, "/vw-192.png");
});

test("push falls back to plain text for an older payload", async () => {
  const worker = loadWorker();
  await worker.dispatch("push", {
    data: {
      json: () => {
        throw new Error("not json");
      },
      text: () => "手动测试",
    },
  });
  assert.equal(worker.shown.length, 1);
  assert.equal(worker.shown[0].options.body, "手动测试");
});

test("notification click focuses an existing app window", async () => {
  let focused = 0;
  const worker = loadWorker({
    windows: [
      {
        url: "https://garage.example/settings",
        async focus() {
          focused += 1;
          return "focused";
        },
      },
    ],
  });
  await worker.dispatch("notificationclick", {
    notification: { data: { url: "/" }, close() {} },
  });
  assert.equal(focused, 1);
  assert.deepEqual(worker.opened, []);
});

test("notification click opens the app when no window exists", async () => {
  const worker = loadWorker({ windows: [] });
  await worker.dispatch("notificationclick", {
    notification: { data: { url: "/" }, close() {} },
  });
  assert.deepEqual(worker.opened, ["https://garage.example/"]);
});

test("subscription change re-subscribes and uploads the new endpoint", async () => {
  const calls = [];
  let unsubscribed = 0;
  let subscribeOptions;
  const worker = loadWorker({
    fetch: async (url, options = {}) => {
      if (url === "/api/push/status") {
        return {
          ok: true,
          json: async () => ({
            configured: true,
            publicKey: "A".repeat(87),
          }),
        };
      }
      if (url === "/api/push/subscribe") {
        calls.push(JSON.parse(options.body));
        return { ok: true, json: async () => ({ ok: true }) };
      }
      throw new Error("unexpected " + url);
    },
    pushManager: {
      async getSubscription() {
        return {
          async unsubscribe() {
            unsubscribed += 1;
          },
        };
      },
      async subscribe(options) {
        subscribeOptions = options;
        return {
          toJSON: () => ({
            endpoint: "https://web.push.apple.com/new",
            keys: { p256dh: "p".repeat(87), auth: "a".repeat(22) },
          }),
        };
      },
    },
  });
  await worker.dispatch("pushsubscriptionchange", {});
  assert.equal(unsubscribed, 1);
  assert.equal(subscribeOptions.userVisibleOnly, true);
  assert.equal(subscribeOptions.applicationServerKey.length, 65);
  assert.deepEqual(calls, [
    {
      endpoint: "https://web.push.apple.com/new",
      keys: { p256dh: "p".repeat(87), auth: "a".repeat(22) },
    },
  ]);
});
