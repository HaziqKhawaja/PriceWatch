import {
  useEffect,
  useId,
  useState,
  type KeyboardEvent,
  type MutableRefObject,
} from "react";
import { Globe } from "lucide-react";
import type { UseFormRegisterReturn } from "react-hook-form";
import { useSiteSuggestions, type SiteSuggestion } from "@/api/queries/discovery";
import { ProductImage } from "@/components/products/ProductImage";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
import { useDebouncedValue } from "@/lib/useDebouncedValue";
import { cn } from "@/lib/utils";
import { canSuggest } from "./discoveryState";

export const SUGGEST_DEBOUNCE_MS = 250;
export const NO_STORES_MESSAGE = "No matching stores. Paste the store's URL instead.";

interface Props {
  id: string;
  registration: UseFormRegisterReturn;
  /** Current text of the field (the form is the source of truth). */
  value: string;
  onPick: (suggestion: SiteSuggestion) => void;
  disabled?: boolean;
  placeholder?: string;
  invalid?: boolean;
  describedBy?: string;
  /** Set while the list is open so the dialog can leave Escape to the combobox. */
  escapeGuard?: MutableRefObject<boolean>;
}

/**
 * ARIA combobox over the company-name suggestions (FRONTEND_SPEC 7.3.1). Plain elements:
 * focus never leaves the input, so no popover focus trap is involved.
 */
export function SiteSuggestInput({
  id,
  registration,
  value,
  onPick,
  disabled,
  placeholder,
  invalid,
  describedBy,
  escapeGuard,
}: Props) {
  const listId = useId();
  const [open, setOpen] = useState(false);
  const [highlight, setHighlight] = useState(-1);
  const debounced = useDebouncedValue(value.trim(), SUGGEST_DEBOUNCE_MS);
  const eligible = canSuggest(value);
  const query = useSiteSuggestions(debounced, eligible && canSuggest(debounced));
  const suggestions = query.data?.suggestions ?? [];
  const visible = open && eligible && !query.isError;
  const active = highlight >= 0 && highlight < suggestions.length ? highlight : -1;
  const optionId = (i: number) => `${listId}-option-${i}`;

  useEffect(() => {
    if (escapeGuard) escapeGuard.current = visible;
    return () => {
      if (escapeGuard) escapeGuard.current = false;
    };
  }, [visible, escapeGuard]);

  const close = () => {
    setOpen(false);
    setHighlight(-1);
  };
  const pick = (s: SiteSuggestion) => {
    close();
    onPick(s);
  };

  const onKeyDown = (e: KeyboardEvent<HTMLInputElement>) => {
    switch (e.key) {
      case "ArrowDown":
      case "ArrowUp": {
        if (!eligible) return;
        e.preventDefault();
        if (!visible) {
          setOpen(true);
          return;
        }
        const n = suggestions.length;
        if (n === 0) return;
        const step = e.key === "ArrowDown" ? 1 : -1;
        setHighlight(active === -1 ? (step === 1 ? 0 : n - 1) : (active + step + n) % n);
        return;
      }
      case "Enter":
        if (visible && active !== -1) {
          e.preventDefault();
          pick(suggestions[active]);
        } else {
          close(); // let the form submit the typed text
        }
        return;
      case "Escape":
        if (visible) {
          e.preventDefault();
          e.stopPropagation();
          close();
        }
        return;
      case "Tab":
        close();
        return;
    }
  };

  return (
    <div className="relative flex-1">
      <Input
        id={id}
        autoComplete="off"
        placeholder={placeholder}
        disabled={disabled}
        aria-invalid={invalid ? true : undefined}
        aria-describedby={describedBy}
        role="combobox"
        aria-expanded={visible}
        aria-controls={listId}
        aria-autocomplete="list"
        aria-activedescendant={visible && active !== -1 ? optionId(active) : undefined}
        {...registration}
        onChange={(e) => {
          void registration.onChange(e);
          setOpen(true);
          setHighlight(-1);
        }}
        onBlur={(e) => {
          void registration.onBlur(e);
          close();
        }}
        onKeyDown={onKeyDown}
      />
      {visible && (
        <div
          className="absolute left-0 right-0 top-full z-50 mt-1 max-h-72 overflow-y-auto rounded-md border bg-popover text-popover-foreground shadow-md"
          data-testid="site-suggest-popover"
        >
          <ul
            id={listId}
            role="listbox"
            aria-label="Store suggestions"
            hidden={suggestions.length === 0}
          >
            {suggestions.map((s, i) => (
              <li
                key={s.domain}
                id={optionId(i)}
                role="option"
                aria-selected={i === active}
                onMouseDown={(e) => e.preventDefault()}
                onMouseEnter={() => setHighlight(i)}
                onClick={() => pick(s)}
                className={cn(
                  "flex cursor-pointer items-center gap-2 px-3 py-2 text-sm",
                  i === active && "bg-accent text-accent-foreground",
                )}
              >
                <ProductImage
                  src={s.logo_url}
                  alt=""
                  size="xs"
                  fit="contain"
                  placeholderIcon={Globe}
                />
                <span className="truncate font-medium">{s.name}</span>
                <span className="truncate text-muted-foreground">{s.domain}</span>
                {s.region && (
                  <Badge variant="outline" className="ml-auto shrink-0">
                    {s.region}
                  </Badge>
                )}
              </li>
            ))}
          </ul>
          {!query.data && (
            <p className="px-3 py-2 text-sm text-muted-foreground">Searching…</p>
          )}
          {query.data && suggestions.length === 0 && (
            <p className="px-3 py-2 text-sm text-muted-foreground">{NO_STORES_MESSAGE}</p>
          )}
          {query.data?.provider === "logodev" && suggestions.length > 0 && (
            <p className="border-t px-3 py-1.5 text-xs text-muted-foreground">
              <a
                href="https://logo.dev"
                target="_blank"
                rel="noopener noreferrer"
                className="underline"
                onMouseDown={(e) => e.preventDefault()}
              >
                Logos provided by Logo.dev
              </a>
            </p>
          )}
        </div>
      )}
    </div>
  );
}
