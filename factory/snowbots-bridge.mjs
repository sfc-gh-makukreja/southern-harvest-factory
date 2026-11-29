#!/usr/bin/env node
// Talks to the local SnowBots App Server the way its own chat window does (Agent Host Protocol over
// ws://127.0.0.1:8787/ahp). Used only by the CoWork Software Factory in local mode.
//
//   node snowbots-bridge.mjs find <TICKET> [<thread tag>]   -> JSON: the conversation that holds this ticket
//   node snowbots-bridge.mjs send <chatUri> <file with text> -> JSON: {ok}
//   node snowbots-bridge.mjs room <title>                    -> JSON: {chatUri, session}: a new crew room (one per ticket)
//   node snowbots-bridge.mjs queue <chatUri> <file> <id>     -> JSON: {ok, id, status}: hand the message to SnowBots' own
//                                                               chat queue (durable; sent when the room's turn ends)
//   node snowbots-bridge.mjs queued <chatUri> <id>           -> JSON: getQueuedTurn {found, status, turnId, turn}
//   node snowbots-bridge.mjs status <chatUri>                -> JSON: getChatStatus {busy, turnId, ...} + queue length
//   node snowbots-bridge.mjs cancel <chatUri>                -> JSON: {cancelled, turnId}: stop the room's running turn
//
// `find` never writes. `send` posts one user message, exactly like typing it in SnowBots. `queue` is the same
// message through the composer's queue ("Queued" under the chat box): the App Server keeps it in sessions.db
// (chat_queue), survives restarts, and starts the turn itself once the room is idle, so nothing waits on us.
import { pathToFileURL } from "node:url"
import { readFileSync } from "node:fs"
import { randomUUID } from "node:crypto"
import path from "node:path"
import os from "node:os"

import { existsSync } from "node:fs"
// The Agent Host Protocol client ships with SnowBots itself: use the copy from the desktop app, then the CLI, then a
// snowbots-app source checkout (SNOWBOTS_APP_SRC), so nobody needs the source to run the floor.
const AHP_DIRS = [
  process.env.SNOWBOTS_APP_SRC && path.join(process.env.SNOWBOTS_APP_SRC, "node_modules"),
  "/Applications/SnowBots.app/Contents/Resources/server/node_modules",
  path.join(os.homedir(), "Applications/SnowBots.app/Contents/Resources/server/node_modules"),
  path.join(os.homedir(), ".snowbots/cli/current/apps/server/node_modules"),
  path.join(os.homedir(), "Desktop/Code/snowbots-app/node_modules"),
].filter(Boolean).map((d) => path.join(d, "@microsoft/agent-host-protocol/dist"))
const AHP_DIST = AHP_DIRS.find((d) => existsSync(path.join(d, "client/index.js")))
if (!AHP_DIST) {
  process.stdout.write(JSON.stringify({ error: "SnowBots' Agent Host Protocol client not found: install the SnowBots app" }) + "\n")
  process.exit(1)
}
const pkg = (sub) => pathToFileURL(path.join(AHP_DIST, sub)).href
const { PROTOCOL_VERSION } = await import(pkg("types/index.js"))
const { AhpClient } = await import(pkg("client/index.js"))
const { WebSocketTransport } = await import(pkg("ws/index.js"))
const AHP = process.env.SNOWBOTS_AHP || "ws://127.0.0.1:8787/ahp"
const GROUP = process.env.FACTORY_GROUP || "pr-crew"

const out = (o) => { process.stdout.write(JSON.stringify(o) + "\n") }

async function open() {
  const transport = await WebSocketTransport.connect(AHP)
  const client = new AhpClient(transport, { requestTimeoutMs: 60_000 })
  client.connect()
  await client.initialize({ clientId: "cowork-software-factory-" + randomUUID().slice(0, 8), protocolVersions: [PROTOCOL_VERSION], initialSubscriptions: [] })
  return client
}

const textOf = (m) => {
  if (!m) return ""
  if (typeof m.text === "string") return m.text
  if (typeof m.content === "string") return m.content
  if (Array.isArray(m.content)) return m.content.map((c) => c?.text || "").join(" ")
  return JSON.stringify(m).slice(0, 4000)
}

