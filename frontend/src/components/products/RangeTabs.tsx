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
          <TabsTrigger key={r.key} value={r.key}>
            {r.label}
          </TabsTrigger>
        ))}
      </TabsList>
    </Tabs>
  );
}
