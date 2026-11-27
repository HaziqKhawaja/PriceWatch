import { useEffect } from "react";

const SUFFIX = "PriceWatch";

/** Sets `document.title` to "<title> · PriceWatch" while the calling page is mounted. */
export function useDocumentTitle(title: string | null | undefined) {
  useEffect(() => {
    if (!title) return;
    document.title = `${title} \u00b7 ${SUFFIX}`;
  }, [title]);
}
