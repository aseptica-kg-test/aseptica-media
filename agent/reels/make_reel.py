# Сборщик Reels Aseptica: тема → текст (Gemini) → голос (Gemini TTS, Nika) → видео 1080×1920 с музыкой.
# Запускается на GitHub Actions. Локальная проверка без интернета: python3 make_reel.py --mock
import shutil, os, sys, json, base64, math, random, re, subprocess, datetime, wave, struct, urllib.request, urllib.error
import numpy as np
sys.path.insert(0,os.path.dirname(os.path.abspath(__file__)))
from PIL import Image, ImageDraw, ImageFont, ImageFilter
ROOT=os.path.abspath(os.path.join(os.path.dirname(__file__),"..",".."))
HERE=os.path.dirname(os.path.abspath(__file__))
MOCK="--mock" in sys.argv
KEY=os.environ.get("GEMINI_API_KEY","")
TEXT_MODEL=os.environ.get("REEL_TEXT_MODEL","gemini-3.1-flash-lite")
TTS_MODELS=[m for m in os.environ.get("REEL_TTS_MODEL","gemini-3.8-flash-tts,gemini-3.1-flash-tts-preview").split(",") if m]
VOICE=os.environ.get("REEL_VOICE","Nika")
W,H,FPS=1080,1920,25
RAW="https://raw.githubusercontent.com/aseptica-kg-test/aseptica-media/main/"
def F(w,s): return ImageFont.truetype(os.path.join(HERE,"fonts","Inter-%s.otf"%w),s)
pack=json.load(open(os.path.join(ROOT,"agent","pack.json"),encoding="utf-8"))
REQ={}
rq=os.path.join(ROOT,"reels","request.txt")
if os.environ.get("GITHUB_EVENT_NAME")=="push" or "--sample" in sys.argv:
    if os.path.exists(rq):
        for tok in open(rq,encoding="utf-8").read().split():
            if "=" in tok: a,b=tok.split("=",1); REQ[a]=b
SAMPLE=bool(REQ) and REQ.get("prod")!="1"   # prod=1 — настоящий ролик (как по расписанию)
STYLE=REQ.get("style",os.environ.get("REEL_STYLE","infographic"))
R=pack["rules"]
statef=os.path.join(ROOT,"reels","state.json")
state=json.load(open(statef)) if os.path.exists(statef) else {"counter":0,"history":[]}
n=state["counter"]; isP=(n%2==0); k=n//2
if REQ.get("ttstest"):   # только аудио-образцы озвучки
    import atexit
if not REQ.get("topic") and not REQ.get("ttstest") and not REQ.get("preview") and not REQ.get("fetch"):   # по расписанию: вт и сб — инфографика о препарате, чт — мультик-совет (решение владельца 23.11.2026)
    now6=datetime.datetime.now(datetime.timezone.utc)+datetime.timedelta(hours=6); wd=now6.weekday()   # день сборки (Бишкек)
    if state.get("day")==now6.strftime("%Y-%m-%d"):   # утром несколько попыток: ролик на сегодня уже есть
        print("Ролик на сегодня уже собран — пропуск"); sys.exit(0)
    isP = wd!=3   # сборка в четверг утром → совет с капелькой; вт и сб — препарат
    qf=os.path.join(ROOT,"reels","queue.json")   # готовые ролики, одобренные владельцем: выходят в дни препаратов
    queue=json.load(open(qf,encoding="utf-8")) if os.path.exists(qf) else []
    if isP and queue:
        item=queue.pop(0); src=os.path.join(ROOT,item["file"]); stamp=now6.strftime("%Y%m%d-%H%M")
        dst="reels/reel_%s.mp4"%stamp; shutil.copy(src,os.path.join(ROOT,dst))
        info=json.load(open(os.path.join(ROOT,item["json"]),encoding="utf-8"))
        info.update({"created":stamp,"video_url":RAW+dst,"used":False,"slot":n}); info.pop("warning",None)
        json.dump(info,open(os.path.join(ROOT,"reels","latest.json"),"w",encoding="utf-8"),ensure_ascii=False,indent=1)
        json.dump(queue,open(qf,"w",encoding="utf-8"),ensure_ascii=False,indent=1)
        state["day"]=now6.strftime("%Y-%m-%d"); state["counter"]=n+1
        state["history"]=(state.get("history",[])+[{"slot":n,"file":dst,"title":info.get("title","")}])[-30:]
        json.dump(state,open(statef,"w"),ensure_ascii=False,indent=1)
        print("Из очереди:",item["file"]); sys.exit(0)
    STYLE = "infographic" if isP else "stock"   # 03.12.2026: советы — реалистичные видео (мультик повторялся)
    k = state.get("p",0) if isP else state.get("t",0)