async function find(client, ticket, thread) {
  const { items = [] } = await client.request("listSessions", {})
  const bySession = new Map(items.map((s) => [s.resource ?? s.uri ?? s.session, s]))
  // Every stored message that names the ticket, across all conversations (the host's own full-text search).
  const { hits = [] } = await client.request("searchTranscripts", { query: ticket })
  const convs = new Map()
  for (const h of hits) {
    if (h.personaId !== GROUP || !String(h.text || "").includes(ticket)) continue
    const c = convs.get(h.sessionUri) || { sessionUri: h.sessionUri, title: h.sessionTitle, mentions: 0, lastAt: 0, evidence: "", by: "" }
    c.mentions += 1
    if (h.createdAt > c.lastAt) { c.lastAt = h.createdAt; c.evidence = String(h.text).replace(/\s+/g, " ").slice(0, 220); c.by = h.authorName }
    convs.set(h.sessionUri, c)
  }
  const ranked = [...convs.values()].map((c) => {
    const s = bySession.get(c.sessionUri) || items.find((x) => (x._meta?.sessionUri || x.resource) === c.sessionUri)
    return { ...c, chatUri: s?._meta?.chatUri || null, isMain: s?._meta?.isMain === true, thread: !!s?._meta?.thread }
  }).filter((c) => c.chatUri && !c.thread)
  // The conversation that talked about this ticket most recently is where the crew is working it.
  ranked.sort((a, b) => b.lastAt - a.lastAt)
  return { ticket, thread: thread || null, match: ranked[0] || null, others: ranked.slice(1, 4) }
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms))
const BUSY = "Chat is busy" // SnowBots' BUSY_REJECTION (apps/web/src/lib/queue.ts)

// Like SnowBots' own composer: wait while another turn holds the chat, send, then watch the chat's
// stream for our turn coming back. A busy refusal goes back to waiting; any other refusal is an error.
// Only a turn the host accepted counts as sent.
async function send(client, chatUri, text, maxWaitMs = Number(process.env.BRIDGE_SEND_MAX_MS) || 6 * 3600_000) {
  const { subscription } = await client.subscribe(chatUri)
  const deadline = Date.now() + maxWaitMs
  let waited = 0, attempts = 0
  while (Date.now() < deadline) {
    const status = await client.request("getChatStatus", { channel: chatUri }).catch(() => ({}))
    if (status.busy) { await sleep(4000); waited += 4; continue }
    attempts += 1
    const turnId = randomUUID()
    client.dispatch(chatUri, { type: "chat/turnStarted", turnId, startedAt: new Date().toISOString(),
                               message: { text, origin: { kind: "user" } } })
    const verdict = await new Promise((resolve) => {
      const timer = setTimeout(() => resolve({ unknown: true }), 20_000)
      ;(async () => {
        for await (const ev of subscription) {
          if (ev.type !== "action") continue
          const act = ev.params?.action
          if (act?.type !== "chat/turnStarted" || act.turnId !== turnId) continue
          clearTimeout(timer)
          return resolve({ rejected: ev.params?.rejectionReason || null })
        }
      })()
    })
    if (verdict.rejected === BUSY) { await sleep(4000); waited += 4; continue }
    if (verdict.rejected) return { ok: false, error: `SnowBots refused the message: ${verdict.rejected}`, chatUri }
    if (verdict.unknown) {
      // No echo: look for the text in the conversation before calling it sent.
      const { hits = [] } = await client.request("searchTranscripts", { query: text.split(/\s+/).slice(0, 6).join(" ") }).catch(() => ({}))
      const found = hits.some((h) => String(h.text || "").trim() === text && Date.now() - h.createdAt < 120_000)
      if (!found) return { ok: false, error: "SnowBots didn't confirm the message", chatUri }
    }
    return { ok: true, chatUri, turnId, waitedSeconds: waited, attempts }
  }
  return { ok: false, error: `the crew stayed busy for ${Math.round(maxWaitMs / 60000)} minutes; nothing was sent`, chatUri }
}

