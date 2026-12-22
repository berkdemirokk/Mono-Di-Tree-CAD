"""Sartoria CAD command surface. Local only, no machine or UI control."""
import json
from pathlib import Path
import shlex
import sys
import click
from . import __version__
from . import core as api


def show(cmd, data):
    if cmd in ("inspect","open"):
        print(f"{data['model']}   ·   {data['pathCount']} yol   ·   {data['closedCount']} kapalı   ·   mm")
        print("Noktaların kapsadığı en ve boy")
        for p in data["pieces"][:25]:
            if p["widthMm"] is None:
                continue
            print(f"  {p['name'][:37]}  {p.get('layer') or ''}  {p['widthMm']:.3f} × {p['heightMm']:.3f}   " +
                  ("kapalı" if p["closed"] else "açık"))
        if data["pathCount"]>25:
            print("Tüm yollar için --json kullanın.")
        if data['format']=='dxf':
            print("Yardımcı çizgiler de yol olarak görünür. Bu sayı kesim adedi vermez.")
        if data.get("warnings"):
            print(f"{len(data['warnings'])} uyarı var. Ayrıntılar --json çıktısında.")
    elif cmd=="models":
        for m in data['models']:
            print(f"  {m['code']:19} {m['label']}  ·  {', '.join(map(str,m['sizes']))}")
    elif cmd=="match":
        print(f"{data['model']}  ·  EUR {data['size']}  ·  {data['templates']} şablon  ·  {data['quantity']} kesim adedi")
        print(f"{data['pairs']} NET/CUT çifti, {data['paths']} yol ve {data['vertices']} nokta eşleşti.")
        print(f"En büyük sayısal fark {data['maxDeltaMm']:.4g} mm. Kayıt bağı {data['manifest']}.")
        for p in data['cutList']:
            print(f"  {p['id']}  {p['name']}  ×{p['quantity']}  {p['method']}  {p.get('material') or ''}")
        print(data['limits'])
    elif cmd=="report":
        print(f"{data['model']}  ·  {data['revision']}  ·  {data['version']}")
        print("Geçmiş çalışma kaydı. Açık çizimde yeniden hesaplanmadı.")
        for row in data["checks"]:
            print(f"  {row['size']}   {row['check']:24}  {row['status']}")
        print("Fiziksel prova ve üretim onayı ayrıdır.")
    elif cmd=="photo-preview":
        print(f"Fotoğraf · {data['widthPx']} × {data['heightPx']} piksel")
    elif cmd in ("photo-series", "photo-marker", "photo-review"):
        for job in data.get("jobs", [data]):
            print(f"EUR {job['size']}  ·  {job['quantity']} parça  ·  {job['folder']}")
        print("Kâğıt numunesi. Plottera gönderilmedi.")
    elif cmd=="sample":
        print(f"Numune klasörü  {data['folder']}")
        print("Numune çalışması. Üretim onayı yok.")
    elif cmd=="preview":
        print(data.get("preview") or data.get("message") or str(data))
        print("Önizleme. Çizim değiştirilmedi.")
    else:
        print(json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False))


def result(ctx, data):
    if ctx.obj['json']:
        print(json.dumps(dict(ok=True,command=ctx.info_name,productionApproved=False,data=data),
                         ensure_ascii=False,allow_nan=False,separators=(",",":")))
    else:
        show(ctx.info_name,data)


@click.group(invoke_without_command=True, context_settings={"help_option_names":["-h","--help"]})
@click.option("--json","as_json",is_flag=True,help="Makine için tek JSON yanıtı.")
@click.version_option(__version__,prog_name="cli-anything-sartoria")
@click.pass_context
def cli(ctx,as_json):
    """Sartoria CAD ve Kalıp Atölyesi. Ölçü, çizim, denetim ve ayrı numune."""
    ctx.ensure_object(dict)
    ctx.obj["json"]=as_json
    if ctx.invoked_subcommand is None:
        if as_json:
            raise click.UsageError("Bir işlem seçin. Örnek: --json doctor")
        ctx.invoke(repl)


@cli.command("recover-copy")
@click.argument("source",type=click.Path(path_type=Path))
@click.argument("destination",type=click.Path(path_type=Path))
@click.pass_context
def recover_copy(ctx,source,destination):
    """Eski TCAD için yeni bir klasöre arşiv ve inceleme kopyası yaz."""
    from .legacy import recover_copy as recover
    result(ctx,recover(source,destination))


