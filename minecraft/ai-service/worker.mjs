// Optional isolated Cloudflare Worker. Disabled until explicitly configured.
const headers = {"Content-Type":"application/json; charset=utf-8","Cache-Control":"no-store"};
const reply = (status, body) => new Response(JSON.stringify(body),{status,headers});
const genres = ["optimization","magic","technology","adventure","worldgen","mobs","decoration","equipment","food","storage","transportation","utility","game-mechanics"];
async function readLimited(request, max) {
  const reader = request.body?.getReader();
  if (!reader) throw new Error("missing body");
  const chunks = [];
  let size=0;
  try {
    for (;;) {
      const {done,value}=await reader.read();
      if(done)break;
      size += value.byteLength;
      if(size>max) throw new Error("body too large");
      chunks.push(value);
    }
  } finally { await reader.cancel().catch(()=>{}); }
  const buf=new Uint8Array(size);
  let offset=0;
  for(const c of chunks){buf.set(c,offset);offset+=c.byteLength;}
  return JSON.parse(new TextDecoder("utf-8",{fatal:true}).decode(buf));
}
async function hashIP(ip,secret,day){
  const enc = new TextEncoder();
  const key=await crypto.subtle.importKey("raw",enc.encode(secret),{name:"HMAC",hash:"SHA-256"},false,["sign"]);
  const out=await crypto.subtle.sign("HMAC",key,enc.encode(day+":"+ip));
  return Array.from(new Uint8Array(out),x=>x.toString(16).padStart(2,"0")).join("");
}
async function reserve(db, day, bucket, limit){
  // Atomic conditional upsert; no check-then-increment race.
  const r=await db.prepare("INSERT INTO quotas(day,bucket,n) VALUES(?,?,1) ON CONFLICT(day,bucket) DO UPDATE SET n=n+1 WHERE n < ? RETURNING n")
    .bind(day,bucket,limit).first();
  return !!r;
}
export default {
  async fetch(request, env){
    const url=new URL(request.url);
    const ready=env.ENABLED==="true" && !!env.OPENROUTER_API_KEY && !!env.QUOTA_SALT && !!env.DB &&
       typeof env.MODEL==="string" && (env.MODEL==="openrouter/free" || env.MODEL.endsWith(":free"));
    if(url.pathname==="/health" && request.method==="GET")return reply(ready?200:503,{service:"zexora-shared-ai",enabled:ready});
    if(url.pathname!=="/v1/mods" || request.method!=="POST")return reply(404,{error:"Not found"});
    // No paid model and no enabled-by-default public proxy.
    if(!ready)return reply(503,{error:"Shared AI unavailable"});
    let body;
    try{ body=await readLimited(request,8192); }catch{return reply(400,{error:"Invalid request"});}
    if(!body || typeof body.wish!=="string" || body.wish.trim().length<1 || body.wish.length>1500 ||
      typeof body.minecraft!=="string" || !/^[A-Za-z0-9][A-Za-z0-9._+-]{0,63}$/.test(body.minecraft) ||
      !["fabric","quilt","forge","neoforge"].includes(body.loader) ||
      !Number.isInteger(body.want) || body.want<1 || body.want>30) return reply(400,{error:"Invalid request"});
    const ip=request.headers.get("CF-Connecting-IP");
    if(!ip) return reply(403,{error:"Missing client identity"});
    const day=new Date().toISOString().slice(0,10);
    const daily=Math.min(100,Math.max(1,Number(env.DAILY_LIMIT)||30));
    try{
      const bucket=await hashIP(ip,env.QUOTA_SALT,day);
      if(!await reserve(env.DB,day,bucket,3))return reply(429,{error:"Daily client quota exceeded"});
      if(!await reserve(env.DB,day,"global",daily))return reply(429,{error:"Daily service quota exceeded"});
      // Count even failed upstream requests to bound abuse. Never log IP, prompts, or API keys.
      const system="Suggest real Minecraft mods by exact Modrinth names for the requested game version and loader. Only JSON object with mods (array of strings), genres (array of allowed genre names), note (short text). No markdown. Allowed genres: "+genres.join(", ");
      const content=JSON.stringify({wish:body.wish,minecraft:body.minecraft,loader:body.loader,want:body.want});
      const upstream=await fetch("https://openrouter.ai/api/v1/chat/completions",{
        method:"POST",redirect:"error",signal:AbortSignal.timeout(25000),
        headers:{"Authorization":"Bearer "+env.OPENROUTER_API_KEY,"Content-Type":"application/json","X-Title":"Zexora"},
        body:JSON.stringify({model:env.MODEL,temperature:0.3,max_tokens:1200,messages:[{role:"system",content:system},{role:"user",content}]})
      });
      if(!upstream.ok)return reply(502,{error:"Model unavailable"});
      const r=await upstream.json();
      const answer=JSON.parse(String(r.choices?.[0]?.message?.content||"").trim().replace(/^```(?:json)?\s*/i,"").replace(/\s*```$/,""));
      const mods=(Array.isArray(answer.mods)?answer.mods:[]).filter(x=>typeof x==="string"&&x.trim()&&x.length<60&&!x.includes(",")).slice(0,body.want);
      const gs=(Array.isArray(answer.genres)?answer.genres:[]).filter(x=>genres.includes(x)).slice(0,genres.length);
      const note=typeof answer.note==="string"?answer.note.slice(0,300):"";
      if(!mods.length&&!gs.length)return reply(502,{error:"Empty model response"});
      return reply(200,{choices:[{message:{content:JSON.stringify({mods,genres:gs,note})}}]});
    }catch{return reply(503,{error:"Shared AI unavailable"});}
  },
  async scheduled(_event,env){
    if(env.DB)await env.DB.prepare("DELETE FROM quotas WHERE day < ?").bind(new Date(Date.now()-7*86400000).toISOString().slice(0,10)).run();
  }
};
