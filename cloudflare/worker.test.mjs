import test from "node:test";
import assert from "node:assert/strict";
import { ejecutar, trocear, traducir } from "./worker.mjs";

const ORIG = "<@&123> **Patch 1.2**\n- New stuff\nRead: https://store.steampowered.com/news/app/1";
function montar({ ultimo = "10", ia, mensajes = [] }) {
  const kv = new Map(ultimo ? [["ultimo", ultimo]] : []);
  const posts = [];
  globalThis.fetch = async (url, o) => {
    if (o.method === "POST") { posts.push(JSON.parse(o.body)); return Response.json({ id: "1" }); }
    if (url.includes("/messages")) {
      const a = BigInt(new URL(url).searchParams.get("after"));
      return Response.json(mensajes.filter((m) => BigInt(m.id) > a).reverse());
    }
    return Response.json({ last_message_id: "99" });
  };
  const env = { DISCORD_TOKEN: "x", ORIGEN: "1", DESTINO: "2", AI: { run: ia },
    ESTADO: { get: async (k) => kv.get(k) ?? null, put: async (k, v) => void kv.set(k, v) } };
  return { env, kv, posts };
}
const buena = async (_m, i) => ({ choices: [{ message: { content: i.messages[1].content.replace("New stuff", "Novedades") } }] });

test("traduce en orden, conserva mención y enlace, y no repite", async () => {
  const t = montar({ ia: buena, mensajes: [{ id: "11", content: ORIG }, { id: "12", content: "New stuff" }] });
  assert.equal(await ejecutar(t.env), 2);
  assert.equal(t.posts[0].content, ORIG.replace("New stuff", "Novedades"));
  assert.equal(t.posts[0].nonce, "11-0");
  assert.equal(t.posts[1].content, "Novedades");
  assert.equal(await ejecutar(t.env), 0);
  assert.equal(t.posts.length, 2);
});
test("primer arranque no republica", async () => {
  const t = montar({ ultimo: null, ia: buena, mensajes: [{ id: "11", content: "a" }] });
  await ejecutar(t.env);
  assert.equal(t.kv.get("ultimo"), "99"); assert.equal(t.posts.length, 0);
});
test("si un modelo rompe los marcadores usa el otro", async () => {
  let n = 0;
  const t = montar({ ia: async (m, i) => (++n === 1 ? { response: "sin enlaces" } : buena(m, i)) });
  assert.match(await traducir(t.env, ORIG), /<@&123>.*Novedades.*https:/s);
  assert.equal(n, 2);
});
test("si todo falla no publica ni pierde la noticia", async () => {
  const t = montar({ ia: async () => { throw new Error("cuota"); }, mensajes: [{ id: "11", content: ORIG }] });
  await assert.rejects(ejecutar(t.env));
  assert.equal(t.posts.length, 0); assert.equal(t.kv.get("ultimo"), "10");
});
test("trocea sin perder texto", () => {
  const p = trocear("palabra ".repeat(800));
  assert.ok(p.every((x) => x.length <= 1990));
  assert.equal(p.join(" ").match(/palabra/g).length, 800);
});
