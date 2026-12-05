"use client";
// English / বাংলা switch for the whole frontend. The choice is kept in this browser.
// <Translator> watches the page and swaps the console's own labels for Bangla (lib/bn.ts), keeping the
// English original so switching back restores it exactly. Backend text (reasons, evidence, AI output) is not in
// the dictionary, so it stays as written; technical terms are kept in English inside the Bangla strings.

import { useEffect, useSyncExternalStore } from "react";
import { toBangla } from "@/lib/bn";

export type Lang = "en" | "bn";
const KEY = "cb_lang";
const EVENT = "cb-lang-change";

function readLang(): Lang {
  try { return window.localStorage.getItem(KEY) === "bn" ? "bn" : "en"; } catch { return "en"; }
}
function subscribe(cb: () => void) {
  window.addEventListener(EVENT, cb);
  window.addEventListener("storage", cb);
  return () => { window.removeEventListener(EVENT, cb); window.removeEventListener("storage", cb); };
}

/** The current language; "en" on the server and until the browser's choice is read. */
export function useLang(): Lang {
  return useSyncExternalStore(subscribe, readLang, () => "en");
}

export function setLang(lang: Lang) {
  try { window.localStorage.setItem(KEY, lang); } catch { /* storage blocked: the switch still works for this page */ }
  window.dispatchEvent(new Event(EVENT));
}

/** The pill at the top of the page: EN | বাং. */
export function LanguageToggle({ className = "" }: { className?: string }) {
  const lang = useLang();
  return (
    <div role="group" aria-label="Language" className={`flex items-center rounded-full border border-white/10 bg-white/[0.04] p-0.5 text-[12px] ${className}`} data-no-translate>
      {([["en", "EN"], ["bn", "বাংলা"]] as const).map(([k, label]) => (
        <button key={k} type="button" aria-pressed={lang === k} onClick={() => setLang(k)}
          className={`min-h-8 rounded-full px-3 transition-colors ${lang === k ? "bg-brand font-medium text-[#022c1e]" : "text-muted-foreground hover:text-foreground"}`}>
          {label}
        </button>
      ))}
    </div>
  );
}

const ATTRS = ["placeholder", "aria-label", "title"] as const;
const SKIP = "script,style,textarea,code,pre,[data-no-translate]";

type Swap = { en: string; bn: string };

/** Mounted once in the root layout. Translates while Bangla is on and puts the English back when it is off. */
export function Translator() {
  const lang = useLang();
  useEffect(() => {
    document.documentElement.lang = lang === "bn" ? "bn" : "en";
    if (lang !== "bn") return;
    const texts = new Map<Text, Swap>();
    const attrs = new Map<Element, Map<string, Swap>>();

    const doText = (node: Text) => {
      const value = node.nodeValue ?? "";
      const known = texts.get(node);
      if (known && value === known.bn) return;
      const trimmed = value.trim();
      if (!trimmed || !/[A-Za-z]/.test(trimmed) || node.parentElement?.closest(SKIP)) return;
      const bn = toBangla(trimmed);
      if (bn === null) return;
      const out = value.replace(trimmed, bn);
      texts.set(node, { en: value, bn: out });
      node.nodeValue = out;
    };
    const doAttrs = (el: Element) => {
      if (el.closest(SKIP)) return;
      for (const a of ATTRS) {
        const value = el.getAttribute(a);
        if (!value) continue;
        const known = attrs.get(el)?.get(a);
        if (known && value === known.bn) continue;
        const bn = toBangla(value.trim());
        if (bn === null) continue;
        if (!attrs.has(el)) attrs.set(el, new Map());
        attrs.get(el)!.set(a, { en: value, bn });
        el.setAttribute(a, bn);
      }
    };
    const walk = (root: Node) => {
      if (root.nodeType === Node.TEXT_NODE) { doText(root as Text); return; }
      if (root.nodeType !== Node.ELEMENT_NODE) return;
      doAttrs(root as Element);
      const tw = document.createTreeWalker(root, NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT);
      let n: Node | null;
      while ((n = tw.nextNode())) {
        if (n.nodeType === Node.TEXT_NODE) doText(n as Text);
        else doAttrs(n as Element);
      }
    };

    walk(document.body);
    const observer = new MutationObserver((records) => {
      for (const r of records) {
        if (r.type === "characterData") doText(r.target as Text);
        else if (r.type === "attributes") doAttrs(r.target as Element);
        else r.addedNodes.forEach(walk);
      }
    });
    observer.observe(document.body, { subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: [...ATTRS] });

    return () => {
      observer.disconnect();
      // Put the English back wherever our Bangla is still showing (React may have replaced some nodes already).
      texts.forEach((s, node) => { if (node.isConnected && node.nodeValue === s.bn) node.nodeValue = s.en; });
      attrs.forEach((m, el) => m.forEach((s, a) => { if (el.isConnected && el.getAttribute(a) === s.bn) el.setAttribute(a, s.en); }));
    };
  }, [lang]);
  return null;
}
