export class ApiError extends Error { constructor(message,status){super(message);this.status=status;} }
const csrf=()=>decodeURIComponent(document.cookie.split('; ').find(x=>x.startsWith('factory_csrf='))?.split('=')[1]||'');
export async function api(path, options={}) {
  let response;
  try { response=await fetch('/api'+path,{...options,credentials:'same-origin',headers:{'Content-Type':'application/json','X-CSRF-Token':csrf(),...options.headers}}); }
  catch(e){if(e.name==='AbortError')throw e;throw new ApiError('Связь с сервером потеряна. Заказы продолжают выполняться.',0);}
  const data=await response.json().catch(()=>({}));
  if(!response.ok)throw new ApiError(data.detail||'Не удалось выполнить запрос.',response.status);
  return data;
}
export const post=(path,body)=>api(path,{method:'POST',body:JSON.stringify(body)});
export const newKey=()=>crypto.randomUUID();
// Persist a write before sending it. A lost response can be retried with the same key after reload.
export async function write(path,body){
  const stored=JSON.parse(localStorage.getItem('ceh.pending')||'null');
  if(stored && (stored.path!==path || JSON.stringify(stored.body)!==JSON.stringify(body)))throw new ApiError('Сначала восстановите ответ предыдущего действия.',409);
  localStorage.setItem('ceh.pending',JSON.stringify({path,body,at:Date.now()}));
  try{const result=await post(path,body);localStorage.removeItem('ceh.pending');return result;}
  catch(e){if(e.status>=400 && e.status<500 && ![401,403].includes(e.status))localStorage.removeItem('ceh.pending');throw e;}
}
export function pending(){try{return JSON.parse(localStorage.getItem('ceh.pending')||'null');}catch{return null;}}
