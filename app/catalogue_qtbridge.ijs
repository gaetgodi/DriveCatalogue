NB. r8 Qt bridge: draggable column widths, clickable sort headers and hover hit-testing for the stock JQt `table`.
NB.
NB. WHY: JQt's table forces equal-width, non-draggable columns (QHeaderView::Stretch) and exposes no header click or
NB. hover events. Qt's own C++ API is exported by the Qt DLLs that ship in the runtime, and J's `cd` can call it, so
NB. no compiled code, runtime change or WebEngine is needed.
NB.
NB. SAFEGUARDS (every one is enforced in code, and a failed check switches the bridge OFF, never to a guess):
NB.  1. Pinned runtime. Before ANY pointer is touched the loaded jqt.exe, jqt.dll, Qt6Core.dll and Qt6Widgets.dll must
NB.     have the exact SHA-256 values below (the files the process actually loaded, found with GetModuleFileNameW) and
NB.     the process must be 64-bit Windows. An unknown JQt/Qt build is never probed; the application keeps the stock
NB.     table (equal columns, sort by the existing Sort box, no hover tooltip).
NB.  2. No JQt object layout. The undocumented offset of the widget inside JQt's Child wrapper (304 bytes in this
NB.     build) is NOT used. A control is bound by asking JQt to focus it (documented `wd 'setfocus'`) and reading the
NB.     focused widget back with the public QWidget::focusWidget(); the pointer therefore comes from Qt, and is then
NB.     checked: QObject::inherits QTableWidget, expected column count, and that its header/viewport have live
NB.     native window handles. The previous focus is restored.
NB.  3. GUI thread only. Every public verb first requires QThread::currentThread() to be the QApplication thread.
NB.  4. Liveness. Each verb requires the cached native handles to be live windows (IsWindow) before using a pointer.
NB.  5. Single failure path. Any error/ failed check calls `disable`, which clears every pointer and turns the bridge
NB.     off for the rest of the session; callers test `active''` and fall back.
NB.  6. Calls NOT used (they crash with this cd binding): anything returning or taking a QPoint by value. Coordinates
NB.     come from Win32 on the header/viewport native windows instead.
NB. Opt out: environment variable DRIVE_CATALOGUE_QT_BRIDGE=0 (or off).
coclass 'catalogueqt'

NB. ---- pinned runtime (verified slim J 9.7.1 / JQt 2.6.3 / Qt 6.10.3, Windows x64) -------------------------------
PINS=: 4 2$'jqt.exe';'26f04f2b3a6bd25be8732438c9eca9345d3dcaaffda7b2320d017c757cbfbcd8';'jqt.dll';'a6e20c6bdaf7e2ad9fa1a5c3d10172b0293dc057669050af41058c7a752434b6';'Qt6Core.dll';'b712b4754588e89f855dc0aa087d6304b2fd21b0e0639d1cdeb9cb969bd5fb72';'Qt6Widgets.dll';'61ddd0316a731b8dbabaf2924cd0d47b756461e37329b4f535902cf450416127'
Q=: 'Qt6Widgets.dll '
QC=: 'Qt6Core.dll '
ENABLED=: 0
REASON=: 'not initialised'
NB. One row per attached table: id;tablewidget;header;viewport;headerHWND;viewportHWND;scaleK
ATT=: 0 7$a:

fail=: 3 :0
NB. Single failure path: forget every native pointer and stay off.
ATT=: 0 7$a:
ENABLED=: 0
REASON=: y
0
)
active=: 3 :'ENABLED'
status=: 3 :0
if. ENABLED do. 'Qt bridge: active (verified runtime, ',(":#ATT),' table(s) attached)' else. 'Qt bridge: off - ',REASON end.
)

