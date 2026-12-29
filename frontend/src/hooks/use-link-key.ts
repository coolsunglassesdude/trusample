"use client";

import { useCallback, useEffect, useState } from "react";

/**
 * The key behind "#" in an emailed link: undefined until the browser has read it, null if there is
 * none. It is removed from the address at once, so that it does not stay in the history.
 */
export function useLinkKey(): [string | null | undefined, () => void] {
  const [key, setKey] = useState<string | null>();

  useEffect(() => {
    function read() {
      const found = window.location.hash.slice(1);
      setKey((current) => found || (current ?? null));
      if (found) window.history.replaceState(window.history.state, "", window.location.pathname);
    }
    read();
    // A link that is pasted into a tab with the same page does not load it again.
    window.addEventListener("hashchange", read);
    return () => window.removeEventListener("hashchange", read);
  }, []);

  return [key, useCallback(() => setKey(null), [])];
}
