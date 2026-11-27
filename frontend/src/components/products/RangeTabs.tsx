import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { RANGES, parseRange, type RangeKey } from "@/lib/ranges";

export function RangeTabs({
  value,
  onChange,
}: {
  value: RangeKey;
  onChange: (key: RangeKey) => void;
}) {
  return (
    <Tabs value={value} onValueChange={(v) => onChange(parseRange(v))}>
      <TabsList aria-label="Price history range">
        {RANGES.map((r) => (
          // The range only re-renders the chart elsewhere on the page; there is no
          // dedicated tabpanel, so don't point aria-controls at a missing id.
          <TabsTrigger key={r.key} value={r.key} aria-controls={undefined}>
            {r.label}
          </TabsTrigger>
        ))}
      </TabsList>
    </Tabs>
  );
}
