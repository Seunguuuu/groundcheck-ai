import {env} from 'cloudflare:workers';
import {reviewContextResponse} from '../../lib/reviewContext';

export function GET(){return reviewContextResponse(env.BACKEND_URL?.trim()||process.env.BACKEND_URL?.trim());}
