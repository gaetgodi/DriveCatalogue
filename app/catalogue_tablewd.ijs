NB. r9 table backend: the documented JQt `wd` table extensions (qtide fork, docs/wd-table-extensions.md).
NB. Same verb contract as the r8 private Qt bridge (catalogue_qtbridge.ijs) so the application changes little, but nothing
NB. native is touched: no cd into Qt, no runtime hash pins, no Win32 hit-testing, no DPI scaling (wd widths are logical px).
NB. Header clicks, user column resizes and per-cell tooltips are wd events/properties, handled by the application.
NB. Selected by DRIVE_CATALOGUE_TABLE_BACKEND=wd (default) | bridge | off ; wd is used only if `wd 'qwdcaps'` offers every
NB. capability in NEEDED (a stock JQt does not: the application then shows the r7 views).
coclass 'catalogueqt'

NEEDED=: ;:'table.colsizing table.colminwidth table.colwidth.get table.colresize.event table.headerclick table.hdrclick.event table.sortindicator table.celltip table.tooltips table.viewwidth.get'
ISWD=: 1
ENABLED=: 0
REASON=: 'not initialised'
WHY=: ''
ATT=: 0$a:

active=: 3 :'ENABLED'
status=: 3 :0
if. ENABLED do. 'Table backend: wd extensions (',(":#ATT),' table(s) attached)' else. 'Table backend: off - ',REASON end.
)
fail=: 3 :0
ATT=: 0$a:
ENABLED=: 0
REASON=: y
0
)
no=: 3 :0
WHY=: y
0
)
init=: 3 :0
ENABLED=: 0
env=. 2!:5 'DRIVE_CATALOGUE_TABLE_BACKEND'
if. 2=3!:0 env do.
 if. (<tolower env) e. 'off';'0';'false';'none';'no' do. (0 [ REASON=: 'disabled by DRIVE_CATALOGUE_TABLE_BACKEND') return. end.
end.
try.
 caps=. ;:wd 'qwdcaps'
catch.
 (0 [ REASON=: 'this JQt has no wd table extensions (qwdcaps unavailable)') return.
end.
miss=. NEEDED -. caps
if. #miss do. (0 [ REASON=: 'JQt lacks: ',;' ',&.> miss) return. end.
ENABLED=: 1
REASON=: 'wd table extensions'
1
)
rec=: 3 :'(ATT i. <y) < #ATT'
attached=: 3 :0
if. -.ENABLED do. 0 return. end.
ATT e.~ <y
)
NB. y: id;allowed column counts;(ignored main window handle kept for contract compatibility)
attach=: 3 :0
'id counts hwnd'=. y
WHY=: ''
if. -.ENABLED do. (no 'backend is off') return. end.
try.
 w=. 0".wd 'get ',id,' colwidth'
 if. -.(#w) e. counts do. (no 'unexpected column count ',":#w) return. end.
 ATT=: (ATT -. <id),<id
 1
catch.
 fail 'attach failed: ',13!:12''
end.
)
detachall=: 3 :0
ATT=: 0$a:
i.0 0
)
NB. Draggable columns, header-click events with sort indicator, last column not stretched.
makeinteractive=: 3 :0
if. -.attached y do. 0 return. end.
try.
 wd 'set ',y,' colsizing interactive nostretchlast'
 wd 'set ',y,' colminwidth ',":MINW
 wd 'set ',y,' headerclick event'
 1
catch.
 fail 'header setup failed: ',13!:12''
end.
)
fitcontents=: 3 :0
if. -.attached y do. 0 return. end.
wd 'set ',y,' resizecol'
1
)
setclickable=: 3 :0
'id flag'=. y
if. -.attached id do. 0 return. end.
wd 'set ',id,' headerclick ',flag{::'off';'event'
1
)
widths=: 3 :0
if. -.attached y do. '' return. end.
try. 0".wd 'get ',y,' colwidth' catch. fail 'width read failed: ',13!:12'' [ '' end.
)
setwidths=: 3 :0
'id w'=. y
if. -.attached id do. 0 return. end.
try.
 cur=. 0".wd 'get ',id,' colwidth'
 n=. #cur
 if. n=0 do. 0 return. end.
 wd 'set ',id,' colwidth ',":<.(n{.w,(#w)}.cur)
 1
catch.
 fail 'width write failed: ',13!:12''
end.
)
getindicator=: 3 :0
if. -.attached y do. _1 0 return. end.
0".wd 'get ',y,' sortindicator'
)
setindicator=: 3 :0
'id section order'=. y
if. -.attached id do. 0 return. end.
n=. #0".wd 'get ',id,' colwidth'
if. (section<0)+.section>:n do. wd 'set ',id,' sortindicator none'
else. wd 'set ',id,' sortindicator ',(":section),' ',order{::'asc';'desc' end.
1
)
viewwidth=: 3 :0
if. -.attached y do. 0 return. end.
{.0".wd 'get ',y,' viewwidth'
)
NB. contract compatibility with the bridge (events replace polling; no scale, no pointer polling)
scalefor=: 3 :'1'
leftbuttondown=: 3 :'0'
hover=: 3 :'_1 _1'
rows=: 3 :'0'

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
