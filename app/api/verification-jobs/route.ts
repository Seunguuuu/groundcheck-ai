import {env} from 'cloudflare:workers';
import {submitJobProxy} from '../../lib/verificationJobProxy';
import {verificationResponse, type BackendVerifyResponse} from '../../lib/verification';

export function POST(request: Request) {
  return submitJobProxy(request, {backendUrl: env.BACKEND_URL?.trim() || process.env.BACKEND_URL?.trim(),
    mapResult: async (value, name, startedAt) => verificationResponse(value as BackendVerifyResponse, name, startedAt).json()});
}