@cli.command()
@click.pass_context
def demo(ctx):
    """Hazır asimetrik dosyada 140 × 80 mm gövdeyi ve 50 mm çizgiyi oku."""
    data=api.inspect(api.SAHA/"mobile-asymmetric.tcad")
    if ctx.obj["json"]:
        result(ctx,data)
    else:
        show("inspect",data)


@cli.command()
@click.argument("path",type=click.Path(path_type=Path))
@click.option("--profile",type=click.Choice(["iphone","windows"]),default="iphone")
@click.pass_context
def saha(ctx,path,profile):
    """140 × 80 mm sol omuz TCAD veya A4 denemesi. PDF için --profile windows ya da iphone."""
    import os
    import subprocess
    p=api.local_file(path,(".tcad",".pdf"),16)
    stamp=api.digest(p)
    windows = profile=="windows" and p.suffix.lower()==".pdf"
    app=api.SAHA/("windows_check.py" if windows else "saha.py")
    check=subprocess.run([sys.executable,"-B","-P","-X","utf8",str(app),str(p)],
        env={**os.environ,"PYTHONPATH":str(api.BASE/"runtime/pdf-site"),"PYTHONNOUSERSITE":"1"},
        cwd=api.BASE,capture_output=True,encoding="utf8",timeout=40)
    if check.returncode or api.digest(p)!=stamp:
        raise ValueError((check.stdout or check.stderr).strip()[:300] or "Dosya değişti.")
    result(ctx,dict(test="Sol omuz 140 × 80 mm",message=check.stdout.strip(),
                    digitalOnly=True,physicalTest=False,sha256=stamp,profile=profile,
                    checkerSha256=api.digest(app)))


@cli.command()
@click.pass_context
def doctor(ctx):
    """Yerel bileşenlerin varlığını göster."""
    from .atolye import PYTHON
    files={"dotnet":api.DOTNET,"bridge":api.DLL,"python":PYTHON,
           "atolye":api.WORKSPACE/"tools/kalip_atolye/atolye.py",
           "patternRules":api.WORKSPACE/"BOOK_PATTERN_POLICY.json",
           "sizes":api.WORKSPACE/"NEW_MODEL_BODY_STANDARD.json",
           "fabric":api.WORKSPACE/"FABRIC_PATTERN_POLICY.json"}
    seen={k:Path(v).is_file() for k,v in files.items()}
    result(ctx,dict(components=seen,allPresent=all(seen.values()),version=__version__,
                    cadAvailable=seen["bridge"] and seen["dotnet"],upstream=api.UPSTREAM,
                    productionCommands=False,commands=sorted(cli.commands)))


@cli.command()
@click.pass_context
def models(ctx):
    """Yerel model kodlarını, bedenleri ve --json ile seçenekleri göster."""
    from .atolye import catalog
    result(ctx,catalog(api.WORKSPACE))


@cli.command()
@click.argument("path",type=click.Path(path_type=Path))
@click.option("--unit",type=click.Choice(["mm","cm","in"]),help="DXF birimi. Başlık belirsizse açıkça belirtin.")
@click.option("--coordinates",is_flag=True,help="JSON çıktısına tüm noktaları ekle.")
@click.pass_context
def inspect(ctx,path,unit,coordinates):
    """TCAD veya DXF dosyasını gerçek .NET okuyucusuyla incele."""
    result(ctx,api.inspect(path,unit,coordinates))


@cli.command("sheet-review")
@click.argument("pattern",type=click.Path(path_type=Path))
@click.argument("drawing",type=click.Path(path_type=Path))
@click.argument("destination",type=click.Path(path_type=Path))
@click.pass_context
def sheet_review(ctx,pattern,drawing,destination):
    """Kayıtlı Atölye paftasını yeni bir TCAD inceleme klasörüne aktar."""
    from .review import create
    result(ctx,create(pattern,drawing,destination))


@cli.command()
@click.argument("pattern",type=click.Path(path_type=Path))
@click.argument("drawing",type=click.Path(path_type=Path))
@click.pass_context
def match(ctx,pattern,drawing):
    """Aynı Atölye paftasının kalip.json ve kalip.dxf dosyalarını karşılaştır."""
    result(ctx,api.match(pattern,drawing))


@cli.command()
@click.argument("path",type=click.Path(path_type=Path))
@click.pass_context
def report(ctx,path):
    """2.2.1, 2.3.0 veya 2.3.1 C# denetim kaydını oku."""
    answer=api.backend('report',api.local_file(path,(".json",),16))
    answer.update(historical=True,recalculated=False)
    result(ctx,answer)


