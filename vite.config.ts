import vinext from "vinext";
import { defineConfig, loadEnv } from "vite";
import { sites } from "./build/sites-vite-plugin";
import { fileURLToPath } from 'node:url';
import { readFile } from 'node:fs/promises';

const SITE_CREATOR_PLACEHOLDER_DATABASE_ID =
  "00000000-0000-4000-8000-000000000000";

async function loadHostingBindings(): Promise<{d1?: string; r2?: string}> {
  const config = new URL('./.openai/hosting.json', import.meta.url);
  let raw: string;
  try {
    raw = await readFile(config, 'utf8');
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code === 'ENOENT') return {};
    throw error;
  }
  const { d1, r2 } = JSON.parse(raw);
  return { d1, r2 };
}

// macOS Seatbelt blocks FSEvents, so Codex previews need polling for HMR.
const isCodexSeatbeltSandbox = process.env.CODEX_SANDBOX === "seatbelt";

export default defineConfig(async ({ mode }) => {
  const applicationEnv = loadEnv(mode, process.cwd(), "");
  if (process.env.GROUNDCHECK_LOCAL_NODE === '1') {
    // Only the local launcher opts in. Default builds retain real Worker bindings.
    process.env.BACKEND_URL = applicationEnv.BACKEND_URL || process.env.BACKEND_URL || 'http://127.0.0.1:8000';
    return {
      resolve: {alias: {'cloudflare:workers': fileURLToPath(new URL('./build/local-cloudflare-bindings.ts', import.meta.url))}},
      plugins: [vinext()],
      server: {host:'127.0.0.1',port:3000,strictPort:true},
    };
  }
  const { d1, r2 } = await loadHostingBindings();
  const localBindingConfig = {
    main: "./worker/index.ts",
    compatibility_flags: ["nodejs_compat"],
    vars: {
      BACKEND_URL:
        applicationEnv.BACKEND_URL || "http://127.0.0.1:8000",
    },
    d1_databases: d1
      ? [
          {
            binding: d1,
            database_name: "site-creator-d1",
            database_id: SITE_CREATOR_PLACEHOLDER_DATABASE_ID,
          },
        ]
      : [],
    r2_buckets: r2
      ? [
          {
            binding: r2,
            bucket_name: "site-creator-r2",
          },
        ]
      : [],
  };

  // Keep Wrangler and Miniflare state project-local. These are non-secret tool
  // settings; application environment belongs in ignored `.env*` files.
  process.env.WRANGLER_WRITE_LOGS ??= "false";
  process.env.WRANGLER_LOG_PATH ??= ".wrangler/logs";
  process.env.MINIFLARE_REGISTRY_PATH ??= ".wrangler/registry";

  // Wrangler snapshots its log path while the Cloudflare plugin is imported.
  const { cloudflare } = await import("@cloudflare/vite-plugin");

  return {
    server: isCodexSeatbeltSandbox
      ? { watch: { useFsEvents: false, usePolling: true } }
      : undefined,
    plugins: [
      vinext(),
      sites(),
      cloudflare({
        viteEnvironment: { name: "rsc", childEnvironments: ["ssr"] },
        config: localBindingConfig,
      }),
    ],
  };
});
