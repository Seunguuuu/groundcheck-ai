import {env} from 'cloudflare:workers';
import {inspectJobProxy} from '../../../lib/verificationJobProxy';
import {verificationResponse, type BackendVerifyResponse} from '../../../lib/verification';

export async function GET(_request: Request, context: {params: Promise<{id: string}>}) {
  const {id} = await context.params;
  return inspectJobProxy(id, {backendUrl: env.BACKEND_URL?.trim() || process.env.BACKEND_URL?.trim(),
    mapResult: async (value, name, startedAt) => verificationResponse(value as BackendVerifyResponse, name, startedAt).json()});
}
