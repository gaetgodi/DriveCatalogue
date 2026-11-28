NB. DC6B owner feedback 3: one catalogue selection window.
NB. Lists every registered catalogue (name, file count, logical size, availability, index status), keeps the owner's BROWSING selection between
NB. sessions, and offers three actions: Browse selected catalogues (prepares missing/outdated indexes automatically, then opens the
NB. browser: one catalogue = Directory tree / List All, several = Cross-drive search), Prepare selected indexes, and Synchronize catalogue
NB. folder (registration, kept separate). Three selections are kept apart: this browsing selection (persisted), the temporary narrowing of
NB. cross-drive results (mssel, screen only) and the source list of a consolidation project (stored in the project).
NB. Nothing here scans a physical drive or changes a catalogue database.
cocurrent 'catalogueapp'
ckrows=:0$a:
cksel=:0$a:
ckfilter=:''
cksortcol=:1
cksortdesc=:0
ckorder=:i.0
ckloaded=:0
ckpending=:''
ckopen=:0
ckwaiting=:0
ckthen=:''
ckattached=:0
cklastind=:_1 0
msprefer=:0$a:
ckstatustext=:''
ckcounttext=:''

CKFORM=:0 :0
pc catsel;pn "Catalogues";
bin v;
cc ckhelp static;cn "Select the catalogues to browse: click a row or use Check / uncheck. Your selection is remembered. Registering catalogues is a separate step (Synchronize catalogue folder).";
bin h;cc ckfilterlabel static;cn "Name contains";cc ckfilter edit;cc ckapply button;cn "Filter";cc ckclearfilter button;cn "Clear filter";bin s;cc ckall button;cn "Select all shown";cc cknone button;cn "Deselect all shown";cc cktoggle button;cn "Check / uncheck";bin z;
minwh 860 320;cc cktable table 0 6 selectrows;set cktable sizepolicy expanding expanding;
cc ckcount static;
bin h;cc ckbrowse button;cn "Browse selected catalogues";cc ckprepare button;cn "Prepare selected indexes";cc cksync button;cn "Synchronize catalogue folder...";bin s;cc ckcancel button;cn "Cancel";cc ckclose button;cn "Close";bin z;
cc ckstatus static;cn "Reading the list of registered catalogues";
bin z;
)

NB. ---- helpers ----------------------------------------------------------------------------------------------------------------
ckdb=:3 :0
unhex >1{>y{ckrows
)
ckfield=:4 :0
NB. x: field index; y: row index -> text
>x{>y{ckrows
)
cknum=:3 :0
NB. y: text of a number or '' -> number, _1 when unknown
if. 0=#y do. _1 else. 0".y end.
)
ckfiles=:3 :0
cknum 3 ckfield y
)
ckbytes=:3 :0
cknum 4 ckfield y
)
ckhuman=:3 :0
if. y<0 do. '' return. end.
if. y<1024 do. (":y),' B' return. end.
v=.y
u=.0
while. (v>:1024)*.u<4 do.
 v=.v%1024
 u=.u+1
end.
(":(<.0.5+100*v)%100),' ',u{::'B';'KiB';'MiB';'GiB';'TiB'
)
ckcheckable=:3 :0
NB. y: row index. A catalogue whose file is missing or unusable cannot be browsed.
('Available'-:5 ckfield y)*.-.'Unavailable'-:6 ckfield y
)
ckwin=:3 :0
NB. the window exists and has not been closed (a closed Qt window can linger briefly)
ckopen*.wdisparent 'catsel'
)
cksay=:3 :0
ckstatustext=:y
if. ckwin '' do.
 wd 'psel catsel'
 wd 'set ckstatus text *',display y
 wd 'psel catalogue'
end.
i.0 0
)
ckprogress=:3 :0
if. ckwaiting do. cksay y end.
i.0 0
)
ckworkcontrols=:3 :0
if. ckwin '' do.
 wd 'psel catsel'
 for_c.;:'ckfilter ckapply ckclearfilter ckall cknone cktoggle cktable ckbrowse ckprepare cksync' do. wd 'set ',(>c),' enable ',":y end.
 wd 'set ckcancel enable ',":-.y
 if. ckattached do. setclickable_catalogueqt_ 'cktable';y end.
 wd 'psel catalogue'
