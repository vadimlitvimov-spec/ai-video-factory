// Optional account branding for manual orders (owner 2026-10-11).
import {api} from '/assets/api.js';
import {esc} from '/assets/ui.js';

export async function loadAccounts(form,stillCurrent=()=>true){
 const field=form.querySelector('[data-network-account]');
 if(!field)return;
 const controller=new AbortController(),timeout=setTimeout(()=>controller.abort(),10000);
 try{
  const data=await api('/network/accounts',{signal:controller.signal});
  if(!stillCurrent()||!form.isConnected)return;
  const accounts=(Array.isArray(data)?data:data.accounts||[]).filter(a=>/^[a-z0-9][a-z0-9-]{1,31}$/.test(a.id));
  const select=form.elements.account;
  select.innerHTML='<option value="">без аккаунта — как раньше</option>'+accounts.map(a=>`<option value="${esc(a.id)}">${esc(a.nick?'@'+a.nick:a.title||a.id)}${a.title&&a.nick?' · '+esc(a.title):''}</option>`).join('');
  field.hidden=!accounts.length;
 }catch{
  // Keep legacy orders available when the network service is unavailable.
  if(form.isConnected)field.hidden=true;
 }finally{clearTimeout(timeout);}
}
