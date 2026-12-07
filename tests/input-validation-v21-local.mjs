// Malformed local requests must stop before any external/paid call.
const base='http://127.0.0.1:3000/api/verify';
const inputs=['not-json',JSON.stringify({question:123}),JSON.stringify({question:' '}),
  JSON.stringify({question:'가'.repeat(2001)})];
for(const body of inputs){const r=await fetch(base,{method:'POST',headers:{'content-type':'application/json'},body});
  if(![400,413].includes(r.status))throw new Error('Validation failed before backend: '+r.status);
  console.log(JSON.stringify({localStatus:r.status,externalPaidCalls:0}));}
