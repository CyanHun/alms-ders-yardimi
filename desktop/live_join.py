"""Perculus live lobby. Never infer attendance from navigation alone."""
import asyncio

PROBE = r"""(clickJoin) => {
 const norm=s=>(s||'').toLocaleLowerCase('tr').replace(/ı/g,'i').replace(/\s+/g,' ').trim();
 const visible=e=>e.getClientRects().length && getComputedStyle(e).visibility!=='hidden';
 const controls=[...document.querySelectorAll('button,[role=button],a,[title],[aria-label],input[type=button],input[type=submit]')].filter(visible);
 const labels=e=>[e.innerText,e.title,e.getAttribute('aria-label'),e.value].map(norm);
 const find=re=>controls.find(e=>labels(e).some(s=>re.test(s)));
 const text=norm(document.body?.innerText);
 const join=find(/^(oturuma katil|derse katil|join session|join meeting|join now)$/);
 if(/kameranizi ve mikrofonunuzu|camera and microphone/.test(text)){
   const close=find(/^(kapat|close)$/);
   if(close){close.click();return 'permission';}
 }
 const cookie=find(/^kabul ediyorum$/);
 if(cookie){cookie.click();return 'cookie';}
 if(join){
   if(join.disabled || join.getAttribute('aria-disabled')==='true')return 'disabled';
   if(clickJoin){join.click();return 'clicked';}
   return 'lobby';
 }
 if(/bağlanti kesildi|yeniden bağlaniliyor|oturum sona erdi|disconnected|reconnecting/.test(text))return 'offline';
 if(/bekleme odasi|bekleniyor|waiting room|waiting for (the )?host|waiting to be admitted/.test(text))return 'waiting';
 const leave=find(/^(oturumdan (ayril|çik)|dersten (ayril|çik)|toplantidan ayril|leave (session|meeting|room)|leave)$/);
 const people=find(/^(katilimcilar|participants)(\s*\(?\d+\)?)?$/);
 const chat=find(/^(sohbet|chat|mesajlar)$/);
 const hand=find(/^(el kaldir|söz iste|raise hand)$/);
 return (leave && (people || chat || hand)) || (people && hand && chat) ? 'room' : 'waiting';
}"""


async def confirm_join(probe, timeout=45, interval=1):
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    next_click = 0
    hits = 0
    last = "waiting"
    while loop.time() < deadline:
        try:
            last = await asyncio.wait_for(probe(loop.time() >= next_click), 4)
        except asyncio.TimeoutError:
            last = "timeout"
        if last == "clicked":
            next_click = loop.time() + 10
        hits = hits + 1 if last == "room" else 0
        if hits >= 2:
            return
        await asyncio.sleep(interval)
    raise RuntimeError(f"Canli oda dogrulanamadi ({last}), giris basarisiz")


async def deny_devices(send, context_id=None):
    for name in ("microphone", "camera"):
        params = {"permission": {"name": name}, "setting": "denied"}
        if context_id:
            params["browserContextId"] = context_id
        await send("Browser.setPermission", params)
