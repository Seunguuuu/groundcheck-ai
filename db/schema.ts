import { sql } from "drizzle-orm";
import { integer, real, sqliteTable, text } from "drizzle-orm/sqlite-core";

export const verificationRuns = sqliteTable("verification_runs", {
  id: text("id").primaryKey(),
  question: text("question").notNull(),
  answer: text("answer").notNull(),
  status: text("status").notNull(),
  supportedCount: integer("supported_count").notNull().default(0),
  refutedCount: integer("refuted_count").notNull().default(0),
  neutralCount: integer("neutral_count").notNull().default(0),
  createdAt: text("created_at").notNull().default(sql`CURRENT_TIMESTAMP`),
});

export const claimReviews = sqliteTable("claim_reviews", {
  id: integer("id").primaryKey({ autoIncrement: true }),
  runId: text("run_id").notNull(),
  claimId: text("claim_id").notNull(),
  systemLabel: text("system_label").notNull(),
  humanLabel: text("human_label").notNull(),
  confidence: real("confidence").notNull(),
  comment: text("comment").notNull().default(""),
  createdAt: text("created_at").notNull().default(sql`CURRENT_TIMESTAMP`),
});
