import { z } from "@/lib/zod";

/**
 * Deliberately loose: `something@something.something`. The server does the real
 * validation, so we only catch obvious typos and never reject unusual-but-valid
 * addresses (one-letter TLDs, plus-tags, IDN, ...).
 */
export const emailSchema = z
  .string()
  .min(1, "Enter your email")
  .regex(/^[^\s@]+@[^\s@]+\.[^\s@]+$/, "Enter a valid email address");
