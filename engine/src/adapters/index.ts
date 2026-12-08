import type { Field } from "../fields";
import { isVisible } from "../dom";

export interface Adapter {
  id: string;
  /** Sayfa bu ATS'ye mi ait (adres, canonical/og:url ya da DOM işaretleri). */
  match(hosts: string[], doc: Document): boolean;
  /** Formun kapsamı (ör. Easy Apply modalı). null -> genel seçim. */
  scope?(doc: Document): Element | null;
  /** Alan anahtarı (profil alanı adı); null -> genel eşleme; "-" -> bilerek eşleme yok. */
  keyFor?(f: Field): string | null;
  /** İleri butonuyla kendiliğinden ilerlenebilir mi. */
  autoAdvance?(opts: { easy_apply: boolean }): boolean;
  easyApply?: boolean;
}

const hostIs = (hosts: string[], ...suffixes: string[]) => hosts.some((h) => suffixes.some((s) => h === s || h.endsWith("." + s)));
const byName = (map: Record<string, string>) => (f: Field): string | null => {
  for (const k of [f.name, f.id]) if (k && map[k]) return map[k];
  return null;
};

export const greenhouse: Adapter = {
  id: "greenhouse",
  match: (h, d) => hostIs(h, "greenhouse.io") || !!d.querySelector("#application_form, form#application-form, #grnhse_app, [data-provides=greenhouse]")
    || !!d.querySelector('input[name="job_application[first_name]"]'),
  keyFor: byName({
    first_name: "first_name", last_name: "last_name", email: "email", phone: "phone",
    preferred_name: "preferred_name",
    "job_application[first_name]": "first_name", "job_application[last_name]": "last_name",
    "job_application[email]": "email", "job_application[phone]": "phone",
    "job_application[location]": "location", candidate_location: "location", "auto_complete_input": "location",
  }),
};

export const lever: Adapter = {
  id: "lever",
  match: (h, d) => hostIs(h, "lever.co") || !!d.querySelector('input[name="urls[LinkedIn]"], input[name="urls[GitHub]"], .application-page form input[name="name"]'),
  keyFor: byName({
    name: "full_name", email: "email", phone: "phone", org: "current_company", location: "location",
    "urls[LinkedIn]": "linkedin", "urls[GitHub]": "github", "urls[Portfolio]": "portfolio",
    "urls[Twitter]": "-", "urls[Other]": "-", comments: "cover_letter",
  }),
};

export const ashby: Adapter = {
  id: "ashby",
  match: (h, d) => hostIs(h, "ashbyhq.com") || !!d.querySelector('[name^="_systemfield_"], [id^="_systemfield_"]'),
  keyFor: (f) => {
    const n = f.name || f.id;
    const m: Record<string, string> = {
      _systemfield_name: "full_name", _systemfield_email: "email", _systemfield_phone: "phone",
      _systemfield_location: "location", _systemfield_linkedin: "linkedin", _systemfield_github: "github",
      _systemfield_website: "portfolio", _systemfield_cover_letter: "cover_letter",
    };
    return m[n] || null;
  },
};

export const workable: Adapter = {
  id: "workable",
  match: (h, d) => hostIs(h, "workable.com") || !!d.querySelector('[data-ui="application-form"], form[data-ui]')
    || !!d.querySelector('input[name="firstname"][data-ui], input[data-ui="firstname"]'),
  keyFor: byName({
    firstname: "first_name", lastname: "last_name", email: "email", phone: "phone", address: "address",
    headline: "headline", summary: "about", cover_letter: "cover_letter",
  }),
};

export const smartrecruiters: Adapter = {
  id: "smartrecruiters",
  match: (h, d) => hostIs(h, "smartrecruiters.com") || !!d.querySelector("oc-oneclick-form, [data-test=oneclick-form], sr-oneclick, #st-apply"),
  keyFor: byName({
    firstName: "first_name", "first-name-input": "first_name", lastName: "last_name", "last-name-input": "last_name",
    email: "email", "email-input": "email", confirmEmail: "email", "confirm-email-input": "email",
    phoneNumber: "phone", "phone-number-input": "phone", location: "location", "linkedin-input": "linkedin",
    "website-input": "portfolio", "hiring-manager-message-input": "cover_letter",
  }),
};

