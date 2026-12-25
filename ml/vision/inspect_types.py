import modal
app=modal.App("houmti-inspect")
img=modal.Image.debian_slim(python_version="3.11").pip_install("huggingface_hub","pyarrow","pillow").env({"HF_HUB_DISABLE_PROGRESS_BARS":"1"})
vol=modal.Volume.from_name("houmti-vision")
@app.function(image=img,timeout=3600,cpu=4,memory=8192,volumes={"/vol":vol})
def go(repo):
    import json,glob,os,collections,random,io,zipfile,contextlib,time,traceback
    from huggingface_hub import snapshot_download
    from PIL import Image,ImageDraw
    short=repo.split("/")[1];log=io.StringIO();t0=time.time();random.seed(0);os.makedirs("/vol/inspect",exist_ok=True)
    def P(*a): print(*a,file=log)
    def sheet(items):
        M=Image.new("RGB",(1500,900))
        for k,(im,bx) in enumerate(items[:15]):
            im=im.convert("RGB");g=ImageDraw.Draw(im);t=max(2,im.width//150)
            for l,(x,y,w,h) in bx:
                g.rectangle([x,y,x+max(1,w),y+max(1,h)],outline="red",width=t);g.text((x,max(0,y-im.width//22)),str(l),fill="yellow",font_size=max(10,im.width//22))
            M.paste(im.resize((300,300)),(k%5*300,k//5*300))
        M.save(f"/vol/inspect/{short}.jpg","JPEG",quality=75)
    def coco(d,opener,name):
        n={c["id"]:c["name"] for c in d["categories"]};A=collections.defaultdict(list)
        for a in d["annotations"]: A[a["image_id"]].append((n[a["category_id"]],a["bbox"]))
        P(name,"images",len(d["images"]),"boxes",len(d["annotations"]),collections.Counter(n[a["category_id"]] for a in d["annotations"]).most_common(40),d["images"][0])
        if not os.path.exists(f"/vol/inspect/{short}.jpg"):
            it=[]
            for i in random.sample(d["images"],min(40,len(d["images"]))):
                with contextlib.suppress(Exception): it.append((opener(i["file_name"]),A[i["id"]]))
            if it: sheet(it)
    try:
        r=snapshot_download(repo,repo_type="dataset",max_workers=32,local_dir="/tmp/d")
        files={os.path.relpath(p,r):p for p in glob.glob(r+"/**/*",recursive=True) if os.path.isfile(p)}
        P("####",repo,len(files),"files",round(sum(os.path.getsize(p) for p in files.values())/1e9,2),"GB",round(time.time()-t0),"s",collections.Counter((os.path.dirname(f),os.path.splitext(f)[1]) for f in files).most_common(14))
        base={os.path.basename(f):p for f,p in files.items()}
        for f,p in files.items():
            if f.endswith((".yaml",".yml",".md")): P(f,open(p,errors="replace").read()[:1500])
            if f.endswith(".json"):
                d=json.load(open(p))
                if isinstance(d,dict) and "annotations" in d and "images" in d: coco(d,lambda n:Image.open(base[os.path.basename(n)]),f)
                else: P(f,type(d).__name__,str(d)[:300])
            if f.endswith(".zip"):
                z=zipfile.ZipFile(p);N=z.namelist();s={os.path.basename(x):x for x in N};P(f,len(N),collections.Counter((os.path.dirname(n),os.path.splitext(n)[1]) for n in N).most_common(8))
                for n in N:
                    if n.endswith((".yaml","README.txt")): P(n,z.read(n)[:700].decode(errors="replace"))
                    if n.endswith(".json"): coco(json.loads(z.read(n)),lambda q:Image.open(io.BytesIO(z.read(s[os.path.basename(q)]))),n)
            if f.endswith(".parquet"):
                import pyarrow.parquet as pq
                pf=pq.ParquetFile(p);P(f,pf.metadata.num_rows,str(pf.schema_arrow)[:500])
        L=[f for f in files if f.endswith(".txt") and "label" in f]
        if L:
            P("txt labels",len(L),"classes",collections.Counter(x.split()[0] for l in L for x in open(files[l]) if x.strip()).most_common(40))
            it=[]
            for l in random.sample(L,min(30,len(L))):
                q=next((base[os.path.basename(l)[:-4]+e] for e in (".jpg",".png",".JPG",".jpeg") if os.path.basename(l)[:-4]+e in base),None)
                if q:
                    im=Image.open(q);W,H=im.size;it.append((im,[(v[0],((float(v[1])-float(v[3])/2)*W,(float(v[2])-float(v[4])/2)*H,float(v[3])*W,float(v[4])*H)) for v in (x.split() for x in open(files[l])) if len(v)==5]))
            sheet(it)
        # keep one zip per dataset for training
        os.makedirs("/vol/raw",exist_ok=True)
        with zipfile.ZipFile("/tmp/o.zip","w") as z:
            for f,p in files.items():
                if not f.startswith(".cache"): z.write(p,f)
        import shutil;shutil.copy("/tmp/o.zip",f"/vol/raw/{short}.zip")
    except Exception: P(traceback.format_exc()[-1500:])
    open(f"/vol/inspect/{short}.txt","w").write(log.getvalue());vol.commit()
