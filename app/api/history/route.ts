import { recordsResponse } from "../../lib/records";
export function GET(request: Request) { return recordsResponse(request, "history"); }