export const workday: Adapter = {
  id: "workday",
  match: (h, d) => hostIs(h, "myworkdayjobs.com", "workday.com", "myworkdaysite.com") || !!d.querySelector('[data-automation-id="applyFlowPage"], [data-automation-id="bottom-navigation-next-button"], [data-automation-id^="legalNameSection"]'),
  keyFor: (f) => {
    const a = f.el.getAttribute("data-automation-id") || f.el.closest("[data-automation-id]")?.getAttribute("data-automation-id") || f.id || "";
    const m: [RegExp, string][] = [
      [/legalNameSection_firstName|firstName/i, "first_name"], [/legalNameSection_middleName/i, "middle_name"],
      [/legalNameSection_lastName|lastName/i, "last_name"], [/^email|emailAddress/i, "email"],
      [/phone-number|phoneNumber/i, "phone"], [/addressSection_city/i, "city"],
      [/addressSection_postalCode|postalCode/i, "postal_code"], [/addressSection_addressLine1/i, "address"],
      [/linkedin/i, "linkedin"],
    ];
    for (const [rx, k] of m) if (rx.test(a)) return k;
    return null;
  },
  autoAdvance: () => true,
};

export const kariyernet: Adapter = {
  id: "kariyernet",
  match: (h, d) => hostIs(h, "kariyer.net") || !!d.querySelector("[data-kariyernet-apply], .kn-apply-form"),
};

export const youthall: Adapter = {
  id: "youthall",
  match: (h, d) => hostIs(h, "youthall.com") || !!d.querySelector("[data-youthall-apply], .yh-apply-form"),
};

const LI_SCOPES = [
  ".jobs-easy-apply-modal", '[data-test-modal-id="easy-apply-modal"]', ".jobs-easy-apply-content",
  // mobil web (m. ya da duyarlı düzen): tam sayfa başvuru kapsayıcısı
  // mobil web: aynı sınıf adlarıyla tam sayfa form (doğrulanmadı); yoksa genel kapsam seçimi devreye girer
  "form.jobs-easy-apply-form",
];

export const linkedin: Adapter = {
  id: "linkedin",
  easyApply: true,
  match: (h, d) => hostIs(h, "linkedin.com") || !!d.querySelector(LI_SCOPES.join(",")),
  scope: (doc) => {
    for (const sel of LI_SCOPES) {
      const all = Array.from(doc.querySelectorAll(sel)).filter((e) => isVisible(e) && e.querySelector("input,select,textarea,button"));
      if (all.length) return all[all.length - 1];
    }
    const dlg = Array.from(doc.querySelectorAll("[role=dialog]")).filter((d) => isVisible(d) && /easy apply|kolay basvuru|kolay başvuru/i.test(d.textContent || ""));
    return dlg[dlg.length - 1] || null;
  },
  keyFor: (f) => {
    const id = f.id || "";
    if (/phoneNumber-country/i.test(id)) return "phone_country";
    if (/phoneNumber-nationalNumber/i.test(id)) return "phone";
    if (/email/i.test(id) && f.type === "select") return "email";
    return null;
  },
  autoAdvance: (o) => o.easy_apply,
};

export const ADAPTERS: Adapter[] = [linkedin, lever, greenhouse, ashby, workable, smartrecruiters, workday, kariyernet, youthall];

export function hostsOf(doc: Document, href: string): string[] {
  const out: string[] = [];
  const add = (u: string | null | undefined) => { try { if (u) out.push(new URL(u, href).hostname.toLowerCase()); } catch { /* geçersiz */ } };
  add(href);
  add(doc.querySelector('link[rel="canonical"]')?.getAttribute("href"));
  add(doc.querySelector('meta[property="og:url"]')?.getAttribute("content"));
  return Array.from(new Set(out));
}

export function detectAdapter(doc: Document, href: string): Adapter | null {
  const hosts = hostsOf(doc, href);
  for (const a of ADAPTERS) if (a.match(hosts, doc)) return a;
  return null;
}