const [cmd, a, b] = process.argv.slice(2)
let client
try {
  client = await open()
  if (cmd === "find") out(await find(client, a, b))
  else if (cmd === "persona") { // a bot's own conversation by title, e.g. persona crew-triage "Triage queue"
    const { items = [] } = await client.request("listSessions", {})
    const mine = items.filter((s) => s._meta?.personaId === a && !s._meta?.thread)
      .map((s) => ({ chatUri: s._meta?.chatUri, title: s.title || "", isMain: s._meta?.isMain === true, lastAt: s._meta?.lastAt || 0 }))
      .sort((x, y) => (y.title.toLowerCase().includes((b || "").toLowerCase()) - x.title.toLowerCase().includes((b || "").toLowerCase())) || (y.lastAt - x.lastAt))
    const m = mine.find((c) => b && c.title.toLowerCase().includes(b.toLowerCase())) || null
    out({ persona: a, match: m, others: mine.slice(0, 5) })
  }
  else if (cmd === "send") out(await send(client, a, readFileSync(b, "utf8").trim()))
  else if (cmd === "queue") { // SnowBots' durable chat queue; the id makes a retry a no-op (enqueue is idempotent)
    const id = process.argv[5] || `bridge-${randomUUID()}`
    const text = readFileSync(b, "utf8").trim()
    const view = await client.request("queueMessage", { channel: a, id, text, attachments: [] })
    const q = await client.request("getQueuedTurn", { channel: a, id }).catch(() => ({}))
    out({ ok: q.found === true, id, chatUri: a, status: q.status || null, turnId: q.turnId || null,
          queueLength: (view?.items || []).length, ...(q.found ? {} : { error: "SnowBots didn't keep the queued message" }) })
  }
  else if (cmd === "queued") out(await client.request("getQueuedTurn", { channel: a, id: b }))
  else if (cmd === "status") {
    const st = await client.request("getChatStatus", { channel: a })
    const q = await client.request("listQueue", { channel: a }).catch(() => ({ items: [] }))
    out({ busy: !!st?.busy, turnId: st?.turnId || null, queued: (q.items || []).map((i) => ({ id: i.id, at: i.at, text: String(i.text || "").slice(0, 120) })) })
  }
  else if (cmd === "cancel") { // the AHP request the window's Stop button sends; a chat/turnCancelled action does nothing
    const st = await client.request("getChatStatus", { channel: a })
    if (!st?.busy || !st.turnId) out({ cancelled: false, why: "no turn is running in the room", chatUri: a })
    else out({ ...(await client.request("cancelTurn", { channel: a, turnId: st.turnId })), chatUri: a, requested: st.turnId })
  }
  else if (cmd === "room") { // a new conversation in the crew group, like "New conversation" in SnowBots' window
    const channel = `ahp-session:/${randomUUID()}`
    const r = await client.request("createSession", { channel, provider: "crew", personaId: GROUP, mode: "new", title: String(a || "Crew ticket").slice(0, 120) })
    out({ ok: !!r?.chat, chatUri: r?.chat || null, session: r?.session || channel, title: r?.title || a, existing: !!r?.existing })
  }
  else if (cmd === "watch") { // one JSON line every few seconds: which crew members SnowBots shows as working
    const CREW = new Set([GROUP, "crew-triage", "crew-coder", "reviewer", "crew-verifier", "crew-pr-bot", "crew-customer-service", "dispatcher", "crew-scout", "crew-librarian"])
    let chats = [], listedAt = 0
    // Follow every crew conversation's live stream and report, as they happen, the steps a bot starts
    // and what it posts. Same events SnowBots' own chat window draws as "Activity" and messages.
    const followed = new Set(), pending = new Map()
    const GENERIC = new Set(["Terminal", "Preparing file…", "Read", "Edit", "Write", "Bash", "Tool"])
    const label = (a) => {
      let d = ""
      try { d = JSON.parse(a.toolInput || "{}").description || "" } catch {}
      let t = d || a.displayName || a.toolName || ""
      // Shorten paths but keep the part that names the ticket (tmp-SNOW-…/file).
      t = t.replace(/\/Users\/[^/ ]+\/Desktop\/Code\/snowbots\//g, "").replace(/\/Users\/[^/ ]+\//g, "~/").replace(/\s+/g, " ").trim()
      return t.length > 140 ? t.slice(0, 137) + "…" : t
    }
    function follow(c) {
      followed.add(c.chatUri)
      const turns = new Map() // turnId -> {bot, text}
      ;(async () => {
        try {
          const { subscription } = await client.subscribe(c.chatUri)
          for await (const ev of subscription) {
            if (ev.type !== "action") continue
            const a = ev.params?.action || {}
            const t = turns.get(a.turnId) || { bot: null, text: "" }
            if (a.author?.id) t.bot = a.author.id
            if (a.turnId) turns.set(a.turnId, t)
            const bot = t.bot || (c.persona !== GROUP ? c.persona : null)
            if (a.type === "chat/toolCallStart") {
              // One tool call arrives several times as its label fills in (command, then its description):
              // wait a moment and report only the last label, and skip placeholder ones.
              const id = a.toolCallId || Math.random()
              const prev = pending.get(id)
              if (prev) clearTimeout(prev.timer)
              const entry = { text: label(a) || prev?.text || "", bot, chat: c.title, at: prev?.at || Date.now() }
              entry.timer = setTimeout(() => {
                pending.delete(id)
                if (entry.text && !GENERIC.has(entry.text)) out({ kind: "step", at: entry.at, bot: entry.bot, chat: entry.chat, text: entry.text })
              }, 1500)
              pending.set(id, entry)
            } else if (a.type === "chat/delta" && typeof a.content === "string") {
              if (t.text.length < 600) t.text += a.content
            } else if (a.type === "chat/turnStarted" && a.message?.origin?.kind === "user") {
              out({ kind: "said", at: Date.now(), bot: "you", chat: c.title, text: String(a.message.text || "").slice(0, 240) })
            } else if (a.type === "chat/turnComplete") {
              const said = t.text.replace(/\s+/g, " ").trim()
              if (said && said !== "(pass)") out({ kind: "said", at: Date.now(), bot, chat: c.title, text: said.length > 240 ? said.slice(0, 237) + "…" : said })
              turns.delete(a.turnId)
            }
          }
        } catch { followed.delete(c.chatUri) }
      })()
    }
    for (;;) {
      if (Date.now() - listedAt > 60_000) {
        const { items = [] } = await client.request("listSessions", {})
        chats = items.filter((s) => CREW.has(s._meta?.personaId) && s._meta?.chatUri && (s._meta?.isMain || Date.now() - (s._meta?.lastAt || 0) < 12 * 3600_000))
          .map((s) => ({ chatUri: s._meta.chatUri, title: s.title || "", persona: s._meta.personaId }))
        listedAt = Date.now()
        for (const c of chats) if (!followed.has(c.chatUri)) follow(c)
      }
      const bots = {}
      for (const c of chats) {
        const st = await client.request("getChatStatus", { channel: c.chatUri }).catch(() => null)
        if (!st?.busy) continue
        if (c.persona !== GROUP) { bots[c.persona] = { chat: c.title }; continue }
        for (const p of st.crewParticipants || []) if (p.state === 2) bots[p.member.id] = { chat: c.title, since: p.startedAt }
        if (st.crewSchedule?.speaking?.id) bots[st.crewSchedule.speaking.id] ??= { chat: c.title }
      }
      out({ at: Date.now(), bots })
      await sleep(4000)
    }
  }
  else out({ error: "usage: find <TICKET> [thread] | send <chatUri> <textfile> | queue <chatUri> <textfile> <id> | queued <chatUri> <id> | status <chatUri> | cancel <chatUri> | room <title>" })
} catch (e) {
  out({ error: String(e?.message || e) })
  process.exitCode = 1
} finally {
  try { await client?.shutdown() } catch {}
  setTimeout(() => process.exit(process.exitCode || 0), 50)
}