if REQ.get("topic","").startswith("product:"):
    isP=True; k=[x["key"] for x in pack["products"]].index(REQ["topic"].split(":")[1])
elif REQ.get("topic","").startswith("tip:"):
    isP=False; k=int(REQ["topic"].split(":")[1])-1
# ---------- тема ----------
if isP:
    p=pack["products"][k%len(pack["products"])]; key=p["key"]
    angle=p["angles"][(k//len(pack["products"]))%len(p["angles"])]
    if REQ.get("angle","").isdigit(): angle=p["angles"][int(REQ["angle"])%len(p["angles"])]   # тема по запросу: angle=N
    PRODKEY=key; PRODNAME=p["name"]; PRODSUB=next((f.split(":",1)[1].strip() for f in p["facts"] if f.startswith(("Состав","Капсула «Б»"))),"")[:80]; KINDS=["brand"]
    img_rel="posts/products/%s.jpg"%key; footer=p["footer"]; title="Reels: "+p["name"]+" — "+angle
    color={"vitolin":(240,130,40),"forte":(46,160,90),"oftalron":(220,40,130),"oftalron_p":(225,45,50),"keraton":(110,90,200),"dakrocin":(240,165,10),"omevit":(70,60,170),"omevit_kids":(0,150,165)}[key]
    task=("Тема ролика: продукт «%s», %s.\n"%(p["name"],angle)+("Только информационно: название, состав, применение, хранение.\n" if p.get("info_only") else "")+
          "ФАКТЫ (только они):\n- "+"\n- ".join(p["facts"]+R["common_allowed"])+"\nДля продукта ЗАПРЕЩЕНО: "+"; ".join(p["no"])+".")
else:
    i=k%len(pack["tips"]); t=pack["tips"][i]; tipobj=t; pkey=t["product"]; p=next(x for x in pack["products"] if x["key"]==pkey)
    PRODKEY=pkey; PRODNAME=p["name"]; PRODSUB=""; KINDS=["office","window","brand"] if i<11 else ["window","window","brand"]
    img_rel="posts/tips/tip%02d.jpg"%(i+1); footer=p["footer"]; title="Reels: совет — "+t["title"]; color=(0,115,187)
    task=("Тема ролика: совет для глаз «%s. %s» (источник: %s). %s\n"%(t["title"],t["body"],t["source"],t.get("note",""))+
          "Раскрой совет простыми словами, без новых медицинских фактов, не связывай с каплями.")
system=("Ты пишешь сценарии коротких вертикальных видео (Reels) для компании Aseptica (глазные капли, медицинские изделия), Кыргызстан. Язык: русский.\n"
        "Стиль: "+R["style"]+"\nСтрого запрещено: "+"; ".join(R["common_forbidden"])+".\n"
        'Ответ — JSON: {"voice": текст для озвучки 30–40 слов (ролик до 25 секунд), спокойно и понятно, без хэштегов и эмодзи; дозировку и сроки называй точно как в фактах (срок после вскрытия флакона не упоминай), не добавляй своих выводов; продукт называй по названию, не словом «продукт»; '
        '"lines": [3 коротких надписи на экран, каждая не длиннее 6 слов; надписи — это три разные ключевые мысли (польза, когда пригодится, как применять), без приветствий и без повторения фразы из начала озвучки]; Не начинай со слов «Знакомьтесь», «Представляем», «Встречайте» и не используй их вообще — начни сразу с пользы или ситуации из жизни;  "caption": подпись к посту 250–450 знаков, можно 1–2 эмодзи, без хэштегов и юр. строки}.'
        +(' Также \"scenes\": 2 поисковых запроса НА АНГЛИЙСКОМ (2–4 слова) для стокового видео: 1) ОДИН взрослый человек в спокойной жизненной ситуации по теме (дом, офис, зима у батареи, работа за ноутбуком, улица), например \"woman sitting near radiator\", \"man working laptop office\"; 2) спокойный кадр БЕЗ людей, например \"city street\", \"city window view\", \"cup tea window\", \"snow window\" (обычный город, без моря, пальм и курортов). Люди спокойные и довольные (не грустные, не уставшие, без головной боли). Отопление — батареи и обогреватели (radiator, heater), без каминов и огня. Без детей, врачей, больниц, лекарств, уколов и без крупного плана глаза.' if STYLE=="stock" else ''))
BAD=re.compile(r"знакомьт|применяйте|встречайте|нейропротек|лечит|лечени|излеч|устраня|синдром|глауком|диабет|катаракт|ретинопат|кератокону|дет(и|ей|ям|ск)|подрост|беремен|гарант|лучш|№ ?1|скидк|цен[аы]",re.I)
def post(url,body,timeout=180):
    req=urllib.request.Request(url+("&" if "?" in url else "?")+"key="+KEY,data=json.dumps(body).encode(),headers={"Content-Type":"application/json"})
    last=None
    for attempt in range(5):
        try:
            with urllib.request.urlopen(req,timeout=timeout) as r: return json.load(r)
        except urllib.error.HTTPError as e:
            last="HTTP %s: %s"%(e.code,e.read()[:300].decode("utf-8","ignore"))
            if e.code in (429,500,502,503,504): import time; time.sleep(20*(attempt+1)); continue
            raise RuntimeError(last)
        except Exception as e:
            last=str(e); import time; time.sleep(15)
    raise RuntimeError(last)
GAPI="https://generativelanguage.googleapis.com/v1beta/models/"
def write_text():
    if MOCK:
        return {"voice":"Глазные капли Витолин сохраняют поверхность глаза смазанной, увлажнённой и защищённой. Ветер, кондиционер, долгая работа за экраном — Витолин рядом. По одной капле два-три раза в сутки. Перед применением прочитайте инструкцию.",
                "lines":["Увлажнение и защита","Ветер, кондиционер, экран","1 капля 2–3 раза в сутки"],"caption":"Витолин — глазные капли для комфорта в течение дня 💧"}
    body={"systemInstruction":{"parts":[{"text":system}]},"contents":[{"role":"user","parts":[{"text":task}]}],
          "generationConfig":{"temperature":0.8,"responseMimeType":"application/json","responseSchema":{"type":"OBJECT","properties":{
            "voice":{"type":"STRING"},"lines":{"type":"ARRAY","items":{"type":"STRING"}},"caption":{"type":"STRING"},"scenes":{"type":"ARRAY","items":{"type":"STRING"}}},"required":["voice","lines","caption"]+(["scenes"] if STYLE=="stock" else [])}}}
    for _ in range(3):
        try: r=post(GAPI+TEXT_MODEL+":generateContent",body)
        except Exception as e:   # модель перегружена — запасная модель
            print("Текст: запасная модель:",str(e)[:150]); r=post(GAPI+"gemini-flash-latest:generateContent",body)
        o=json.loads("".join(x.get("text","") for x in r["candidates"][0]["content"]["parts"]))
        txt=o["voice"]+" "+" ".join(o["lines"])+" "+o["caption"]
        if PRODKEY=="omevit_kids": txt=re.sub(r"дет(ям|ей|и)\s+(от|старше)\s+\d+|для детей",'',txt)   # «детям от 3 лет» разрешено
        if not BAD.search(txt): return o
    o["warning"]="Проверьте текст: найдено запрещённое слово"; return o
def say_fix(text):
    for a,b in (pack.get("tts_pronounce") or {}).items(): text=re.sub(a,b,text)
    return text
DIRECT="Ты диктор. Читай присланный текст спокойно, тепло и дружелюбно, в умеренном темпе, чётко произнося названия. Читай только сам текст."
def tts_variant(text,m,mode):
    """mode: plain — без указаний; inline — указание перед текстом; system — systemInstruction"""
    gc={"responseModalities":["AUDIO"],"seed":20261123,"temperature":0.6,
        "speechConfig":{"languageCode":"ru-RU","voiceConfig":{"prebuiltVoiceConfig":{"voiceName":VOICE}}}}
    t=text
    if mode=="inline": t="Прочитай на чистом русском языке, без акцента, спокойным тёплым голосом диктора:\n"+t
    body={"contents":[{"parts":[{"text":t}]}],"generationConfig":gc}
    if mode=="system": body["systemInstruction"]={"parts":[{"text":DIRECT}]}
    r=post(GAPI+m+":generateContent",body)
    part=next(x for x in r["candidates"][0]["content"]["parts"] if "inlineData" in x)["inlineData"]
    return part.get("mimeType",""), base64.b64decode(part["data"])
def tts_test(text):
    os.makedirs(os.path.join(ROOT,"reels","samples"),exist_ok=True); rep=[]
    for name,m,mode in [("A","gemini-3.8-flash-tts","plain"),("B","gemini-3.8-flash-tts","inline"),("C","gemini-3.1-flash-tts-preview","system"),("D","gemini-3.1-flash-tts-preview","inline")]:
        try:
            mime,raw=tts_variant(say_fix(text),m,mode); open("/tmp/t.bin","wb").write(raw)
            src=["-f","s16le","-ar",(re.search(r"rate=(\d+)",mime) or [0,"24000"])[1],"-ac","1"] if ("pcm" in mime.lower() or "l16" in mime.lower()) else []
            out=os.path.join(ROOT,"reels","samples","tts_%s.mp3"%name)
            subprocess.run(["ffmpeg","-y","-loglevel","error"]+src+["-i","/tmp/t.bin","-b:a","96k",out],check=True); rep.append("%s %s %s OK"%(name,m,mode))
        except Exception as e: rep.append("%s %s %s ОШИБКА %s"%(name,m,mode,str(e)[:150]))
    print("\n".join(rep)); open(os.path.join(ROOT,"reels","samples","tts_report.txt"),"w").write("\n".join(rep)+"\n\n"+say_fix(text)+"\n")
def to48(mime,raw):
    open("/tmp/tts.bin","wb").write(raw)
    src=["-f","s16le","-ar",(re.search(r"rate=(\d+)",mime) or [0,"24000"])[1],"-ac","1"] if ("pcm" in mime.lower() or "l16" in mime.lower()) else []
    subprocess.run(["ffmpeg","-y","-loglevel","error"]+src+["-i","/tmp/tts.bin","-ac","1","-ar","48000","-f","s16le","/tmp/tts.raw"],check=True)
    return np.fromfile("/tmp/tts.raw",dtype="<i2").astype(np.float32)/32768
def cut_intro(v,sr=48000):
    """вариант Б (решение владельца 01.12.2026): голос читает указание вслух — отрезаем всё до первой длинной паузы (≥0,7 с) между 2 и 11 с"""
    win=int(0.05*sr); n=len(v)//win
    if n<10: return None
    rms=np.array([np.sqrt(np.mean(v[i*win:(i+1)*win]**2)) for i in range(n)]); quiet=rms<max(0.01,rms.max()*0.03)
    run=0
    for i in range(n):
        run=run+1 if quiet[i] else 0
        t=(i+1)*win/sr
        if run*win/sr>=0.7 and 2.0<=t-run*win/sr<=11.0:
            j=i+1
            while j<n and quiet[j]: j+=1
            st=max(0,j*win-int(0.12*sr)); return v[st:]
    return None
def tts(text):
    text=say_fix(text)
    if MOCK:
        sr=24000; t=np.arange(int(sr*14))/sr; return (np.sin(2*np.pi*220*t)*0.3*(np.sin(2*np.pi*3*t)>0)).astype(np.float32),sr
    err=[]
    for m in TTS_MODELS:
        for mode in ("inline","plain"):
            try:
                mime,raw=tts_variant(text,m,mode); v=to48(mime,raw); print("TTS",m,mode,mime,"%.1f с"%(len(v)/48000))
                if mode=="inline":
                    c=cut_intro(v)
                    if c is None: print("TTS: не нашёл паузу после указания — читаю без указания"); continue
                    print("TTS: указание отрезано, осталось %.1f с"%(len(c)/48000)); v=c
                return v,48000
            except Exception as e: err.append("%s/%s: %s"%(m,mode,str(e)[:200]))
    raise RuntimeError("Озвучка не удалась — "+" || ".join(err))
def music(sec,sr=48000):
    # своя спокойная фоновая музыка: мягкие аккорды C–Am–F–G
    t=np.arange(int(sec*sr))/sr; out=np.zeros_like(t)
    chords=[(261.6,329.6,392.0),(220.0,261.6,329.6),(174.6,220.0,261.6),(196.0,246.9,293.7)]
    bar=3.2
    for i in range(int(sec/bar)+1):
        s=int(i*bar*sr); e=min(len(t),int((i+1)*bar*sr)+int(0.8*sr))
        if s>=len(t): break
        tt=t[s:e]-t[s]; env=np.minimum(1,tt/1.2)*np.exp(-np.maximum(0,tt-bar)/0.5)
        for f in chords[i%4]:
            out[s:e]+=env*(0.5*np.sin(2*np.pi*f*tt)+0.2*np.sin(2*np.pi*2*f*tt))/3
        arp=chords[i%4][(i//1)%3]*2  # лёгкая «капля» в начале такта
        a=np.exp(-tt/0.35)*np.sin(2*np.pi*arp*tt)*0.25; out[s:e]+=a
    fade=np.minimum(1,np.minimum(t/1.5,(sec-t)/1.5)); out*=fade
    return out/ (np.max(np.abs(out))+1e-9),sr
def render_new(o,voice,dur,sr):
    import styles
    sents=[x.strip() for x in re.split(r"(?<=[.!?])\s+",o["voice"]) if x.strip()]
    vstart=0.6; vlen=len(voice)/48000; tot=sum(len(x) for x in sents) or 1; tt=vstart; S=[]
    for x in sents: dd=vlen*len(x)/tot; S.append((tt,tt+dd,x)); tt+=dd
    # огибающая громкости для рта талисмана
    hop=sr//FPS; env=np.array([np.sqrt(np.mean(voice[i*hop:(i+1)*hop]**2)) if i*hop<len(voice) else 0 for i in range(int(dur*FPS)+FPS)])
    env=env/(env.max()+1e-9)
    def envf(t):
        i=int((t-vstart)*FPS); return float(env[i]) if 0<=i<len(env) else 0.0
    logo=Image.open(os.path.join(ROOT,"brand","aseptica_logo_white.png")); lw=380; logo=logo.resize((lw,int(logo.height*lw/logo.width)),Image.LANCZOS)
    lb=Image.open(os.path.join(ROOT,"brand","aseptica_logo_blue.png")); lb=lb.resize((lw,int(lb.height*lw/lb.width)),Image.LANCZOS)
    pk=PRODKEY; box=Image.open(os.path.join(ROOT,"packshots","%s_box.png"%{"forte":"vitolin_forte"}.get(pk,pk))).convert("RGBA"); box=box.crop(box.getbbox())
    bh=620; bw=int(box.width*bh/box.height)
    if bw>620: bw=620; bh=int(box.height*bw/box.width)
    box=box.resize((bw,bh),Image.LANCZOS)
    end_voice=vstart+vlen
    if STYLE=="infographic":
        ends=[vstart+vlen*0.28,vstart+vlen*0.62,end_voice+0.3,dur+1]
    else:
        ends=[vstart+vlen*0.45,end_voice,dur+1]
    ctx={"color":color,"lines":(o["lines"]+["","",""])[:3],"sentences":S,"dur":dur,"box":box,"name":PRODNAME,"sub":PRODSUB,
         "logo":logo,"logo_blue":lb,"footer":(footer if (isP or STYLE=="infographic") else ""),"scene_ends":ends,"env":envf,"kinds":KINDS}
    fpath="/tmp/reel/f%05d.jpg"
    for fi in range(int(dur*FPS)):
        fr=(styles.infographic_frame if STYLE=="infographic" else styles.mascot_frame)(ctx,fi/FPS); fr.save(fpath%fi,quality=88)
    finish(o,fpath,dur)
def render_stock(o,voice,dur,sr):
    import styles, stock
    sents=[x.strip() for x in re.split(r"(?<=[.!?])\s+",o["voice"]) if x.strip()]
    vstart=0.6; vlen=len(voice)/48000; tot=sum(len(x) for x in sents) or 1; tt=vstart; S=[]
    for x in sents: dd=vlen*len(x)/tot; S.append((tt,tt+dd,x)); tt+=dd
    logo=Image.open(os.path.join(ROOT,"brand","aseptica_logo_white.png")); lw=380; logo=logo.resize((lw,int(logo.height*lw/logo.width)),Image.LANCZOS)
    pk=PRODKEY; box=None
    if isP: box=Image.open(os.path.join(ROOT,"packshots","%s_box.png"%{"forte":"vitolin_forte"}.get(pk,pk))).convert("RGBA"); box=box.crop(box.getbbox())
    if box is not None:
        bh=640; bw=int(box.width*bh/box.height)
        if bw>620: bw=620; bh=int(box.height*bw/box.width)
        box=box.resize((bw,bh),Image.LANCZOS)
    body=dur-5.0; ends=[body/4,body/2,body,dur]   # видео с человеком = видео без людей, упаковка 5 с
    used=set(state.get("stock_used",[]))
    if MOCK:
        clips=[]
        for i,c in enumerate(["red","green"]):
            fn="/tmp/reel/clip%d.mp4"%i; subprocess.run(["ffmpeg","-y","-loglevel","error","-f","lavfi","-i","testsrc2=size=1280x720:rate=25:duration=5","-vf","hue=h=%d"%(i*120),fn],check=True); clips.append((i,fn,c))
    else:
        if REQ.get("q2"): o["scenes"]=(o.get("scenes") or [""])[:1]+[REQ["q2"].replace("_"," ")]
        clips=stock.get_clips(o.get("scenes",[]),os.environ["PIXABAY_API_KEY"],used,seed=len(used),theme=title+" "+o["voice"],force_a=REQ.get("lib1"),force_b=REQ.get("lib2"))
    state["stock_used"]=(list(used)+[c[0] for c in clips])[-300:]
    o["stock"]=[{"id":c[0],"query":c[2]} for c in clips]
    ctx={"color":color,"lines":(o["lines"]+["","",""])[:3],"sentences":S,"dur":dur,"box":box,"name":PRODNAME,"logo":logo,
         "footer":(footer if isP else ""),"scene_ends":ends,"tip":(None if isP else tipobj["title"])}
    fpath="/tmp/reel/f%05d.jpg"; stock.render(ctx,clips,fpath,FPS); finish(o,fpath,dur)
def wrap(d,txt,f,mw):
    L=[];cur=""
    for w in txt.split():
        s=(cur+" "+w).strip()
        if d.textlength(s,font=f)<=mw: cur=s
        else: L.append(cur);cur=w
    if cur:L.append(cur)
    return L
def ease(x): x=max(0,min(1,x)); return 1-(1-x)**3
VOICE_NOW=[None]
def main():
    if REQ.get("fetch"):   # fetch=38057:laptop_coffee|3595:mug_window
        import stock; os.makedirs("/tmp/reel",exist_ok=True)
        stock.fetch_to_lib([tuple(x.split(":",1)) for x in REQ["fetch"].split("|")],os.environ["PIXABAY_API_KEY"],wide=bool(REQ.get("wide"))); sys.exit(0)
    if REQ.get("preview"):   # сетка кандидатов с Pixabay: preview=city_street|cup_tea
        import stock; os.makedirs("/tmp/reel",exist_ok=True)
        stock.preview([q.replace("_"," ") for q in REQ["preview"].split("|")],os.environ["PIXABAY_API_KEY"],os.path.join(ROOT,"reels","samples","preview.jpg")); sys.exit(0)
    if REQ.get("ttstest"):   # только аудио-образцы озвучки для выбора владельцем
        tts_test(json.load(open(os.path.join(ROOT,"reels","latest.json"),encoding="utf-8"))["voice_text"]); sys.exit(0)
    if REQ.get("reuse"):   # тот же текст, что в одобренном ролике (reuse=reels/samples/xxx.json)
        R=json.load(open(os.path.join(ROOT,REQ["reuse"]),encoding="utf-8")); o={"voice":R["voice_text"],"lines":R["lines"],"caption":R.get("caption_raw",R.get("caption","")),"scenes":[]}
    else: o=write_text()
    vf=REQ.get("reuse") and json.load(open(os.path.join(ROOT,REQ["reuse"]),encoding="utf-8")).get("voice_file")
    if vf and os.path.exists(os.path.join(ROOT,vf)):   # тот же голос — без новой озвучки (экономим лимит Google)
        subprocess.run(["ffmpeg","-y","-loglevel","error","-i",os.path.join(ROOT,vf),"-ac","1","-ar","48000","-f","s16le","/tmp/vreuse.raw"],check=True)
        voice=np.fromfile("/tmp/vreuse.raw",dtype="<i2").astype(np.float32)/32768; vsr=48000; print("Голос взят из",vf)
    else: voice,vsr=tts(o["voice"])
    # аудио 48 кГц
    if vsr!=48000: voice=np.interp(np.arange(int(len(voice)*48000/vsr))*vsr/48000,np.arange(len(voice)),voice)
    vdur=len(voice)/48000; dur=max(12.0,min(55.0,vdur+3.0)); sr=48000
    if STYLE=="stock":   # 8 с человек, 8 с без людей, 5 с упаковка; голос должен закончиться к 18-й секунде
        if vdur>17.4 and not vf:   # чуть ускоряем речь (готовый голос уже ускорен — не трогаем) (без изменения тона), не больше чем на 12 %
            k=min(1.12,vdur/17.4); os.makedirs("/tmp/reel",exist_ok=True)
            with wave.open("/tmp/reel/v_in.wav","wb") as w: w.setnchannels(1); w.setsampwidth(2); w.setframerate(48000); w.writeframes((np.clip(voice,-1,1)*32767).astype(np.int16).tobytes())
            subprocess.run(["ffmpeg","-y","-loglevel","error","-i","/tmp/reel/v_in.wav","-af","atempo=%.3f"%k,"-ar","48000","-ac","1","-f","s16le","/tmp/reel/v_out.raw"],check=True)
            voice=np.frombuffer(open("/tmp/reel/v_out.raw","rb").read(),np.int16).astype(np.float32)/32767; vdur=len(voice)/48000; print("Голос ускорен в %.2f раза"%k)
        dur=max(21.0,0.6+vdur+3.0)   # человек 8 с, без людей 8 с, упаковка 5 с (решение владельца 24.11.2026)
    m,_=music(dur); mix=m*0.10; st=int(0.6*sr); mix[st:st+len(voice)]+=voice[:max(0,len(mix)-st)]*0.95
    mix=np.clip(mix,-1,1)
    os.makedirs("/tmp/reel",exist_ok=True)
    with wave.open("/tmp/reel/a.wav","wb") as w: w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr); w.writeframes((mix*32767).astype("<i2").tobytes())
    VOICE_NOW[0]=voice.copy()
    if STYLE=="stock": return render_stock(o,voice,dur,sr)
    if STYLE in ("infographic","mascot"):
        return render_new(o,voice,dur,sr)
    # картинки
    card=Image.open(os.path.join(ROOT,img_rel)).convert("RGB")
    logo=Image.open(os.path.join(ROOT,"brand","aseptica_logo_white.png"))
    lw=420; logo=logo.resize((lw,int(logo.height*lw/logo.width)),Image.LANCZOS)
    bg=Image.new("RGB",(1,256))
    c1=tuple(min(255,int(v*1.0+40)) for v in color); c2=tuple(int(v*0.55) for v in color)
    for y in range(256): bg.putpixel((0,y),tuple(int(a+(b-a)*y/255) for a,b in zip(c1,c2)))
    bg=bg.resize((W,H)).convert("RGBA")
    lines=(o["lines"]+["","",""])[:3]; nfr=int(dur*FPS); segs=[0.0,0.30,0.62,0.86]  # доли: надпись 1, 2, 3, финал
    tf=F("Black",76); fpath="/tmp/reel/f%05d.jpg"
    for fi in range(nfr):
        tt=fi/FPS; x=tt/dur; im=bg.copy(); d=ImageDraw.Draw(im)
        im.alpha_composite(logo,((W-lw)//2,90))
        # карточка поста с медленным приближением
        z=1.0+0.06*x; cw=int(900*z); ch=int(cw*card.height/card.width)
        c=card.resize((cw,ch),Image.BILINEAR)
        top=760-int(40*z); sh=Image.new("RGBA",(cw+60,ch+60),(0,0,0,0)); ImageDraw.Draw(sh).rounded_rectangle([30,40,cw+30,ch+30],40,fill=(0,0,0,90))
        im.alpha_composite(sh.filter(ImageFilter.GaussianBlur(18)),((W-cw)//2-30,top-30))
        m_=Image.new("L",(cw,ch),0); ImageDraw.Draw(m_).rounded_rectangle([0,0,cw-1,ch-1],36,fill=255)
        im.paste(c,((W-cw)//2,top),m_)
        # надписи
        idx=0 if x<segs[1] else 1 if x<segs[2] else 2 if x<segs[3] else 3
        if idx<3 and lines[idx]:
            a=ease((x-segs[idx])/0.05); off=int((1-a)*60)
            L=wrap(d,lines[idx],tf,W-140); y0=300+off
            for ln in L:
                tw=d.textlength(ln,font=tf); d.text(((W-tw)/2,y0),ln,font=tf,fill=(255,255,255,int(255*a))); y0+=92
        else:
            a=ease((x-segs[3])/0.05); txt="Aseptica — забота о глазах"; f2=F("Bold",58); tw=d.textlength(txt,font=f2)
            d.text(((W-tw)/2,330),txt,font=f2,fill=(255,255,255,int(255*a)))
            f3=F("Medium",36); s="Перед применением прочитайте инструкцию"; tw=d.textlength(s,font=f3); d.text(((W-tw)/2,430),s,font=f3,fill=(255,255,255,int(235*a)))
        im.convert("RGB").save(fpath%fi,quality=88)
    finish(o,fpath,dur)
def finish(o,fpath,dur):
    stamp=datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d-%H%M")
    rel=("reels/samples/%s_%s.mp4"%(STYLE,stamp)) if SAMPLE else ("reels/reel_%s.mp4"%stamp)
    os.makedirs(os.path.join(ROOT,os.path.dirname(rel)),exist_ok=True)
    subprocess.run(["ffmpeg","-y","-loglevel","error","-framerate",str(FPS),"-i",fpath,"-i","/tmp/reel/a.wav","-c:v","libx264","-preset","veryfast","-crf","21",
                    "-pix_fmt","yuv420p","-c:a","aac","-b:a","160k","-ar","48000","-shortest","-movflags","+faststart",os.path.join(ROOT,rel)],check=True)
    for f in os.listdir("/tmp/reel"):
        if f.startswith("f"): os.remove("/tmp/reel/"+f)
    ik=img_rel; tags=(pack.get("hashtags_ru","")+" "+pack.get("hashtags_extra",{}).get("/".join(ik.split("/")[-2:]),"")).strip()
    caption=o["caption"].strip()+"\n\n"+footer+"\n\n"+tags
    vrel=None
    if VOICE_NOW[0] is not None:   # сохраняем голос, чтобы при переделке видео не тратить озвучку
        vrel="reels/voices/%s.ogg"%stamp; os.makedirs(os.path.join(ROOT,"reels","voices"),exist_ok=True)
        (np.clip(VOICE_NOW[0],-1,1)*32767).astype(np.int16).tofile("/tmp/vsave.raw")
        subprocess.run(["ffmpeg","-y","-loglevel","error","-f","s16le","-ar","48000","-ac","1","-i","/tmp/vsave.raw","-c:a","libopus","-b:a","48k",os.path.join(ROOT,vrel)],check=True)
    info={"voice_file":vrel,"created":stamp,"title":title,"video_url":RAW+rel,"caption":caption,"caption_raw":o["caption"],"voice_text":o["voice"],"lines":o["lines"],
          "warning":o.get("warning",""),"used":False,"slot":n}
    if SAMPLE:
        json.dump(info,open(os.path.join(ROOT,"reels","samples","%s_latest.json"%STYLE),"w",encoding="utf-8"),ensure_ascii=False,indent=1)
        print("OK sample",rel); return
    json.dump(info,open(os.path.join(ROOT,"reels","latest.json"),"w",encoding="utf-8"),ensure_ascii=False,indent=1)
    state["counter"]=n+1
    if not REQ.get("topic"): state["day"]=(datetime.datetime.now(datetime.timezone.utc)+datetime.timedelta(hours=6)).strftime("%Y-%m-%d")
    if isP: state["p"]=state.get("p",0)+1
    else: state["t"]=state.get("t",0)+1
    state["history"]=(state.get("history",[])+[{"slot":n,"file":rel,"title":title}])[-30:]
    json.dump(state,open(statef,"w"),ensure_ascii=False,indent=1)
    # храним последние 12 роликов
    vids=sorted(f for f in os.listdir(os.path.join(ROOT,"reels")) if f.endswith(".mp4"))
    for f in vids[:-12]: os.remove(os.path.join(ROOT,"reels",f))
    print("OK",rel,round(dur,1),"сек")
if __name__=="__main__":
    try: main()
    except Exception as e:
        json.dump({"error":str(e)[:800],"time":datetime.datetime.now(datetime.timezone.utc).isoformat()},open(os.path.join(ROOT,"reels","last_error.json"),"w"),ensure_ascii=False,indent=1)
        print("ERROR",e); sys.exit(1)
