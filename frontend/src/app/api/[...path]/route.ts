import {NextRequest} from 'next/server';
import {createHmac} from 'node:crypto';
export const dynamic = 'force-dynamic';
// Only the B3 spreadsheet upload may exceed the default limit (2 MB file in base64).
const DEFAULT_LIMIT=65536;const UPLOAD_LIMIT=3*1024*1024;
async function boundedBody(request:NextRequest,limit:number):Promise<string|undefined> {
  if (!request.body) return undefined;
  const reader=request.body.getReader();const chunks:Uint8Array[]=[];let size=0;
  while(true){const {done,value}=await reader.read();if(done)break;size+=value.byteLength;if(size>limit){await reader.cancel();throw new Error('BODY_TOO_LARGE');}chunks.push(value);}
  const bytes=new Uint8Array(size);let offset=0;for(const chunk of chunks){bytes.set(chunk,offset);offset+=chunk.byteLength;}
  return new TextDecoder().decode(bytes);
}
async function proxy(request:NextRequest,{params}:{params:Promise<{path:string[]}>}) {
  const {path} = await params;
  if (path[0] !== 'v1') return new Response('Não encontrado',{status:404});
  // Require same-origin browser mutations; no browser-readable backend credentials.
  if (!['GET','HEAD'].includes(request.method)) {
    const origin = request.headers.get('origin');
    const expectedOrigin = process.env.APP_ORIGIN ?? `${request.nextUrl.protocol}//${request.headers.get('host')}`;
    if (origin !== expectedOrigin) return new Response('Origem inválida',{status:403});
  }
  const limit=request.method==='POST'&&path.join('/')==='v1/ledger/import'?UPLOAD_LIMIT:DEFAULT_LIMIT;
  try {
    const address=(request.headers.get('x-forwarded-for')??'local').split(',')[0].trim().slice(0,200);
    const secret=process.env.PROXY_SHARED_SECRET??'';
    const signature=secret?createHmac('sha256',secret).update(address).digest('hex'):'';
    const response = await fetch(`${process.env.API_INTERNAL_URL ?? 'http://127.0.0.1:8000'}/api/${path.map(encodeURIComponent).join('/')}${request.nextUrl.search}`,{
      method:request.method, headers:{'Content-Type':'application/json',authorization:request.headers.get('authorization') ?? '', 'x-client-address':address,'x-client-signature':signature},
      body:['GET','HEAD'].includes(request.method)?undefined:await boundedBody(request,limit),cache:'no-store',signal:AbortSignal.timeout(120000)
    });
    return new Response(response.status === 204 ? null : await response.text(),{status:response.status,headers:{'Content-Type':'application/json','Cache-Control':'no-store',...(response.headers.has('retry-after')?{'Retry-After':response.headers.get('retry-after')!}:{})}});
  } catch(error) {if(error instanceof Error&&error.message==='BODY_TOO_LARGE')return Response.json({detail:limit===UPLOAD_LIMIT?'Arquivo maior que 2 MB. Exporte um período menor.':'Requisição excede 64 KB.'},{status:413});return Response.json({detail:'API indisponível. Verifique o serviço na administração.'},{status:502});}
}
export {proxy as GET,proxy as POST,proxy as PATCH,proxy as DELETE};
