export interface EterniaPageContext {
  pageId?: string;
  pageTitle?: string;
  feature?: string;
  section?: string;
  availableActions?: string[];
}

export interface EterniaWidgetState {
  compact: boolean;
  width: number;
  height: number;
}

let currentContext: EterniaPageContext | null = null;
const listeners = new Set<(context: EterniaPageContext | null) => void>();

function publishContext(context: EterniaPageContext | null): void {
  currentContext = context;
  listeners.forEach((listener) => listener(context ? { ...context } : null));
}

function cleanText(value: unknown, maxLength: number): string | undefined {
  if (typeof value !== "string") return undefined;
  const cleaned = value
    .replace(/[\u0000-\u001f\u007f]/g, "")
    .trim()
    .slice(0, maxLength);
  return cleaned || undefined;
}

function normalizeContext(value: unknown): EterniaPageContext | null {
  if (!value || typeof value !== "object" || Array.isArray(value)) return null;

  const data = value as Record<string, unknown>;
  const availableActions = Array.isArray(data.availableActions)
    ? data.availableActions
        .slice(0, 32)
        .filter((item): item is string => typeof item === "string")
        .map((item) => cleanText(item, 80))
        .filter((item): item is string => Boolean(item))
        .slice(0, 8)
    : undefined;
  const context: EterniaPageContext = {
    pageId: cleanText(data.pageId, 100),
    pageTitle: cleanText(data.pageTitle, 150),
    feature: cleanText(data.feature, 150),
    section: cleanText(data.section, 100),
    availableActions,
  };

  return Object.values(context).some((item) =>
    Array.isArray(item) ? item.length > 0 : Boolean(item),
  ) ? context : null;
}

export function getEterniaPageContext(): EterniaPageContext | null {
  return currentContext ? { ...currentContext } : null;
}

export function subscribeEterniaPageContext(
  listener: (context: EterniaPageContext | null) => void,
): () => void {
  listeners.add(listener);
  listener(getEterniaPageContext());
  return () => listeners.delete(listener);
}

function getTrustedParentOrigin(): string | null {
  const configuredOrigin = import.meta.env.VITE_ETERNIA_ORIGIN;
  if (!configuredOrigin || configuredOrigin === "*") return null;

  try {
    const url = new URL(configuredOrigin);
    if (
      !["http:", "https:"].includes(url.protocol) ||
      url.username ||
      url.password ||
      url.pathname !== "/" ||
      url.search ||
      url.hash
    ) {
      return null;
    }
    return url.origin;
  } catch {
    return null;
  }
}

export function notifyEterniaWidgetState(
  state: EterniaWidgetState,
): void {
  if (typeof window === "undefined" || window.parent === window) return;

  const targetOrigin = getTrustedParentOrigin();
  if (
    !targetOrigin ||
    !Number.isFinite(state.width) ||
    !Number.isFinite(state.height) ||
    state.width <= 0 ||
    state.height <= 0
  ) {
    return;
  }

  window.parent.postMessage(
    {
      type: "SAARA_WIDGET_STATE",
      payload: {
        compact: state.compact,
        width: Math.ceil(state.width),
        height: Math.ceil(state.height),
      },
    },
    targetOrigin,
  );
}

export function initializeEterniaPageContext(): () => void {
  if (typeof window === "undefined" || window.parent === window) {
    return () => {};
  }

  const expectedOrigin = getTrustedParentOrigin();
  if (!expectedOrigin) {
    console.warn(
      "Saara: VITE_ETERNIA_ORIGIN is missing or invalid; parent messaging is disabled.",
    );
    return () => {};
  }

  const handleMessage = (event: MessageEvent<unknown>) => {
    if (event.source !== window.parent || event.origin !== expectedOrigin) return;
    if (!event.data || typeof event.data !== "object") return;

    const message = event.data as Record<string, unknown>;
    if (message.type === "ETERNIA_PAGE_CONTEXT") {
      publishContext(normalizeContext(message.payload));
    } else if (message.type === "ETERNIA_PAGE_CONTEXT_CLEAR") {
      publishContext(null);
    }
  };

  window.addEventListener("message", handleMessage);

  // Tell the Eternia parent that Saara is ready to receive page context.
  window.parent.postMessage({ type: "SAARA_READY" }, expectedOrigin);

  return () => {
    window.removeEventListener("message", handleMessage);
    publishContext(null);
  };
}