@cli.command()
@click.argument("path",type=click.Path(path_type=Path))
@click.argument('text')
@click.option('--piece',help='Seçili parça kimliği.')
@click.pass_context
def preview(ctx,path,text,piece):
    """Türkçe bir komutu TCAD üzerinde değiştirmeden önizle. Birimi yazın."""
    answer=api.backend('preview',api.local_file(path,(".tcad",)),text,*([piece] if piece else []))
    if not answer.get('planned'):
        raise ValueError(answer.get('message') or 'Komut planlanamadı.')
    result(ctx,answer)


@cli.command()
@click.argument("model")
@click.option("--size","sizes",type=int,multiple=True,required=True,help="EUR bedeni. Seri için tekrarlayın.")
@click.option("--value","values",multiple=True,help="Model ölçüsü. Anahtar=değer şeklinde girin.")
@click.pass_context
def sample(ctx,model,sizes,values):
    """Mevcut Atölye motoruyla yeni klasöre numune oluştur. Baskı yapmaz."""
    from .atolye import sample as draw
    result(ctx,draw(api.WORKSPACE,model,list(sizes),list(values)))


@cli.command("photo-preview")
@click.argument("photo", type=click.Path(path_type=Path))
@click.pass_context
def photo_preview(ctx, photo):
    """Analizde kullanılan fotoğrafın yönlendirilmiş önizlemesini oku."""
    from .photo_source import photo_preview as preview
    result(ctx, preview(photo))


@cli.command("photo-review")
@click.argument("photo", type=click.Path(path_type=Path))
@click.option("--size", type=click.IntRange(32,62), required=True)
@click.option("--out", type=click.Path(path_type=Path), required=True)
@click.pass_context
def photo_review(ctx, photo, size, out):
    """Kayıtlı referansın EUR 36 kalıbını yerel CAD incelemesi için oluştur."""
    from .reference_photo import run_reference
    result(ctx, run_reference(photo, size, out))


@cli.command("photo-series")
@click.argument("photo", type=click.Path(path_type=Path))
@click.option("--sizes", required=True, help="Virgülle ayrılmış EUR bedenleri, örneğin 36,38,40.")
@click.option("--length-mm", type=click.IntRange(200,2000), required=True)
@click.option("--width-mm", type=click.IntRange(300,3200), required=True)
@click.option("--sets", type=click.IntRange(1,10), default=1, show_default=True)
@click.option("--out", type=click.Path(path_type=Path), required=True)
@click.pass_context
def photo_series(ctx, photo, sizes, length_mm, width_mm, sets, out):
    """Her beden için ayrı, ölçü tablosuna bağlı kâğıt pastalı hazırla."""
    from .marker import run_series
    tokens = [token.strip() for token in sizes.split(",")]
    if not all(len(token)==2 and token.isascii() and token.isdigit() for token in tokens):
        raise click.BadParameter("EUR bedenlerini 36,38 gibi girin.")
    result(ctx,run_series(photo, [int(token) for token in tokens], length_mm, width_mm, sets, out))


@cli.command("marker-profile")
@click.argument("jobs", nargs=-1, required=True, type=click.Path(path_type=Path, exists=True, file_okay=False))
@click.option("--profile", required=True, type=click.Path(path_type=Path, exists=True, dir_okay=False))
@click.pass_context
def marker_profile(ctx, jobs, profile):
    """Mevcut PLT paftalarının biçimini, çizim birimini ve boyutlarını yerel profille karşılaştır."""
    from .profile_review import review_profile
    result(ctx, review_profile(profile, jobs))


@cli.command("edited-marker")
@click.argument("job_folder", type=click.Path(path_type=Path, exists=True, file_okay=False))
@click.argument("edited_tcad", type=click.Path(path_type=Path, exists=True, dir_okay=False))
@click.option("--out", type=click.Path(path_type=Path), required=True)
@click.pass_context
def edited_marker(ctx, job_folder, edited_tcad, out):
    """Düzenlenmiş CAD kalıbından ayrı bir kâğıt pastalı hazırla."""
    from .edited_marker import create
    result(ctx, create(job_folder, edited_tcad, out))


@cli.command("marker-page-cad")
@click.argument("job_folder", type=click.Path(path_type=Path))
@click.option("--page", type=click.IntRange(min=1), required=True)
@click.option("--out", type=click.Path(path_type=Path), required=True)
@click.pass_context
def marker_page_cad(ctx, job_folder, page, out):
    """Bir pastal paftasını yerleşimini koruyarak yeni bir CAD projesine aktar."""
    from .marker_page import create
    result(ctx, create(job_folder, page, out))


