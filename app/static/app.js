"use strict";
const $ = id => document.getElementById(id);
let token = sessionStorage.getItem("supportdesk-session"), user = null, page = 1, selected = null, total = 0;
const transitions = {open:["in_progress"],in_progress:["open","resolved"],resolved:["in_progress","closed"],closed:[]};
const label = value => value.replaceAll("_"," ").replace(/^./,c=>c.toUpperCase());
function el(tag,text,cls){const e=document.createElement(tag);if(text!==undefined)e.textContent=text;if(cls)e.className=cls;return e;}
function reset(){token=null;user=null;selected=null;sessionStorage.removeItem("supportdesk-session");$("workspace").hidden=true;$("login").hidden=false;$("logout").hidden=true;}
async function api(path, options={}){
  const headers={"Content-Type":"application/json",...(token?{"Authorization":"Bearer "+token}:{})};
  const r=await fetch("/api"+path,{...options,headers});
  if(!r.ok){let data;try{data=await r.json()}catch{};if(r.status===401&&path!=="/login")reset();throw Error(typeof data?.detail==="string"?data.detail:"Request failed. Check your inputs.");}
  return r.status===204?null:r.json();
}
function body(form){return Object.fromEntries(new FormData(form));}
async function show(){ $("login").hidden=true;$("workspace").hidden=false;$("logout").hidden=false;
  $("greeting").textContent="Hello, "+user.name;$("user-role").textContent=user.role+" workspace";
  $("new-ticket").hidden=user.role!=="customer";page=1;selected=null;$("details").replaceChildren(el("p","Select a ticket to view its details and activity.","muted"));await refresh();
}
async function refresh(){
  try{
    const params=new URLSearchParams({...body($("filters")),page:String(page),size:"8"});
    for(const [k,v] of [...params])if(v==="")params.delete(k);
    const [data,stats]=await Promise.all([api("/tickets?"+params),api("/stats")]);
    total=data.total;
    for(const [k,v] of Object.entries(stats))$("count-"+k).textContent=v;
    $("total").textContent=total+" matching";$("tickets").replaceChildren();
    for(const t of data.items){
      const b=el("button",undefined,"ticket"+(selected===t.id?" selected":""));b.type="button";
      const left=el("div");left.append(el("small","#"+t.id+" · "+t.customer_name),el("strong",t.title),el("small",label(t.status)+" · "+(t.assignee_name||"Unassigned")));
      left.style.display="grid";left.style.gap="4px";b.append(left,el("span",label(t.priority),"badge "+t.priority));b.addEventListener("click",()=>view(t.id));$("tickets").append(b);
    }
    if(!data.items.length)$("tickets").append(el("p","No tickets match these filters.","muted"));
    $("prev").disabled=page<=1;$("next").disabled=page*8>=total;$("page-label").textContent="Page "+page;
    $("notice").textContent="";
  }catch(e){$("notice").textContent=e.message}
}
async function view(id){
  selected=id;
  const panel=$("details");panel.replaceChildren(el("p","Loading…","muted"));
  try{
    const t=await api("/tickets/"+id);panel.replaceChildren();
    panel.append(el("p","TICKET #"+t.id,"eyebrow"),el("h2",t.title),el("p",t.description,"description"));
    const info=el("div",undefined,"info");
    for(const [k,v] of [["Status",label(t.status)],["Priority",label(t.priority)],["Customer",t.customer_name],["Assigned to",t.assignee_name||"Unassigned"]]){
      const cell=el("div");cell.append(el("small",k),el("strong",v));info.append(cell);
    }
    panel.append(info);
    if(user.role==="agent"&&!t.assignee_id&&t.status!=="closed"){
      const claim=el("button","Claim ticket","primary");claim.onclick=()=>mutate("/tickets/"+id+"/claim","POST");panel.append(claim);
    }
    if(user.role==="agent"&&t.assignee_id===user.id&&transitions[t.status].length){
      const actions=el("div",undefined,"actions");
      for(const s of transitions[t.status]){const b=el("button","Move to "+label(s));b.onclick=()=>mutate("/tickets/"+id+"/status","PATCH",{status:s});actions.append(b);}
      panel.append(actions);
    }
    panel.append(el("h2","Activity"));
    const timeline=el("div",undefined,"timeline");
    for(const e of t.events){const item=el("div",undefined,"event");item.append(el("strong",e.actor_name+" · "+label(e.action)),el("small",new Date(e.created_at).toLocaleString()),el("p",e.detail));timeline.append(item);}
    panel.append(timeline);
    if(t.status!=="closed"){
      const form=el("form"), heading=el("label","Add a comment"), comment=el("textarea");comment.name="message";comment.rows=3;comment.required=true;comment.maxLength=1000;heading.append(comment);
      form.append(heading,el("button","Post comment","primary"));form.onsubmit=async ev=>{ev.preventDefault();await mutate("/tickets/"+id+"/comments","POST",body(form));};panel.append(form);
    }
    await refresh();
  }catch(e){panel.replaceChildren(el("p",e.message,"error"));}
}
async function mutate(path,method,data){try{await api(path,{method,body:data?JSON.stringify(data):undefined});await view(selected);}catch(e){$("notice").textContent=e.message}}
$("login-form").onsubmit=async e=>{e.preventDefault();try{const result=await api("/login",{method:"POST",body:JSON.stringify(body(e.target))});token=result.access_token;user=result.user;sessionStorage.setItem("supportdesk-session",token);e.target.reset();$("login-error").textContent="";await show();}catch(err){$("login-error").textContent=err.message}};
$("logout").onclick=async()=>{try{await api("/logout",{method:"POST"});}finally{reset();}};
$("filters").onsubmit=e=>{e.preventDefault();page=1;refresh();};$("prev").onclick=()=>{if(page>1){page--;refresh()}};$("next").onclick=()=>{if(page*8<total){page++;refresh()}};
$("new-ticket").onclick=()=>{$("create-error").textContent="";$("create-dialog").showModal();};
$("cancel-create").onclick=()=>$("create-dialog").close();
$("create-form").onsubmit=async e=>{e.preventDefault();try{const t=await api("/tickets",{method:"POST",body:JSON.stringify(body(e.target))});e.target.reset();$("create-dialog").close();page=1;await view(t.id);}catch(err){$("create-error").textContent=err.message}};
(async()=>{if(token){try{user=await api("/me");await show();}catch{reset();}}})();