end.
i.0 0
)
ckregdir=:3 :0
d=.fread SESSION,'/catalogue-directory.txt'
if. 2~:3!:0 d do. '' return. end.
dtb (d-.CR) -. LF
)
cksave=:3 :0
NB. The browsing selection is remembered between sessions: first line the filter, then one catalogue path per line.
d=.ckregdir''
if. 0=#d do. return. end.
(ckfilter,;LF,each cksel) fwrite d,'/catalogue-selection.txt'
i.0 0
)
ckdbs=:3 :0
NB. boxed list of every listed catalogue path
r=.0$a:
for_i. i.#ckrows do. r=.r,<ckdb i end.
r
)
cklisted=:3 :0
NB. row indices that pass the name filter
f=.tolower ckfilter
if. 0=#f do. i.#ckrows return. end.
r=.0$0
for_i. i.#ckrows do.
 if. +./f E. tolower unhex 2 ckfield i do. r=.r,i end.
end.
r
)
cksorted=:3 :0
v=.cklisted''
if. 2>#v do. v return. end.
dbs=.ckdbs''
if. cksortcol=1 do.
 k=.0$a:
 for_i. v do. k=.k,<tolower unhex 2 ckfield i end.
elseif. cksortcol=0 do.
 k=.0$0
 for_i. v do. k=.k,-.(i{dbs) e. cksel end.
elseif. cksortcol=2 do.
 k=.0$0
 for_i. v do. k=.k,ckfiles i end.
elseif. cksortcol=3 do.
 k=.0$0
 for_i. v do. k=.k,ckbytes i end.
else.
 k=.0$a:
 for_i. v do. k=.k,<tolower 4 ckfield i end.
 if. cksortcol=5 do.
  k=.0$a:
  for_i. v do. k=.k,<tolower 6 ckfield i end.
 end.
end.
if. cksortdesc do. o=.\: k else. o=./: k end.
o{v
)
ckshow=:3 :0
ckorder=:cksorted''
dbs=.ckdbs''
if. -.ckwin'' do. i.0 0 return. end.
shown=.(0,6)$a:
for_i. ckorder do.
 mark=.(i{dbs) e. cksel
 f=.ckfiles i
 ftext=.''
 if. f>:0 do. ftext=.mscommas f end.
 shown=.shown,(<mark{::'[ ] ';'[x] '),(<unhex 2 ckfield i),(<ftext),(<ckhuman ckbytes i),(<5 ckfield i),<6 ckfield i
end.
hdr=.' "Use" "Catalogue" "Files" "Logical size" "Availability" "Index status"'
wd 'psel catsel'
wd 'set cktable shape ',(":#shown),' 6'
wd 'set cktable hdr',hdr
wd 'set cktable protect 1'
if. #shown do. wd 'set cktable data ',; (DEL,each display each ,shown),each DEL end.
tf=.0
unk=.0
for_d. cksel do.
 r=.dbs i. d
 if. r<#dbs do.
  f=.ckfiles r
  if. f<0 do. unk=.unk+1 else. tf=.tf+f end.
 end.
end.
extra=.''
if. unk>0 do. extra=.' (and ',(":unk),' catalogue(s) not yet counted)' end.
ckcounttext=:(":#cksel),' of ',(":#ckrows),' catalogue(s) selected   -   combined: ',(mscommas tf),' files',extra
wd 'set ckcount text *',display (":#cksel),' of ',(":#ckrows),' catalogue(s) selected   -   combined: ',(mscommas tf),' files',extra
wd 'psel catalogue'
ckattach''
i.0 0
)
ckattach=:3 :0
if. -.ckwin'' do. return. end.
if. -.backendwd do. return. end.
if. -.active_catalogueqt_'' do. return. end.
wd 'psel catsel'
if. -.ckattached do.
 ckattached=:attach_catalogueqt_ 'cktable';(,6);0
 if. ckattached do. makeinteractive_catalogueqt_ 'cktable' end.
end.
if. ckattached do.
 fitcontents_catalogueqt_ 'cktable'
 setindicator_catalogueqt_ 'cktable';cksortcol;cksortdesc
 cklastind=:getindicator_catalogueqt_ 'cktable'
end.
wd 'psel catalogue'
i.0 0
)
ckrow=:3 :0
wd 'psel catsel'
r=.{.0".'cktable' wdget wd 'qd'
wd 'psel catalogue'
if. (r<0)+.r>:#ckorder do. _1 else. r end.
)
ckregistered=:3 :0
NB. keep only selected catalogues that are still registered
cksel=:(cksel e. ckdbs'')#cksel
i.0 0
)

NB. ---- window -----------------------------------------------------------------------------------------------------------------
cselopen=:3 :0
if. busy do. i.0 0 return. end.
if. ckwin '' do. wd 'psel catsel;pshow;ptop' else.
 ckattached=:0
 wd CKFORM
 ckopen=:1
 wd 'psel catsel'
 wd 'set ckfilter text *',display ckfilter
 wd 'set ckcancel enable 0'
 wd 'pshow'
 wd 'psel catalogue'
end.
cklist''
)
cselclosewindow=:3 :0
if. ckwin '' do. wd 'psel catsel;pclose' end.
ckopen=:0
ckattached=:0
wd 'psel catalogue'
i.0 0
)
cklist=:3 :0
if. busy do. i.0 0 return. end.
ckpending=:'csel_list'
invpending=:'csel_list'
ckwaiting=:1
cksay 'Reading the list of registered catalogues (file counts come from the portable indexes; no drive is read)'
'inv' request ,<'op';'csel_list'
)
ckrun=:3 :0
NB. y: browse | prepare
if. busy do. i.0 0 return. end.
if. 0=#cksel do.
 cksay 'No catalogue is selected. Click the rows of the catalogues to browse.'
 i.0 0 return.
end.
cksave''
ckthen=:y
ckpending=:'csel_prepare'
invpending=:'csel_prepare'
ckwaiting=:1
cksay 'Preparing the portable indexes of ',(":#cksel),' selected catalogue(s): valid ones are reused, missing or outdated ones are created or refreshed'
'inv' request (<'op';'csel_prepare'),(<'dbs';msdbtext cksel),<'filter';ckfilter
)

NB. ---- replies ----------------------------------------------------------------------------------------------------------------
cselfail=:3 :0
ckwaiting=:0
ckthen=:''
cksay 'Stopped: ',400{.y
i.0 0
)
cselreply=:3 :0
'texts nums rows ulines qlines'=.y
ckwaiting=:0
if. 3=4!:0<'dcnotify' do. dcnotify 'catsel' end.
ckrows=:qlines
select. ckpending
case. 'csel_list' do.
 if. -.ckloaded do.
  ckloaded=:1
  saved=.<;._2 ('selected' msget texts),LF
  cksel=:(0<#&>saved)#saved
  ckfilter=:'filter' msget texts
  if. ckwin '' do.
   wd 'psel catsel'
   wd 'set ckfilter text *',display ckfilter
   wd 'psel catalogue'
  end.
 end.
 ckregistered''
 ckshow''
 if. 0=#ckrows do.
  cksay 'No catalogue is registered yet. Use Synchronize catalogue folder to register the catalogues stored in a folder.'
 else.
  cksay 'Ready. Select catalogues, then Browse selected catalogues. Click a column heading to sort.'
 end.
 auto=.'autoreg' msget texts
 if. #auto do. cksay auto end.
case. 'csel_prepare' do.
 ckregistered''
 ckshow''
 note=.'message' msget texts
 if. ckthen-:'browse' do.
  ckthen=:''
  ready=.0$a:
  for_d. cksel do.
   r=.(ckdbs'') i. d
   if. (r<#ckrows) do. if. (6 ckfield r)-:'Ready' do. ready=.ready,d end. end.
  end.
  if. 0=#ready do.
   cksay 'Nothing can be browsed: ',note
  else.
   ckbrowseopen ready
   'status' settext note,((#ready)<#cksel){::'';' (',(":(#cksel)-#ready),' selected catalogue(s) could not be opened and were left out)'
  end.
 else.
  cksay note
 end.
end.
i.0 0
)
ckbrowseopen=:3 :0
NB. y: catalogue paths ready to browse. One: Directory tree / List All. Several: Cross-drive search (the narrowing starts from this selection).
dbs=.y
ckopen=:0
ckattached=:0
wd 'psel catsel;pclose'
wd 'psel catalogue'
if. 3=4!:0<'invdrillclear' do. invdrillclear'' end.
if. 1=#dbs do.
 wd 'set viewmode select 0'
 setcrossmode 0
 opendatabase >{.dbs
else.
 msprefer=:dbs
 wd 'set viewmode select 1'
 setcrossmode 1
 msaccepted=:''
 msshowonly=:0
 'status' settext 'Cross-drive search over ',(":#dbs),' selected catalogue(s)'
 mssend 'mscatalogues';'';0$a:
end.
wd 'psel catalogue;pshow;ptop'
i.0 0
)

NB. ---- events -----------------------------------------------------------------------------------------------------------------
cktogglerow=:3 :0
NB. y: position in the shown table
if. (y<0)+.y>:#ckorder do. i.0 0 return. end.
r=.y{ckorder
db=.ckdb r
if. (<db) e. cksel do.
 cksel=:cksel-.<db
elseif. ckcheckable r do.
 cksel=:cksel,<db
else.
 cksay 'This catalogue cannot be browsed: ',(5 ckfield r),'. ',unhex 7 ckfield r
 i.0 0 return.
end.
cksave''
ckshow''
cksay 'Selection saved.'
)
catsel_cktable_mbldown=:3 :0
if. busy do. i.0 0 return. end.
cktogglerow ckrow''
)
catsel_cktoggle_button=:3 :0
if. busy do. i.0 0 return. end.
cktogglerow ckrow''
)
catsel_cktable_hdrclick=:3 :0
if. -.ckattached do. i.0 0 return. end.
wd 'psel catsel'
cur=.getindicator_catalogueqt_ 'cktable'
wd 'psel catalogue'
if. busy do.
 wd 'psel catsel'
 setindicator_catalogueqt_ 'cktable';cksortcol;cksortdesc
 wd 'psel catalogue'
elseif. cur -.@-: cklastind do.
 cklastind=:cur
 cksortcol=:{.cur
 cksortdesc=:{:cur
 ckshow''
end.
i.0 0
)
cksetfilter=:3 :0
wd 'psel catsel'
ckfilter=:dtb dltb wd 'get ckfilter text'
wd 'psel catalogue'
cksave''
ckshow''
cksay 'Showing ',(":#ckorder),' of ',(":#ckrows),' catalogue(s).'
)
catsel_ckapply_button=:3 :0
if. busy do. i.0 0 return. end.
cksetfilter''
)
catsel_ckfilter_button=:catsel_ckapply_button
catsel_ckclearfilter_button=:3 :0
if. busy do. i.0 0 return. end.
wd 'psel catsel'
wd 'set ckfilter text *'
wd 'psel catalogue'
cksetfilter''
)
catsel_ckall_button=:3 :0
if. busy do. i.0 0 return. end.
for_r. ckorder do. if. (ckcheckable r)*.-.(<ckdb r) e. cksel do. cksel=:cksel,<ckdb r end. end.
cksave''
ckshow''
cksay 'All shown catalogues that can be browsed are selected.'
)
catsel_cknone_button=:3 :0
if. busy do. i.0 0 return. end.
cksel=:cksel-.ckdb each ckorder
cksave''
ckshow''
cksay 'All shown catalogues are deselected.'
)
catsel_ckbrowse_button=:3 :0
ckrun 'browse'
)
catsel_ckprepare_button=:3 :0
ckrun 'prepare'
)
catsel_cksync_button=:3 :0
syncopen''
)
catsel_ckcancel_button=:3 :0
catalogue_cancel_button''
)
catsel_ckclose_button=:3 :0
cselclosewindow''
)
catsel_close=:catsel_ckclose_button
catalogue_cselshow_button=:cselopen