@cli.command("photo-marker")
@click.argument("photo", type=click.Path(path_type=Path))
@click.option("--size", type=click.IntRange(32,62), required=True)
@click.option("--length-mm", type=click.IntRange(200,2000), required=True)
@click.option("--width-mm", type=click.IntRange(300,3200), required=True)
@click.option("--sets", type=click.IntRange(1,10), default=1, show_default=True)
@click.option("--sheet", type=click.Path(path_type=Path, file_okay=False, exists=True))
@click.option("--out", type=click.Path(path_type=Path), required=True)
@click.option("--component", type=click.Choice(["ceket","pantolon"]), help="Kayıtlı takımın kesilecek bileşeni.")
@click.pass_context
def photo_marker(ctx, photo, size, length_mm, width_mm, sets, sheet, out, component):
    """Fotoğraftan doğrulanmış kaynağa bağlı 1:1 kâğıt pastalı hazırla."""
    from .marker import run_marker
    result(ctx,run_marker(photo, size, length_mm, width_mm, sets, sheet, out, component=component))


def run(argv):
    json_mode="--json" in argv
    if json_mode:
        argv=["--json"]+[t for t in argv if t!="--json"]
    try:
        cli.main(args=argv,prog_name="cli-anything-sartoria",standalone_mode=False)
        return 0
    except (Exception,KeyboardInterrupt) as exc:
        message = exc.format_message() if isinstance(exc,click.ClickException) else str(exc)
        if isinstance(exc,(KeyError,IndexError,TypeError,AttributeError)):
            message="Eksik veya uyumsuz veri. " + message
        if json_mode:
            print(json.dumps(dict(ok=False,productionApproved=False,error=message or "İşlem durdu."),
                             ensure_ascii=False))
        else:
            click.echo("İşlem durdu. "+message,err=True)
        return 2


@cli.command()
@click.pass_context
def repl(ctx):
    """Etkileşimli komut oturumu. Çıkış için exit yazın."""
    if ctx.obj["json"]:
        raise click.UsageError("Oturum için --json kullanmayın.")
    from .utils.repl_skin import ReplSkin
    skin=ReplSkin('sartoria',version=__version__,history_file="")
    session=None
    if sys.stdin.isatty() and sys.stdout.isatty():
        from prompt_toolkit import PromptSession
        from prompt_toolkit.history import InMemoryHistory
        session=PromptSession(history=InMemoryHistory(),style=skin.get_prompt_style())
    skin.section("Sartoria CAD   /   Kalıp Atölyesi")
    skin.help({k:v.get_short_help_str(83) for k,v in cli.commands.items() if k!="repl"})
    print('İlk deneme için demo, model listesi için models yazın.')
    print('open "dosya.tcad" ile seçin. inspect ve preview seçili dosyayla çalışır. Çıkış için exit.')
    opened=None
    while True:
        try:
            text=skin.get_input(session,project_name=opened.name if opened else "")
            if not text or not text.strip():
                continue
            args=shlex.split(text,posix=False)
            args=[x[1:-1] if len(x)>1 and x[0]==x[-1] and x[0] in ('"',"'") else x for x in args]
            if args[0] in ("exit","quit","çıkış"):
                break
            if args[0] in ("help","yardım"):
                args=["--help"]
            aliases={"modeller":"models","incele":"inspect","rapor":"report",
                     "eşleştir":"match","karsilastir":"match","numune":"sample",
                     "önizle":"preview","örnek":"demo","aç":"open"}
            args[0]=aliases.get(args[0],args[0])
            if args[0]=="open":
                if len(args)!=2:
                    raise ValueError("open dosya.tcad")
                opened=None
                candidate=api.local_file(args[1],(".tcad",".dxf"))
                data=api.inspect(candidate)
                opened=candidate
                show("open",data)
                continue
            if args[0]=="close":
                opened=None
                continue
            if [x for x in args if x!="--json"] in ([], ["repl"]):
                continue
            if opened and args[0] in ("inspect","preview") and (len(args)==1 or args[1].startswith("-") or args[0]=="preview"):
                args.insert(1,str(opened))
            run(args)
        except EOFError:
            break
        except KeyboardInterrupt:
            continue
        except Exception as exc:
            skin.error(str(exc))
    print("Oturum kapandı.")


def main():
    return run(sys.argv[1:])
