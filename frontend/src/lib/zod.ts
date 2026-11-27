// The app's single entry point to zod. Import `z` from "@/lib/zod", never "zod"
// directly (enforced by ESLint).
//
// zod v4 probes for eval support with `Function("")` the first time a schema
// parses. Our CSP forbids eval, so the probe is blocked and logged as a CSP
// violation on every page. jitless mode skips the probe (and the JIT it guards).
import { z } from "zod";

z.config({ jitless: true });

export { z };
