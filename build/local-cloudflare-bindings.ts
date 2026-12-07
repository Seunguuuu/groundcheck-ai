/** Node-only development adapter. No Cloudflare storage or secrets are emulated. */
export const env = {
  get BACKEND_URL(): string {
    return process.env.BACKEND_URL?.trim() || 'http://127.0.0.1:8000';
  },
};
