"""Atualização local do VenoreBot original. Não requer administrador ou download."""
from pathlib import Path
import hashlib, os, subprocess, sys, shutil, tempfile, json, datetime
from tkinter import Tk, filedialog, messagebox

BASE=Path(__file__).resolve().parent
PAYLOAD=BASE/'correcao'
FILES=('app.py','vision.py','painel.py','labels.json','core.py','tests/test_core.py','teste_menus.py','route.py')
def valid(p):
    try:
        return (all((p/k).is_file() for k in ('app.py','vision.py','core.py','config.json','.venv/Scripts/python.exe'))
                and 'class Controller:' in (p/'core.py').read_text(encoding='utf-8-sig')
                and 'VenoreBot' in (p/'app.py').read_text(encoding='utf-8-sig'))
    except (OSError,ValueError): return False

def paths():
    home=Path.home()
    locations=[BASE,BASE.parent,BASE.parent.parent,home/'Downloads',home/'Desktop',home/'Documents',home/'OneDrive'/'Desktop',home/'OneDrive'/'Documents',Path('C:/VenoreBot')]
    seen=set()
    for folder in locations:
        try:
            if not folder.is_dir(): continue
            opts=[folder]
            for sub in folder.glob('*[Vv]enore*'):
                if sub.is_dir(): opts.extend([sub,sub/'VenoreBot'])
            for p in opts:
                if p not in seen and valid(p):
                    seen.add(p); yield p
        except OSError: pass

def digest(p): return hashlib.sha256(p.read_bytes()).hexdigest()

def update(p,check=True):
    if not valid(p): raise ValueError("Selecione a pasta original do VenoreBot com ABRIR.bat e .venv.")
    if (p/'diagnostics.py').exists():
        raise ValueError("Esta instalação foi evoluída para 0.7. O payload 0.6 é antigo e não será aplicado. Use ABRIR.bat.")
    for name in FILES:
        src=PAYLOAD/Path(name).name
        if src.suffix=='.py': compile(src.read_bytes(),name,'exec')
        else: json.loads(src.read_text())
        if (p/name).is_symlink(): raise ValueError("Arquivo com link simbólico. Atualização interrompida.")
    if all((p/n).is_file() and digest(p/n)==digest(PAYLOAD/Path(n).name) for n in FILES): return None
    temp=Path(tempfile.mkdtemp(prefix='backup_antes_06_',dir=p))
    if (p/'tests').is_symlink(): raise ValueError('Pasta de testes com link.')
    (temp/'tests').mkdir()
    (p/'tests').mkdir(exist_ok=True)
    for name in FILES:
        if (p/name).exists(): shutil.copy2(p/name,temp/name)
    changed=[]
    try:
        for name in FILES:
            new=temp/(name+'.novo')
            shutil.copyfile(PAYLOAD/Path(name).name,new)
            os.replace(new,p/name)
            changed.append(name)
        if check:
            subprocess.run([str(p/'.venv/Scripts/python.exe'),'-B','-c',
                'import app, painel, vision; assert len(painel.MASKS)==22'],cwd=p,check=True,timeout=40)
    except Exception:
        for name in changed:
            if (temp/name).exists(): shutil.copy2(temp/name,p/name)
            else: (p/name).unlink(missing_ok=True)
        raise
    return temp

def main():
    root=Tk(); root.withdraw()
    root.attributes('-topmost',True)
    try:
        matches=list(paths())
        if len(matches)==1:
            dest=matches[0]
        else:
            folder=filedialog.askdirectory(title='Selecione a pasta antiga que contém ABRIR.bat',mustexist=True)
            if not folder: return
            dest=Path(folder)
            if not valid(dest) and valid(dest/'VenoreBot'): dest=dest/'VenoreBot'
        backup=update(dest)
        print('VenoreBot 0.6:',dest)
        if backup: print('Backup:',backup)
        root.destroy()
    except Exception as exc:
        messagebox.showerror('VenoreBot',f'Não foi possível concluir a atualização.\n{exc}')
        root.destroy(); return 1
    return subprocess.call([str(dest/'.venv/Scripts/python.exe'),str(dest/'app.py')],cwd=dest)
if __name__=='__main__': sys.exit(main())
