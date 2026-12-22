import PostalMime, { addressParser, decodeWords } from "postal-mime";
import { contentSignals } from "./content-signals.js";

// Email router for zabaev.pro / zabaev.dev
// clean      -> domain mailbox (zabaevu+pro@gmail.com / zabaevu+dev@gmail.com)
// suspicious -> zabaevu+suspicious@gmail.com
// spam       -> KV quarantine, dropped (never forwarded)

const ROUTES = { // Verified forwarding destinations, selected by recipient domain.
  "zabaev.pro": "zabaevu+pro@gmail.com",
  "zabaev.dev": "zabaevu+dev@gmail.com"
};
const SUSPICIOUS_INBOX = "zabaevu+suspicious@gmail.com"; // Review delivery for suspicious mail.

const SPAM_THRESHOLD = 60; // Store messages at or above this score without forwarding.
const SUSPICIOUS_THRESHOLD = 25; // Send messages at or above this score for review.
const MAX_BODY_SCAN = 524288; // 512 KiB
const MAX_KV_VALUE = 25 * 1024 * 1024; // KV value limit
const MAX_KV_METADATA = 1024; // KV serialized metadata limit, in UTF-8 bytes
const MIME_LIMITS = { // Bound MIME parsing work for attacker-controlled messages.
  maxNestingDepth: 20, // Maximum multipart nesting depth.
  maxHeadersSize: 65536, // Maximum raw header size in bytes.
  maxPartCount: 100, // Maximum number of MIME parts.
  maxRfc822NestingDepth: 3, // Maximum embedded message depth.
  maxForwardedAddresses: 100 // Maximum parsed forwarded addresses.
};
const SCORE_WEIGHTS = { // Authentication success never discounts content risk.
  dmarcFail: 40, // Preserve the existing DMARC failure penalty.
  spfFail: 15, // Apply SPF penalties to MAIL FROM, not HELO.
  spfSoftfail: 10, // A weaker negative result than a hard failure.
  dkimFail: 15, // Preserve the existing DKIM failure penalty.
  replyToMismatch: 12, // A reply destination differs from the visible sender.
  displayNameSpoof: 15, // The display name embeds another mailbox domain.
  suspiciousTld: 15, // The sender uses a listed high-risk suffix.
  missingMessageId: 5, // The message lacks its normal delivery identifier.
  dangerousAttachment: 35, // Each executable or active attachment adds risk.
  unscannedBody: 5 // The body exceeds the bounded MIME scan size.
};
const METADATA_LIMITS = { // Bound metadata previews before the serialized KV limit check.
  address: 200, // Maximum preview length for either mailbox address.
  subject: 200, // Maximum subject preview length.
  reasonCount: 8, // Maximum number of stored reason descriptions.
  reasons: 500, // Maximum combined reason preview length.
  attachmentName: 40 // Maximum filename preview in quarantine metadata only.
};
const QUARANTINE_PREFIX = "q:"; // Namespace retained raw messages in KV.
const QUARANTINE_PAGE_SIZE = 100; // Bound each quarantine listing response.
const HEADER_TERMINATOR_SIZE = 4; // Allow CRLF-CRLF at the header size boundary.
const HEADER_WIRE_ENCODING = "latin1"; // Count each raw header byte once; authentication syntax is ASCII.
const METADATA_PREVIEW_FIELDS = ["from", "to", "subject", "reasons"]; // Fields safe to shorten.
const DELIVERY_REJECTION = "Unable to deliver or store this message"; // Generic SMTP failure text.
const HTTP_STATUS = { unauthorized: 401, badRequest: 400, notFound: 404 }; // Quarantine API failures.

const SUSPICIOUS_TLDS = new Set([ // Preserve the existing sender suffix risk list.
  "zip", "mov", "top", "xyz", "click", "link", "loan", "work", "gq", "tk", "ml", "cf",
  "buzz", "rest", "cam", "surf", "icu", "cyou", "sbs", "quest", "monster", "lol", "bond",
  "cfd", "beauty", "makeup", "skin", "fit", "best", "life", "today", "support"
]);

const DANGEROUS_EXT = /\.(exe|scr|js|jse|vbs|vbe|bat|cmd|com|pif|jar|iso|img|lnk|hta|ps1|msi|reg|docm|xlsm|pptm|svg)$/i; // Active attachment filename suffixes.

