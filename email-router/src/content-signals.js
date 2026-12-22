import { Parser } from "htmlparser2";
import { getDomain, parse } from "tldts";

// Add each semantic signal once, regardless of subject/MIME repetitions.
const CONTENT_WEIGHTS = {
  credential_request: 20, // Requests for credentials, identity or payment confirmation.
  delivery_action: 15, // Requests to reschedule a delivery via a link.
  account_threat: 10, // Threats of restricted access or parcel return.
  external_action_link: 10, // An action URL outside the sender's registered domain.
  brand_impersonation: 25, // Neither sender nor action uses a domain claimed by the display name.
  other_phishing: 20, // Existing English scam phrases outside the main categories.
  many_link_hosts: 10 // Excessive distinct HTTP(S) hosts in message links.
};
const MAX_DISTINCT_LINK_HOSTS = 15; // Preserve the existing many-host threshold.
const WEB_PROTOCOLS = new Set(["http:", "https:"]); // Only navigable web URLs affect scores.
const IGNORED_TAGS = new Set(["script", "style", "head", "template"]); // Exclude non-prose HTML.
const BLOCK_TAGS = new Set(["p", "div", "br", "td", "li"]); // Preserve visible word boundaries.
const ACTION_LABELS = /^(?:confirmar mis datos|confirmar identidad|confirm identity|reset password|подтвердить данные)$/u; // Short credential CTA labels.
const INVISIBLE_CHARACTERS = /[\u200b-\u200f\u2060\ufeff]/g; // Ignore zero-width spelling obfuscation.
const TEXT_URLS = /https?:\/\/[^\s"'<>)]+/gi; // Extract HTTP(S) URLs from the plain-text alternative.
const PARAGRAPH_BREAK = /\r?\n[ \t]*\r?\n/; // Keep action context separate from legal/footer paragraphs.
const LINE_BREAK = /\r?\n/; // Use only the nearest caption for a bare plain-text URL.
const PAYMENT_REQUEST = /(?:pay (?:the |your )?(?:delivery fee|shipping fee|outstanding balance)|make (?:a |the )?payment|(?:realice|realizar) (?:un |el )?pago|pague (?:los |el )?(?:gastos|importe)|pagar (?:los |el )?(?:gastos|importe)|оплатите (?:доставку|комиссию|задолженность)|совершите платеж)/u; // Explicit financial action requests in EN/ES/RU.
// Recognize credential requests after case, accent and whitespace normalization.
const CREDENTIAL_REQUEST = /(?:verify your account|confirm your (?:identity|account)|reset your password|update your payment|confirm(?:e|ar|a) (?:sus |tus )?(?:datos(?: de acceso)?|identidad)|actuali[cz](?:ar|e|a) (?:sus |tus )?datos|подтверд\S* (?:данные|личность|учетную запись)|обнов\S* (?:данные|платеж)|сброс\S* парол)/u;
// Recognize delivery changes without depending on the impersonated brand.
const DELIVERY_ACTION = /(?:reschedule (?:your |the )?delivery|reprogram\S* (?:la |su |tu |mi )?entrega|измен\S* (?:дату |адрес )?доставк|перенес\S* доставк)/u;
// Recognize consequences used to pressure the recipient into acting.
const ACCOUNT_THREAT = /(?:account (?:will be|has been) suspended|(?:avoid|prevent) (?:account suspension|(?:its |the )?return)|evitar (?:la suspension|su devolucion)|(?:acceso|cuenta)\s+(?:quedara|sera)\s+(?:restringid|bloquead)|(?:аккаунт|учетная запись|доступ|счет)\S* (?:будет |будут )?(?:заблокир|огранич)|(?:избежать|предотвратить) возврат)/u;
// Match threatened returns, not general return policies or completed returns.
const PARCEL_RETURN = [
  /(?:evitar (?:la devolucion|que (?:se le |(?:su |el )?(?:paquete|envio) )?sea devuelt[oa])|(?:paquete|envio) sera devuelto|ultima oportunidad antes de (?:la )?devolucion)\b/u,
  /\b(?:(?:parcel|package|shipment) will be (?:returned|sent back)|(?:avoid|prevent) (?:your |the )?(?:parcel|package|shipment) (?:from )?being returned|last chance before (?:it is )?returned to (?:the )?sender|will be returned to (?:the )?sender)\b/u,
  /(?:посылк[ау] (?:будет возвращена|вернут|отправят обратно)|отправление (?:будет возвращено|вернут|отправят обратно)|(?:вернем|вернут) (?:вашу )?посылку отправителю|последнии шанс до возврата отправителю)(?!\p{L})/u
];
const OTHER_PHISH_WORDS = [ // Retain existing English scam detection as one category.
  "unusual sign-in", "unusual activity", "password will expire", "wire transfer",
  "gift card", "bitcoin", "crypto wallet", "you have won", "claim your prize",
  "act now", "urgent action", "final notice", "invoice attached", "payment failed",
  "click here to verify", "confirm your wallet", "seed phrase", "earn money fast",
  "work from home", "limited time offer"
];

function normalized(text) {
  return text.toLowerCase().normalize("NFKD").replace(/\p{M}/gu, "")
    .replace(INVISIBLE_CHARACTERS, "").replace(/\s+/gu, " ").trim();
}

function actionKind(text) {
  const value = normalized(text);
  if (CREDENTIAL_REQUEST.test(value) || PAYMENT_REQUEST.test(value) || ACTION_LABELS.test(value)) {
    return "credential_request";
  }
  if (DELIVERY_ACTION.test(value)) return "delivery_action";
  return null;
}

function htmlContent(html) {
  const text = [];
  const links = [];
  let ignoredDepth = 0;
  let anchor = null;
  function space() {
    text.push(" ");
    if (anchor) anchor.text += " ";
  }
  const parser = new Parser({
    onopentag(name, attrs) {
      if (ignoredDepth || IGNORED_TAGS.has(name)) {
        ignoredDepth++;
        return;
      }
      if (name === "a") {
        if (anchor) links.push(anchor);
        anchor = { href: attrs.href || "", text: "" };
      }
      if (BLOCK_TAGS.has(name)) space();
    },
    ontext(value) {
      if (ignoredDepth) return;
      text.push(value);
      if (anchor) anchor.text += value;
    },
    onclosetag(name) {
      if (ignoredDepth) { ignoredDepth--; return; }
      if (name === "a" && anchor) { links.push(anchor); anchor = null; }
      if (BLOCK_TAGS.has(name)) space();
    }
  }, { decodeEntities: true });
  parser.end(html);
  if (anchor) links.push(anchor);
  return { text: text.join(""), links };
}

function linkDomain(value) {
  try {
    const url = new URL(value);
    if (!WEB_PROTOCOLS.has(url.protocol)) return null;
    return getDomain(url.hostname, { allowPrivateDomains: true }) || url.hostname.toLowerCase();
  } catch { return null; }
}

function brandMismatch(name, body, senderDomain, actionDomains) {
  const brand = normalized(name).replace(/[\s-]/g, "");
  if (!senderDomain || !/^[\p{L}\p{N}]+$/u.test(brand)) return false;
  const claims = new Set();
  // Use visible domains and addresses. URL paths and query strings are not identities.
  const prose = body.replace(TEXT_URLS, url => linkDomain(url) || "");
  for (const match of prose.matchAll(/[\p{L}\p{N}.-]+/gu)) {
    const token = match[0];
    if (!token.includes(".") || token.length > 254 || prose[match.index + token.length] === "@") continue;
    const site = parse(token, { allowPrivateDomains: true });
    if (site.domain && (site.isIcann || site.isPrivate) &&
        normalized(site.domainWithoutSuffix).replace(/-/g, "") === brand) {
      claims.add(site.domain);
    }
  }
  return claims.size > 0 && !claims.has(senderDomain) &&
    actionDomains.some(domain => !claims.has(domain));
}

export function contentSignals(subject, parsed, fromDomain, name) {
  const html = htmlContent(parsed.html || "");
  // A plain alternative may omit the URL; keep text from both alternatives,
  // but classify each category once. HTML attributes and CSS are not prose.
  const body = (parsed.text || "") + "\n" + html.text;
  const text = normalized(subject + "\n" + body);
  const signals = [];
  let score = 0;
  const credential = CREDENTIAL_REQUEST.test(text) || PAYMENT_REQUEST.test(text);
  const delivery = !credential && DELIVERY_ACTION.test(text);
  if (credential) signals.push("credential_request");
  if (delivery) signals.push("delivery_action");
  if (ACCOUNT_THREAT.test(text) || PARCEL_RETURN.some(pattern => pattern.test(text))) {
    signals.push("account_threat");
  }
  if (OTHER_PHISH_WORDS.some(word => text.includes(word))) {
    signals.push("other_phishing");
  }

  const senderDomain = getDomain(fromDomain, { allowPrivateDomains: true }) || fromDomain;
  const plainLinks = (parsed.text || "").split(PARAGRAPH_BREAK).flatMap(paragraph =>
    [...paragraph.matchAll(TEXT_URLS)].map(match => {
      const start = paragraph.lastIndexOf("\n", match.index) + 1;
      const end = paragraph.indexOf("\n", match.index);
      const line = paragraph.slice(start, end === -1 ? paragraph.length : end);
      // A bare URL can inherit its nearest preceding caption, but never
      // borrow an earlier action across an intervening footer label.
      const caption = paragraph.slice(0, start).trimEnd().split(LINE_BREAK).pop() || "";
      return { href: match[0], text: line.trim() === match[0] ? caption : line };
    }));
  const links = html.links.concat(plainLinks);
  // Only an action link contributes to this weak signal. Ignore logos,
  // ordinary footer links and anchors. Never fetch attacker-controlled URLs.
  if (credential || delivery) {
    const actions = links.filter(link => actionKind(link.text)).map(link => linkDomain(link.href)).filter(Boolean);
    if (actions.some(domain => domain !== senderDomain)) signals.push("external_action_link");
    if (name && actions.length && brandMismatch(name, body, senderDomain, actions)) {
      signals.push("brand_impersonation");
    }
  }
  const hosts = new Set();
  for (const link of links) {
    try {
      const url = new URL(link.href);
      if (WEB_PROTOCOLS.has(url.protocol)) hosts.add(url.hostname.toLowerCase());
    } catch { /* Relative anchors are not external hosts. */ }
  }
  if (hosts.size > MAX_DISTINCT_LINK_HOSTS) signals.push("many_link_hosts");
  for (const signal of signals) score += CONTENT_WEIGHTS[signal];
  return { score, signals };
}
