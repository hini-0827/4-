set -e
# Linux에서 Windows용 묶음을 만든다. 필요: bash curl unzip, pip install zstandard pillow ziglang
cd "$(dirname "$0")"; ROOT=$PWD; O=dist/4대보험고지내역; rm -rf dist; mkdir -p $O/runtime dl/wh
[ -s dl/repodata.json ] || curl -sfL -o dl/repodata.json https://conda.anaconda.org/conda-forge/win-64/current_repodata.json
[ -n "$(ls dl/wh)" ] || pip download -q --no-deps --platform win_amd64 --platform any --only-binary=:all: --python-version 3.12 -d dl/wh \
  playwright==1.66.1 PySide6_Essentials==6.12.1 shiboken6==6.12.1 greenlet openpyxl xlrd et_xmlfile pyee typing_extensions
B=https://conda.anaconda.org/conda-forge/win-64
for f in python-3.12.16-hb12b558_0_cpython openssl-3.6.5-hf411b9b_0 libffi-3.7.0-h3d046cb_1 libzlib-1.3.2-h6590445_4 bzip2-1.0.8-h0ad9c76_10 liblzma-5.8.5-h6590445_0 libexpat-2.11.0-h5461014_0 libsqlite-3.55.0-h6990d8e_100 vc14_runtime-14.52.37029-h0e191be_46 ucrt-10.0.28000.0-h57928b3_0; do
 [ -s dl/$f.conda ] || curl -sfL -o dl/$f.conda $B/$f.conda
 python3 - "$f" "$O/runtime" <<'P'
import sys, json, hashlib, zipfile, io, tarfile, zstandard
f, out = sys.argv[1:]; d=json.load(open('dl/repodata.json')); meta={**d['packages'],**d['packages.conda']}[f+'.conda']
raw=open(f'dl/{f}.conda','rb').read(); assert hashlib.sha256(raw).hexdigest()==meta['sha256'], f
z=zipfile.ZipFile(io.BytesIO(raw)); n=[x for x in z.namelist() if x.startswith('pkg-')][0]
t=tarfile.open(fileobj=io.BytesIO(zstandard.ZstdDecompressor().stream_reader(io.BytesIO(z.read(n))).read()))
t.extractall(out, filter='data')
P
done
cd $O/runtime
cp -n Library/bin/*.dll . ; for p in $ROOT/dl/wh/*.whl; do unzip -qo $p -d Lib/site-packages; done
rm -rf Library include libs Tools Scripts share info conda-meta tcl DLLs/_test* DLLs/tcl* DLLs/tk* DLLs/_tkinter* Lib/{test,idlelib,tkinter,ensurepip,lib2to3,turtledemo,pydoc_data} *.pdb
find . -name '*.pdb' -delete -o -name '*.pyi' -delete
cd Lib/site-packages/PySide6
ls | grep -vE '^(__init__.py|_.*\.py|Qt(Core|Gui|Widgets)\.pyd|Qt6(Core|Gui|Widgets)\.dll|pyside6\.abi3\.dll|msvcp.*|vcruntime.*|concrt.*|plugins|translations|support|opengl32sw.dll)$' | xargs rm -rf
rm -f opengl32sw.dll; (cd plugins; ls | grep -vE '^(platforms|styles|imageformats)$' | xargs rm -rf; find imageformats -type f ! -name 'qico*' ! -name 'qjpeg*' -delete; find platforms -type f ! -name 'qwindows.dll' ! -name 'qoffscreen.dll' -delete)
(cd translations; find . -type f ! -name 'qtbase_ko.qm' -delete)
cd $ROOT
cp -r app $O/app; find $O -name __pycache__ -type d -prune -exec rm -rf {} +; cp 사용법.txt $O/; sed -i '1s/^/\xEF\xBB\xBF/;s/$/\r/' $O/사용법.txt
python3 - <<'P'
from PIL import Image, ImageDraw
im=Image.new('RGBA',(256,256)); d=ImageDraw.Draw(im)
d.rounded_rectangle((8,8,248,248),52,fill='#F7C6D9'); d.rounded_rectangle((66,46,190,210),14,fill='white')
for y in (78,102): d.rounded_rectangle((88,y,168,y+10),5,fill='#EBC3D3')
d.line((128,126,128,178),fill='#B8487A',width=16); d.polygon([(98,158),(158,158),(128,194)],fill='#B8487A')
im.save('app.ico',sizes=[(s,s) for s in (16,24,32,48,64,128,256)])
P
cp app.ico $O/app/app.ico
cat > launch.c <<'C'
#include <windows.h>
#include <wchar.h>
int WINAPI wWinMain(HINSTANCE a, HINSTANCE b, PWSTR args, int n) {
  static wchar_t dir[32768], exe[32768], cmd[32768]; GetModuleFileNameW(NULL, dir, 32768);
  wchar_t *s = wcsrchr(dir, L'\\'); if (s) *s = 0;
  swprintf(exe, 32768, L"%ls\\runtime\\pythonw.exe", dir);
  if (GetFileAttributesW(exe) == INVALID_FILE_ATTRIBUTES) {
    MessageBoxW(NULL, L"압축을 모두 푼 뒤 그 폴더에서 실행해 주세요.", L"4대보험 고지내역 받기", MB_ICONWARNING); return 1; }
  swprintf(cmd, 32768, L"\"%ls\" -I -B \"%ls\\app\\main.py\" %ls", exe, dir, args ? args : L"");
  STARTUPINFOW si; PROCESS_INFORMATION pi; ZeroMemory(&si, sizeof si); si.cb = sizeof si;
  if (!CreateProcessW(exe, cmd, NULL, NULL, FALSE, 0, NULL, dir, &si, &pi)) {
    MessageBoxW(NULL, L"프로그램을 시작하지 못했습니다.", L"4대보험 고지내역 받기", MB_ICONERROR); return 1; }
  return 0; }
C
echo '1 ICON "app.ico"' > app.rc
python3 -m ziglang cc -target x86_64-windows-gnu -O2 -municode -finput-charset=UTF-8 -Wl,--subsystem,windows launch.c app.rc -o launcher.exe
cp launcher.exe $O/4대보험고지내역.exe
du -sh $O; cd dist; python3 -c "import shutil;shutil.make_archive('../4대보험고지내역_v1.2.0','zip','.','4대보험고지내역')"