class HeaderLimitError extends Error {}

function domainOf(addr) {
  if (!addr) return "";
  // Mailboxes are already parsed. The final @ separates a DNS domain from
  // the local part, which may itself contain quoted @ characters.
  const m = String(addr).match(/@([^@>\s,;"]+)>?\s*$/);
  return m ? m[1].toLowerCase().replace(/[.>]+$/, "") : "";
}

// Cloudflare prepends a trusted Authentication-Results header (authserv-id mx.cloudflare.net).
// Anything else in the header chain was supplied by the sender and must not be trusted.
function authResults(raw) {
  const result = { spf: null, dkim: null, dmarc: null };
  const fields = [];
  let field = "";
  let commentDepth = 0;
  let quoted = false;
  let escaped = false;
  // Headers.get() can join duplicate fields with commas. Stop at the first
  // field boundary, but not at separators inside comments or quoted values.
  for (const c of raw) {
    if (escaped) {
      if (!commentDepth) field += c;
      escaped = false;
      continue;
    }
    if ((quoted || commentDepth) && c === "\\") {
      if (!commentDepth) field += c;
      escaped = true;
      continue;
    }
    if (commentDepth) {
      if (c === "(") commentDepth++;
      if (c === ")") commentDepth--;
      continue;
    }
    if (c === '"') { quoted = !quoted; field += c; continue; }
    if (!quoted && c === "(") { commentDepth = 1; field += " "; continue; }
    if (!quoted && c === ")") return result;
    if (!quoted && c === ",") break;
    if (!quoted && c === ";") { fields.push(field.trim()); field = ""; continue; }
    field += c;
  }
  if (quoted || commentDepth || escaped) return result;
  fields.push(field.trim());
  if (!/^mx\.cloudflare\.net(?:\s+\d+)?$/i.test(fields.shift())) return result;
  let unscopedSpf = null;
  for (const value of fields) {
    const match = value.match(/^(spf|dkim|dmarc)(?:\/\d+)?\s*=\s*([a-z]+)(?=\s|$)/i);
    // Prefer MAIL FROM over an earlier HELO result. Keep the legacy
    // unscoped result only when no explicit MAIL FROM result is available.
    const properties = value.replace(/"(?:\\.|[^"\\])*"/g, '""');
    if (match?.[1].toLowerCase() === "spf" && !/\bsmtp\.mailfrom\s*=/i.test(properties)) {
      if (!/\bsmtp\.helo\s*=/i.test(properties)) unscopedSpf ??= match[2].toLowerCase();
      continue;
    }
    if (match && result[match[1].toLowerCase()] === null) {
      result[match[1].toLowerCase()] = match[2].toLowerCase();
    }
  }
  result.spf ??= unscopedSpf;
  return result;
}

function scanAttachments(attachments) {
  const reasons = [];
  let score = 0;
  for (const attachment of attachments) {
    const name = attachment.filename || "";
    if (DANGEROUS_EXT.test(name)) {
      score += SCORE_WEIGHTS.dangerousAttachment;
      reasons.push("dangerous attachment " + name.slice(0, METADATA_LIMITS.attachmentName));
    }
  }

  return { score: score, reasons: reasons };
}

async function firstAuthHeader(stream) {
  const reader = stream.getReader();
  const decoder = new TextDecoder(HEADER_WIRE_ENCODING);
  const maxRead = MIME_LIMITS.maxHeadersSize + HEADER_TERMINATOR_SIZE;
  let header = "";
  try {
    while (header.length < maxRead) {
      const { value, done } = await reader.read();
      if (done) break;
      header += decoder.decode(value.subarray(0, maxRead - header.length));
      const end = header.search(/\r?\n\r?\n/);
      if (end !== -1) {
        if (end > MIME_LIMITS.maxHeadersSize) throw new HeaderLimitError();
        const fields = header.slice(0, end).replace(/\r?\n[ \t]+/g, " ").split(/\r?\n/);
        const field = fields.find(line => /^authentication-results:/i.test(line));
        return field ? field.slice(field.indexOf(":") + 1).trim() : "";
      }
      if (header.length >= maxRead) throw new HeaderLimitError();
    }
    if (header.length > MIME_LIMITS.maxHeadersSize) throw new HeaderLimitError();
    return "";
  } finally {
    // A tee branch cancels only when both branches finish; do not await it
    // before consuming the delivery branch.
    void reader.cancel().catch(() => {});
    reader.releaseLock();
  }
}

function fitMetadata(meta) {
  const encoder = new TextEncoder();
  // Measure the entire JSON, including escaping and multibyte characters.
  while (encoder.encode(JSON.stringify(meta)).byteLength > MAX_KV_METADATA) {
    const field = METADATA_PREVIEW_FIELDS.reduce((a, b) => meta[a].length >= meta[b].length ? a : b);
    if (!meta[field].length) throw new Error("Quarantine metadata cannot fit KV");
    meta[field] = meta[field].slice(0, -1);
  }
  return meta;
}

async function quarantine(env, message, rawSource, score, reasons, verdict) {
  if (!env.QUARANTINE) throw new Error("Quarantine binding is missing");
  if (message.rawSize > MAX_KV_VALUE) throw new Error("Message exceeds KV value limit");
  const id = QUARANTINE_PREFIX + Date.now() + ":" + crypto.randomUUID();
  const meta = fitMetadata({
    from: String(message.from || "").slice(0, METADATA_LIMITS.address),
    to: String(message.to || "").slice(0, METADATA_LIMITS.address),
    subject: String(message.headers.get("subject") || "").slice(0, METADATA_LIMITS.subject),
    score: score,
    verdict: verdict,
    reasons: reasons.slice(0, METADATA_LIMITS.reasonCount).join("; ").slice(0, METADATA_LIMITS.reasons),
    size: message.rawSize,
    date: new Date().toISOString()
  });
  const body = rawSource instanceof ArrayBuffer ? rawSource : await new Response(rawSource).arrayBuffer();
  await env.QUARANTINE.put(id, body, { metadata: meta });
}

async function routeEmail(message, env, decision) {
  const reasons = [];
  let score = 0;

  const headers = message.headers;
  const [authRaw, raw] = message.raw.tee();
  let auth;
  try {
    auth = authResults(await firstAuthHeader(authRaw));
  } catch (error) {
    if (!(error instanceof HeaderLimitError)) throw error;
    decision.score = score;
    decision.reason = "scan-failed";
    await quarantine(env, message, raw, score, ["Header scan limit exceeded"], "scan-failed");
    decision.action = "quarantined";
    return;
  }

  if (auth.dmarc === "fail") { score += SCORE_WEIGHTS.dmarcFail; reasons.push("dmarc=fail"); }
  if (auth.spf === "fail") { score += SCORE_WEIGHTS.spfFail; reasons.push("spf=fail"); }
  if (auth.spf === "softfail") { score += SCORE_WEIGHTS.spfSoftfail; reasons.push("spf=softfail"); }
  if (auth.dkim === "fail") { score += SCORE_WEIGHTS.dkimFail; reasons.push("dkim=fail"); }

  const sender = addressParser(headers.get("from") || message.from, { flatten: true })[0];
  const fromDomain = domainOf(sender?.address);
  const toDomain = domainOf(message.to);
  const replyTo = addressParser(headers.get("reply-to") || "", { flatten: true });
  const subject = decodeWords(headers.get("subject") || "");
  const name = decodeWords(sender?.name || "");

  if (replyTo.some(mailbox => domainOf(mailbox.address) && domainOf(mailbox.address) !== fromDomain)) {
    score += SCORE_WEIGHTS.replyToMismatch; reasons.push("reply-to mismatch");
  }
  if (name && name.indexOf("@") !== -1 && domainOf(name) && domainOf(name) !== fromDomain) {
    score += SCORE_WEIGHTS.displayNameSpoof; reasons.push("display-name spoof");
  }

  const tld = fromDomain.split(".").pop();
  if (SUSPICIOUS_TLDS.has(tld)) { score += SCORE_WEIGHTS.suspiciousTld; reasons.push("suspicious TLD ." + tld); }

  if (!headers.get("message-id")) { score += SCORE_WEIGHTS.missingMessageId; reasons.push("no message-id"); }

  let rawBuf = null;
  let parsed = {};
  if (message.rawSize <= MAX_BODY_SCAN) {
    rawBuf = await new Response(raw).arrayBuffer();
    try {
      parsed = await PostalMime.parse(rawBuf, MIME_LIMITS);
    } catch (e) {
      reasons.push("MIME scan failed");
      decision.score = score;
      decision.reason = "scan-failed";
      await quarantine(env, message, rawBuf, score, reasons, "scan-failed");
      decision.action = "quarantined";
      return;
    }
    const s = scanAttachments(parsed.attachments || []);
    score += s.score;
    for (const r of s.reasons) reasons.push(r);
  } else {
    score += SCORE_WEIGHTS.unscannedBody; reasons.push("large message, body not scanned");
  }
  const content = contentSignals(subject, parsed, fromDomain, name);
  score += content.score;
  reasons.push(...content.signals);
  decision.signals = content.signals;

  const verdict = score >= SPAM_THRESHOLD ? "spam" : (score >= SUSPICIOUS_THRESHOLD ? "suspicious" : "clean");
  decision.score = score;
  decision.verdict = verdict;

  if (verdict === "spam") {
    decision.reason = "spam";
    await quarantine(env, message, rawBuf || raw, score, reasons, verdict);
    decision.action = "quarantined";
    return; // dropped, never forwarded
  }

  const target = verdict === "suspicious" ? SUSPICIOUS_INBOX : ROUTES[toDomain];
  if (!target) {
    decision.reason = "no-route";
    await quarantine(env, message, rawBuf || raw, score, reasons, "no-route");
    decision.action = "quarantined";
    return;
  }

  try {
    await message.forward(target);
    decision.action = "forwarded";
  } catch (e) {
    // destination not verified, size limit, etc.
    decision.reason = "forward-failed";
    await quarantine(env, message, rawBuf || raw, score, reasons, "forward-failed");
    decision.action = "quarantined";
  }
}

export default {
  async email(message, env, ctx) {
    const decision = {
      event: "email_decision",
      score: null,
      signals: [],
      verdict: "unclassified",
      action: "rejected",
      reason: null
    };
    try {
      await routeEmail(message, env, decision);
    } catch (e) {
      // Use an explicit SMTP action, without exposing internal errors.
      message.setReject(DELIVERY_REJECTION);
      throw e;
    } finally {
      // Log only bounded operational fields, never message content or errors.
      console.log(decision);
    }
  },

  async fetch(request, env) {
    const url = new URL(request.url);
    const header = request.headers.get("authorization") || "";
    const token = url.searchParams.get("token") || header.replace(/^Bearer\s+/i, "");
    if (!env.QUARANTINE_TOKEN || token !== env.QUARANTINE_TOKEN) {
      return new Response("Unauthorized", { status: HTTP_STATUS.unauthorized });
    }
    if (url.pathname === "/list") {
      const options = { prefix: QUARANTINE_PREFIX, limit: QUARANTINE_PAGE_SIZE };
      const cursor = url.searchParams.get("cursor");
      if (cursor) options.cursor = cursor;
      const list = await env.QUARANTINE.list(options);
      const messages = list.keys.map(function (k) {
        const m = k.metadata || {};
        return {
          id: k.name, date: m.date, from: m.from, to: m.to,
          subject: m.subject, score: m.score, verdict: m.verdict,
          reasons: m.reasons, size: m.size
        };
      });
      return Response.json({
        messages: messages,
        list_complete: list.list_complete,
        cursor: list.list_complete ? null : list.cursor
      });
    }
    if (url.pathname === "/raw") {
      const id = url.searchParams.get("id");
      if (!id) return new Response("missing id", { status: HTTP_STATUS.badRequest });
      const v = await env.QUARANTINE.get(id, "arrayBuffer");
      if (!v) return new Response("not found", { status: HTTP_STATUS.notFound });
      return new Response(v, { headers: { "content-type": "message/rfc822" } });
    }
    if (request.method === "DELETE") {
      const id = url.searchParams.get("id");
      if (!id) return new Response("missing id", { status: HTTP_STATUS.badRequest });
      await env.QUARANTINE.delete(id);
      return new Response("deleted");
    }
    return new Response("email-router ok\nGET /list?token=...&cursor=...\nGET /raw?id=...&token=...\nDELETE /?id=...&token=...");
  }
};