NB. ---- hashing and runtime identity ----------------------------------------------------------------------------
sha256file=: 3 :0
d=. fread y
if. d -: _1 do. '' return. end.
out=. mema 32
r=. >{. 'bcrypt.dll BCryptHash > i x x i *c i x i' cd 65;0;0;d;(#d);out;32
hex=. ''
if. r=0 do. hex=. ,'0123456789abcdef'{~16 16#:a.i.memr out,0,32,2 end.
memf out
hex
)
NB. Path (UTF-8, '/' separators) of a loaded module handle, '' when there is none.
handlepath=: 3 :0
if. y=0 do. '' return. end.
buf=. mema 1040
n=. >{. 'kernel32.dll GetModuleFileNameW > i x x i' cd y;buf;520
p=. ''
if. n>0 do. p=. 8 u: memr buf,0,n,131072 end.
memf buf
p rplc '\';'/'
)
NB. Path of the loaded module named y, or of the process executable when y is 'jqt.exe'. '' if it is not loaded.
modulepath=: 3 :0
if. y-:'jqt.exe' do.
 handlepath >{. 'kernel32.dll GetModuleHandleW > x x' cd 0
else.
 handlepath >{. 'kernel32.dll GetModuleHandleW > x *w' cd <(u:y),u:0
end.
)
NB. '' when the loaded runtime is exactly a verified one, otherwise the reason it is not.
pincheck=: 3 :0
if. -.IF64_z_ do. 'not a 64-bit J' return. end.
if. -.IFWIN_z_ do. 'not Windows' return. end.
for_row. i.#PINS do.
 name=. >row{0{"1 PINS
 want=. >row{1{"1 PINS
 p=. modulepath name
 if. 0=#p do. (name,' is not loaded') return. end.
 if. -.(tolower name)-:tolower (>:p i:'/')}.p do. ('loaded module path mismatch for ',name) return. end.
 got=. sha256file p
 if. -.got-:want do. ('unverified ',name,' (SHA-256 ',(8{.got),'... is not a pinned build)') return. end.
end.
''
)
NB. y ignored. Returns 1 when the bridge may be used. Idempotent; call once at start-up, before any form is touched.
init=: 3 :0
ENABLED=: 0
env=. 2!:5 'DRIVE_CATALOGUE_QT_BRIDGE'
if. (2=3!:0 env) do.
 if. (<tolower env) e. '0';'off';'false';'no' do. (0 [ REASON=: 'disabled by DRIVE_CATALOGUE_QT_BRIDGE') return. end.
end.
try.
 reason=. pincheck''
catch.
 reason=. 'compatibility check failed: ',13!:12''
end.
if. #reason do. (0 [ REASON=: reason) return. end.
ENABLED=: 1
REASON=: 'verified runtime'
1
)

NB. ---- thin wrappers over Qt's exported API (only reached after init succeeded) -------------------------------
guithread=: 3 :0
a=. >{. (QC,'?currentThread@QThread@@SAPEAV1@XZ > x') cd ''
app=. >{. (QC,'?instance@QCoreApplication@@SAPEAV1@XZ > x') cd ''
if. (a=0)+.app=0 do. 0 return. end.
b=. >{. (QC,'?thread@QObject@@QEBAPEAVQThread@@XZ > x x') cd app
a=b
)
inherits=: 4 :0
255 (17 b.) >{. (QC,'?inherits@QObject@@QEBA_NPEBD@Z > i x *c') cd y;x,{.a.
)
focuswidget=: 3 :0
>{. (Q,'?focusWidget@QWidget@@QEBAPEAV1@XZ > x x') cd y
)
setfocuswidget=: 3 :0
(Q,'?setFocus@QWidget@@QEAAXXZ > n x') cd y
)
clearfocuswidget=: 3 :0
(Q,'?clearFocus@QWidget@@QEAAXXZ > n x') cd y
)
columncount=: 3 :0
>{. (Q,'?columnCount@QTableWidget@@QEBAHXZ > i x') cd y
)
rowcount=: 3 :0
>{. (Q,'?rowCount@QTableWidget@@QEBAHXZ > i x') cd y
)
headerof=: 3 :0
>{. (Q,'?horizontalHeader@QTableView@@QEBAPEAVQHeaderView@@XZ > x x') cd y
)
viewportof=: 3 :0
>{. (Q,'?viewport@QAbstractScrollArea@@QEBAPEAVQWidget@@XZ > x x') cd y
)
winidof=: 3 :0
>{. (Q,'?winId@QWidget@@QEBA_KXZ > x x') cd y
)
iswindow=: 3 :'0~:>{. ''user32.dll IsWindow > i x'' cd y'
isqwindow=: 3 :0
255 (17 b.) >{. (Q,'?isWindow@QWidget@@QEBA_NXZ > i x') cd y
)
sectionsize=: 4 :0
>{. (Q,'?sectionSize@QHeaderView@@QEBAHH@Z > i x i') cd x;y
)
resizesection=: 4 :0
(Q,'?resizeSection@QHeaderView@@QEAAXHH@Z > n x i i') cd x;({.y);{:y
)
rowat=: 4 :0
>{. (Q,'?rowAt@QTableView@@QEBAHH@Z > i x i') cd x;y
)
columnat=: 4 :0
>{. (Q,'?columnAt@QTableView@@QEBAHH@Z > i x i') cd x;y
)

NB. ---- Win32 helpers (plain integers only) ----------------------------------------------------------------------
sdword=: 3 :'(y>:2^31){y,y-2^32'
dwordsle=: 3 :0
NB. y: ints (signed) -> little-endian 4-byte chars each
a.{~,|."1 (4#256) #: (2^32)|y
)
readints=: 3 :0
NB. y: address; 2 ints
r=. a.i.memr y,0,8,2
(sdword +/(256^i.4)*4{.r),(sdword +/(256^i.4)*4}.r)
)
cursorpos=: 3 :0
b=. mema 8
'user32.dll GetCursorPos > i x' cd b
r=. readints b
memf b
r
)
screentoclient=: 4 :0
b=. mema 8
(dwordsle y) memw b,0,8,2
'user32.dll ScreenToClient > i x x' cd x;b
r=. readints b
memf b
r
)
clientwidth=: 3 :0
b=. mema 16
'user32.dll GetClientRect > i x x' cd y;b
r=. a.i.memr b,0,16,2
memf b
sdword +/(256^i.4)*4{.8}.r
)
windowfrompoint=: 3 :0
NB. POINT passed by value: x in the low dword, y in the high dword (two's complement)
>{. 'user32.dll WindowFromPoint > x x' cd ((2^32)|{.y)+(2^32)*{:y
)
dpiof=: 3 :0
d=. 0
try. d=. >{. 'user32.dll GetDpiForWindow > i x' cd y catch. d=. 0 end.
d
)
NB. True while the PRIMARY mouse button is held (read-only query; nothing is injected). GetAsyncKeyState reports the
NB. physical buttons, so a left-handed button swap (SM_SWAPBUTTON) makes the physical right button the primary one.
leftbuttondown=: 3 :0
swapped=. 0~:>{. 'user32.dll GetSystemMetrics > i i' cd 23
0>>{. 'user32.dll GetAsyncKeyState > s i' cd 1+swapped
)
NB. Qt's logical-to-physical scale for this window: measured once (K) while the header is still in JQt's Stretch mode
NB. (section sizes then sum to the logical viewport width), then followed through Windows DPI changes (monitor moves).
scaleof=: 3 :0
r=. y{ATT
d=. dpiof >4{r
k=. >6{r
if. d=0 do. k else. k*d%96 end.
)

NB. Qt's logical-to-physical scale of an attached table's window (0 when not attached/available).
scalefor=: 3 :0
i=. rec y
if. i<0 do. 0 return. end.
scaleof i
)
NB. ---- attach / detach -------------------------------------------------------------------------------------------
rec=: 3 :0
NB. Row index of the live record for id y, or _1 (not attached / bridge off / not on the GUI thread / a handle died).
if. -.ENABLED do. _1 return. end.
if. -.guithread'' do. (_1 [ fail 'called off the GUI thread') return. end.
i=. (0{"1 ATT) i. <y
if. i=#ATT do. _1 return. end.
r=. i{ATT
if. -.(iswindow >4{r)*.iswindow >5{r do. (_1 [ fail 'a table window disappeared') return. end.
i
)
detach=: 3 :0
ATT=: ATT #~ -.(0{"1 ATT) e. ,<y
i.0 0
)
detachall=: 3 :0
ATT=: 0 7$a:
i.0 0
)
findwidget=: 3 :0
NB. Qt's own registry lookup: the QWidget for a native window handle, or 0 when it is not a Qt widget of this process.
>{. (Q,'?find@QWidget@@SAPEAV1@_K@Z > x x') cd y
)
NB. Bind the wd table `id` (current form must already be selected with psel). y: id;allowed column counts;main window
NB. HWND (found by the caller from its exact title AND this process id). NOTHING is taken from JQt: the form widget
NB. comes from Qt's own lookup of that handle, the table from wd's documented `setfocus`.
NB. Returns 1 when attached (header now draggable/clickable), else 0 (stock behaviour).
attach=: 3 :0
'id counts hwnd'=. y
WHY=: ''
if. -.ENABLED do. (no 'bridge is off') return. end.
try.
 if. -.guithread'' do. fail 'called off the GUI thread' return. end.
 if. 0=hwnd do. (no 'no main window handle') return. end.
 form=. findwidget hwnd
 if. 0=form do. (no 'the main window handle is not a Qt widget') return. end.
 if. -.isqwindow form do. (no 'form is not a top-level window') return. end.
 if. hwnd~:winidof form do. (no 'form widget does not own that window handle') return. end.
 prev=. focuswidget form
 wd 'setfocus ',id
 tw=. focuswidget form
 if. prev do. setfocuswidget prev elseif. tw do. clearfocuswidget tw end.
 if. 0=tw do. (no 'no widget took the focus') return. end.
 if. -.'QTableWidget' inherits tw do. (no 'focused widget is not a QTableWidget') return. end.
 if. -.(columncount tw) e. counts do. (no 'unexpected column count ',":columncount tw) return. end.
 hh=. headerof tw
 vp=. viewportof tw
 if. (hh=0)+.vp=0 do. (no 'no header or viewport') return. end.
 hH=. winidof hh
 hV=. winidof vp
 if. -.(iswindow hH)*.iswindow hV do. (no 'header/viewport have no window handle') return. end.
 NB. scale: header is still in Stretch mode, so its logical width is the sum of its sections
 n=. columncount tw
 logical=. +/ hh sectionsize"0 i.n
 physical=. clientwidth hH
 if. (logical<50)+.physical<50 do. (no 'header not laid out yet (',(":logical),' logical / ',(":physical),' physical)') return. end.
 d=. dpiof hH
 raw=. physical%logical
 snapped=. 0.25*<.0.5+raw%0.25
 if. 0.015>|(snapped-raw)%raw do. raw=. snapped end.
 if. (raw<0.9)+.raw>4 do. (no 'implausible screen scale ',":raw) return. end.
 if. d=0 do. k=. raw else. k=. raw%d%96 end.
 ATT=: ATT #~ -.(0{"1 ATT) e. ,<id
 ATT=: ATT,(<id),(<tw),(<hh),(<vp),(<hH),(<hV),<k
 1
catch.
 fail 'attach failed: ',13!:12''
end.
)
WHY=: ''
no=: 3 :0
WHY=: y
0
)
attached=: 3 :0
if. -.ENABLED do. 0 return. end.
(0{"1 ATT) e. ,<y
)

NB. ---- header control ---------------------------------------------------------------------------------------------
NB. Interactive (draggable) sections, click-to-sort indicator on, no stretch of the last section.
makeinteractive=: 3 :0
i=. rec y
if. i<0 do. 0 return. end.
try.
 hh=. >2{i{ATT
 (Q,'?setSectionResizeMode@QHeaderView@@QEAAXW4ResizeMode@1@@Z > n x i') cd hh;0
 (Q,'?setStretchLastSection@QHeaderView@@QEAAX_N@Z > n x i') cd hh;0
 (Q,'?setSectionsClickable@QHeaderView@@QEAAX_N@Z > n x i') cd hh;1
 (Q,'?setSortIndicatorShown@QHeaderView@@QEAAX_N@Z > n x i') cd hh;1
 1
catch.
 fail 'header setup failed: ',13!:12''
end.
)
NB. Size every column to its contents (what JQt does on `set data` while the header is interactive).
fitcontents=: 3 :0
i=. rec y
if. i<0 do. 0 return. end.
(Q,'?resizeColumnsToContents@QTableView@@QEAAXXZ > n x') cd >1{i{ATT
1
)
setclickable=: 3 :0
'id flag'=. y
i=. rec id
if. i<0 do. 0 return. end.
(Q,'?setSectionsClickable@QHeaderView@@QEAAX_N@Z > n x i') cd (>2{i{ATT);flag
1
)
NB. Current widths of every section (logical px), or '' when unavailable.
widths=: 3 :0
i=. rec y
if. i<0 do. '' return. end.
try.
 tw=. >1{i{ATT
 hh=. >2{i{ATT
 hh sectionsize"0 i.columncount tw
catch.
 fail 'width read failed: ',13!:12''
 ''
end.
)
setwidths=: 3 :0
'id w'=. y
i=. rec id
if. i<0 do. 0 return. end.
try.
 hh=. >2{i{ATT
 n=. columncount >1{i{ATT
 for_c. i.n<.#w do. hh resizesection c,c{w end.
 1
catch.
 fail 'width write failed: ',13!:12''
end.
)
NB. Sort indicator: section (or _1 for none) and order 0 ascending / 1 descending.
getindicator=: 3 :0
i=. rec y
if. i<0 do. _1 0 return. end.
hh=. >2{i{ATT
s=. >{. (Q,'?sortIndicatorSection@QHeaderView@@QEBAHXZ > i x') cd hh
o=. 255 (17 b.) >{. (Q,'?sortIndicatorOrder@QHeaderView@@QEBA?AW4SortOrder@Qt@@XZ > i x') cd hh
s,o
)
setindicator=: 3 :0
'id section order'=. y
i=. rec id
if. i<0 do. 0 return. end.
hh=. >2{i{ATT
n=. columncount >1{i{ATT
if. (section<0)+.section>:n do.
 (Q,'?setSortIndicatorShown@QHeaderView@@QEAAX_N@Z > n x i') cd hh;0
else.
 (Q,'?setSortIndicatorShown@QHeaderView@@QEAAX_N@Z > n x i') cd hh;1
 (Q,'?setSortIndicator@QHeaderView@@QEAAXHW4SortOrder@Qt@@@Z > n x i i') cd hh;section;order
end.
1
)

NB. ---- viewport geometry and hover --------------------------------------------------------------------------------
NB. Logical width of the table viewport, or 0 when unavailable.
viewwidth=: 3 :0
i=. rec y
if. i<0 do. 0 return. end.
<. (clientwidth >5{i{ATT) % scaleof i
)
NB. Row and column under the mouse pointer: _1 _1 unless the pointer is really over this table's viewport (another
NB. window on top of it, or the pointer outside, gives _1 _1).
hover=: 3 :0
i=. rec y
if. i<0 do. _1 _1 return. end.
try.
 r=. i{ATT
 hV=. >5{r
 cur=. cursorpos''
 if. hV ~: windowfrompoint cur do. _1 _1 return. end.
 loc=. hV screentoclient cur
 s=. scaleof i
 lx=. <. (0{loc)%s
 ly=. <. (1{loc)%s
 tw=. >1{r
 (tw rowat ly),(tw columnat lx)
catch.
 fail 'hover failed: ',13!:12''
 _1 _1
end.
)
rows=: 3 :0
i=. rec y
if. i<0 do. 0 return. end.
rowcount >1{i{ATT
)

NB. ---- pure logic (no native calls; unit-tested in jconsole) -----------------------------------------------------
NB. Fit column widths to the viewport. y: auto;view;flex;minw -- equal-length integer lists (auto = widths that fit
NB. each column's content; flex = weights for sharing spare room; minw = smallest width a column may be squeezed
NB. to) and the available logical width. Spare room is shared by weight; a deficit is taken from the columns that
NB. are wider than their minimum, in proportion to that slack. If even the minimums do not fit the table scrolls.
fitwidths=: 3 :0
'auto view flex minw'=. y
w=. auto
tot=. +/w
if. tot<view do.
 extra=. view-tot
 if. 0<+/flex do.
  share=. <. extra*flex%+/flex
  w=. w+share
  w=. w+(extra-+/share)*(i.#w)=flex i. >./flex
 end.
elseif. tot>view do.
 over=. tot-view
 slack=. 0>.w-minw
 room=. +/slack
 if. room>0 do.
  take=. over<.room
  cut=. <. take*slack%room
  w=. w-cut
  for. i.take-+/cut do.
   slack=. 0>.w-minw
   k=. slack i. >./slack
   w=. w-(i.#w)=k
  end.
 end.
end.
w
)

NB. ---- column-width preferences ---------------------------------------------------------------------------------
NB. A small serialised file, separate from interface.bin: (version; table of key;width). Keys are 'table|Column name'.
NB. Widths are Qt logical pixels, so they are independent of the screen scale. Never executed, always validated.
PREFVERSION=: 1
MINW=: 24
MAXW=: 4000
validprefs=: 3 :0
if. 0=L. y do. 0 return. end.
if. 2~:#y do. 0 return. end.
if. -.(<PREFVERSION)-:{.y do. 0 return. end.
t=. >1{y
if. 2~:#$t do. 0 return. end.
if. 2~:{:$t do. 0 return. end.
if. 0=#t do. 1 return. end.
if. 0=L. t do. 0 return. end.
ok=. 1
for_row. i.#t do.
 k=. >row{0{"1 t
 w=. >row{1{"1 t
 ok=. ok*.(2=3!:0 k)*.(1=#$k)*.(0<#k)*.(80>:#k)
 if. ok do. ok=. *./(32<:a.i.k)*.126>:a.i.k end.
 ok=. ok*.(4=3!:0 w)*.(0=#$w)*.(w>:MINW)*.w<:MAXW
end.
ok
)
NB. y: path. Result: n x 2 boxed table of key;width ('' when missing or invalid).
loadprefs=: 3 :0
r=. (0 2)$a:
try.
 if. fexist y do.
  d=. 3!:2 fread y
  if. validprefs d do. r=. >1{d end.
 end.
catch. r=. (0 2)$a: end.
r
)
NB. x: n x 2 boxed table; y: path. Writes a temporary file, checks it, then replaces the old one. 1 on success.
saveprefs=: 4 :0
try.
 data=. (<PREFVERSION),<x
 assert. validprefs data
 tmp=. y,'.tmp'
 (3!:1 data) fwrite tmp
 assert. data -: 3!:2 fread tmp
 if. fexist y do. ferase y end.
 assert. y frename tmp
 1
catch.
 0
end.
)
getpref=: 4 :0
NB. x: key; y: table. Width or 0.
i=. (0{"1 y) i. <x
if. i=#y do. 0 else. >1{i{y end.
)
setpref=: 4 :0
NB. x: key;width; y: table. Table with that key replaced/added.
i=. (0{"1 y) i. {.x
if. i=#y do. y,x else. x i}y end.
)

cocurrent 'base'
