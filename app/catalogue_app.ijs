NB. Stage 5 JQt view/controller. Calculations live in catalogueappmodel/array engine.
require 'convert/json'
coclass 'catalogueapp'
busy=:0
closingwindow=:0
statecolumn=:0
rows=:(0,5)$a:
children=:(0,3)$a:
serial=:0
loaded=:0
page=:0
pagecapacity=:100
folderpath=:''
pageids=:i.0
options=:0$a:
children=:(0,3)$a:
catalogues=:'';''
selectedkind=:0
currentdatabase=:''
cataloguechoices=:(0,3)$a:
smokestep=:0
lastscan=:''
lastbrowse=:''
windowrect=:20 20 1280 800
preferences=:''
manageddirectory=:''
foregroundpending=:1
NB. r8 state: Qt bridge (draggable/sortable columns, hover tooltips), column preferences, folder sorting.
columnsfile=:''
colprefs=:(0 2)$a:
colprefsdirty=:0
colprefschanged=:_1
usefoldertable=:0
filesattached=:0
foldersattached=:0
attachtries=:0
foldersel=:_1
folderorder=:i.0
foldersortcol=:0
foldersortdesc=:0
lastfilesind=:_1 0
lastfoldersind=:_1 0
lastwidths=:2$<i.0
lastscales=:2$0
FOLDERTITLES=:(<'Folder'),(<'Files'),<'Size'
hoverfile=:_2
hoverfolder=:_2
lasttip=:''
querysort=:0 0
NB. Shared case-insensitive ordering (also used by the worker) and the Qt bridge; both end by returning to base.
load APPROOT,'/catalogue_array_utils.ijs'
NB. r9: table backend. wd (default) = documented JQt wd table extensions; bridge = the r8 native Qt bridge (kept until
NB. the owner accepts r9); off = stock tables. DRIVE_CATALOGUE_TABLE_BACKEND=wd|bridge|off.
tablebackend=:2!:5 'DRIVE_CATALOGUE_TABLE_BACKEND'
tablebackend=:tolower (2=3!:0 tablebackend){::'';tablebackend
load APPROOT,'/catalogue_',(((<tablebackend) e. 'bridge';'r8'){::'tablewd';'qtbridge'),'.ijs'
backendwd=:0=4!:0<'ISWD_catalogueqt_'
cocurrent 'catalogueapp'

FORM=:0 :0
pc catalogue;
pn "Drive Catalogue — JQt";
menupop "&File";menu closeapp "&Close Drive Catalogue";menupopz;
bin vg;grid shape 15 1;grid rowstretch 11 1;
bin h;
cc discshow button;cn "Discover...";
cc discback button;cn "Back to Discovery";set discback visible 0;
cc savedlabel static;cn "Catalogue";
cc saved combobox;set saved sizepolicy expanding;
cc cselshow button;cn "Catalogues...";
cc browse button;cn "Browse for catalogue…";
cc scan button;cn "Scan / Refresh...";
cc cancel button;cn "Cancel calculation";
cc invshow button;cn "Inventory...";
cc invback button;cn "Back to Inventory";set invback visible 0;
cc cslshow button;cn "Consolidation...";
cc cslback button;cn "Back to Consolidation";set cslback visible 0;
cc acqshow button;cn "Workspace...";
cc help button;cn "Help (F1)";
cc aboutshow button;cn "About";
bin z;
bin h;
cc snapshotlabel static;cn "Snapshot";
cc snapshot combobox;set snapshot sizepolicy expanding;
cc viewlabel static;cn "View";cc viewmode combobox;set viewmode items "Directory tree / List All (one catalogue)" "Cross-drive search (registered catalogues)";set viewmode select 0;
cc mscat button;cn "Catalogues...";set mscat visible 0;
cc mssumbtn button;cn "Summary...";set mssumbtn visible 0;
bin z;
bin h;
cc namelabel static;cn "Filename contains";cc name edit;
cc pathlabel static;cn "Path contains";cc pathfilter edit;
cc extlabel static;cn "Extension";maxwh 85 16777215;cc extension edit;
cc recursive checkbox;cn "Include descendants";set recursive value 1;
bin z;
bin h;
cc usefrom checkbox;cn "Modified from";
cc start dateedit;set start format "yyyy-MM-dd";
cc useto checkbox;cn "through";
cc finish dateedit;set finish format "yyyy-MM-dd";
cc sizelabel static;cn "Size (bytes) from";maxwh 110 16777215;cc minsize edit;cc sizetolabel static;cn "to";maxwh 110 16777215;cc maxsize edit;
bin z;
bin h;
cc state combobox;set state items "All file states" new changed unchanged missing unknown legacy_unknown;set state select 0;
cc hide checkbox;cn "Hide system/application folders";
cc showstate checkbox;cn "Show file state column";set showstate value 0;
cc search button;cn "Apply filters";
cc clear button;cn "Clear filters";
bin z;
bin h;
cc sort combobox;set sort items Filename Folder Size Modified State Extension;set sort select 0;
cc descending checkbox;cn "Descending";
maxwh 80 16777215;cc previous button;cn "Previous";set previous sizepolicy fixed fixed;
maxwh 55 16777215;cc next button;cn "Next";set next sizepolicy fixed fixed;
cc pagesizelabel static;cn "Per page";
cc pagesize combobox;set pagesize items 100 500 1000;set pagesize select 0;set pagesize sizepolicy fixed fixed;
cc details button;cn "File details / provenance";
cc errors button;cn "Recorded scan errors";
cc export button;cn "Export CSV...";
cc locate button;cn "Locate in tree";set locate visible 0;
cc selmark button;cn "Selection decision...";set selmark visible 0;
bin z;
cc totals static;
cc selection static;
cc origin static;
bin h;
cc curlabel static;cn "Current folder:";
maxwh 55 16777215;cc root button;cn "Root";set root sizepolicy fixed fixed;
maxwh 45 16777215;cc up button;cn "Up";set up sizepolicy fixed fixed;
cc directory static;cn "(root)";set directory sizepolicy expanding fixed;
bin z;
bin h;
cc childlabel static;cn "Child folders (all descendants; filters ignored)";
maxwh 190 16777215;cc openfolder button;cn "&Open selected folder";set openfolder sizepolicy fixed fixed;
bin z;
bin h;
splith;
bin v;
bin h;cc dirlabel static;cn "Directory tree";cc expand button;cn "Expand";cc collapse button;cn "Collapse";cc collapseall button;cn "Collapse all";bin z;
minwh 240 250;cc dirtree table 0 2 selectrows;set dirtree sizepolicy expanding expanding;
minwh 240 250;cc folders listbox;set folders sizepolicy expanding expanding;set folders stretch 1;
minwh 240 250;cc foldertable table 0 3 selectrows;set foldertable sizepolicy expanding expanding;set foldertable stretch 1;
set dirtree visible 0;set dirlabel visible 0;set expand visible 0;set collapse visible 0;set collapseall visible 0;
bin z;
splitsep;
minwh 480 250;cc files table 0 5 selectrows;set files sizepolicy expanding expanding;set files stretch 3;
splitend;
bin z;
cc rowinfo static;
cc coverage static;
cc status static;cn "Open a catalogue. Browsing never scans drives.";
bin z;
)

NB. Preferences contain serialized data, never executable J or database changes.
parentdir=:3 :0
path=.y rplc '\';'/'
(>:path i:'/'){.path
)
loadpreferences=:3 :0
manageddirectory=:(2!:5 'LOCALAPPDATA'),'/DriveCatalogue/catalogues'
override=.2!:5 'DRIVE_CATALOGUE_DIRECTORY'
if. 2=3!:0 override do. manageddirectory=:override end.
if. fexist SESSION,'/catalogue-directory.txt' do. manageddirectory=:fread SESSION,'/catalogue-directory.txt' end.
manageddirectory=:manageddirectory rplc '\';'/'
preferences=:manageddirectory,'/interface.bin'
NB. r8: user-adjusted column widths live in their own small validated file (interface.bin is untouched).
columnsfile=:manageddirectory,'/columns.bin'
colprefs=:loadprefs_catalogueqt_ columnsfile
try.
 if. fexist preferences do.
  'version rect directory'=.3!:2 fread preferences
  assert. version=1
  assert. (4=#rect)*.*./rect=<.rect
  assert. (2=3!:0 directory)*.(0<2{rect)*.0<3{rect
  windowrect=:rect
  lastbrowse=:directory
 end.
catch. end.
screen=.2 3{wdqscreen''
wh=.screen<.960 650>.2}.windowrect
xy=.0>.((screen-wh)<.2{.windowrect)
windowrect=:xy,wh
)
NB. Write pending column-width changes (debounced by the timer; forced on exit).
flushcolprefs=:3 :0
if. colprefsdirty *. #columnsfile do.
 try.
  fpathcreate manageddirectory
  if. colprefs saveprefs_catalogueqt_ columnsfile do. colprefsdirty=:0 end.
 catch. end.
end.
)
savepreferences=:3 :0
flushcolprefs''
try.
 wd 'psel catalogue'
 windowrect=:wdqform''
 if. #preferences do.
  fpathcreate manageddirectory
  (3!:1 (1;windowrect;lastbrowse)) fwrite preferences
 end.
catch.
 (13!:12'') fwrite SESSION,'/preferences-error.txt'
end.
)
browsedirectory=:3 :0
if. #currentdatabase do. parentdir currentdatabase return. end.
if. #lastbrowse do. lastbrowse return. end.
manageddirectory
)
cataloguechooser=:3 :0
DEL,y,DEL,' ',DEL,(browsedirectory''),DEL,' ',DEL,'SQLite (*.sqlite *.sqlite3 *.db)|All files (*)',DEL
)
humanbytes=:3 :0
if. y<1024 do. (":y),' B' return. end.
unit=.4<.<.1024^.y
text=.,(0j2 ": y%1024^unit)
text,' ',unit{::'B';'KiB';'MiB';'GiB';'TiB'
)

NB. WD delimiters cannot occur in table cell data; sanitize display only, retain keys.
display=:3 :0
y=.utf8 y
' ' (I.y e.(0 1 9 10 13 127){a.)}y
)
wditems=:4 :0
wd 'psel catalogue'
wd 'set ',x,' items ',; (DEL,each display each y),each DEL
)
settext=:4 :0
if. (<x)e.;:'progress output target' do. wd 'psel scanplan' else. wd 'psel catalogue' end.
wd 'set ',x,' text *',y
)
NB. Controls gated while a worker request runs (as in r7) and, new in r8, controls that conflict with an open
NB. Scan / Refresh dialog. The dialog is no longer window-modal (that disabled the whole main window, so it could not
NB. be moved); instead these controls are disabled explicitly. The tables stay enabled so the owner can still scroll,
NB. select and hover, but their navigation, sorting and folder opening are blocked (see modalactive).
BUSYCONTROLS=:;:'discshow acqshow cselshow saved snapshot browse root up recursive sort descending previous next pagesize details errors export locate viewmode mscat mssumbtn invshow cslshow selmark expand collapse collapseall search clear folders foldertable files showstate openfolder'   NB. the tree stays enabled while a query runs: clicks are queued (treedefer)
MODALCONTROLS=:;:'saved snapshot browse scan root up recursive sort descending previous next pagesize details errors search clear showstate openfolder name extension pathfilter minsize maxsize export locate viewmode mscat mssumbtn dirtree expand collapse collapseall usefrom start useto finish state hide'
NB. True from the moment the Scan / Refresh dialog opens until scanplan_close runs. An explicit flag, because the window
NB. object (wdisparent) outlives pclose until the event loop next runs.
scanmodalflag=:0
modalactive=:3 :'scanmodalflag*.wdisparent ''scanplan'''
workcontrols=:3 :0
wd 'psel catalogue'
modal=.modalactive''
for_control.BUSYCONTROLS do.
 c=.>control
 if. (<c) e. MODALCONTROLS do. enabled=.y*.-.modal else. enabled=.y end.
 wd 'set ',c,' enable ',":enabled
end.
NB. Controls that only the dialog gates (not the worker): off while it is open, back on when it closes.
for_control.MODALCONTROLS -. BUSYCONTROLS do. wd 'set ',(>control),' enable ',":-.modal end.
setheaderclicks''
if. 3=4!:0<'invworkcontrols' do. invworkcontrols y end.
if. 3=4!:0<'cslworkcontrols' do. cslworkcontrols y end.
if. 3=4!:0<'syncworkcontrols' do. syncworkcontrols y end.
if. 3=4!:0<'ckworkcontrols' do. ckworkcontrols y end.
if. 3=4!:0<'repworkcontrols' do. repworkcontrols y end.
if. 3=4!:0<'acqworkcontrols' do. acqworkcontrols y end.
if. 3=4!:0<'discworkcontrols' do. discworkcontrols y end.
wd 'psel catalogue'
)
setheaderclicks=:3 :0
flag=.-.(busy+.modalactive'')
if. filesattached do. setclickable_catalogueqt_ 'files';flag end.
if. foldersattached do. setclickable_catalogueqt_ 'foldertable';flag end.
)
request=:4 :0
if. busy do. 'status' settext 'Calculation in progress; cancel it before changing the snapshot.' return. end.
ferase SESSION,'/cancel'
serial=:>:serial
busy=:1
requeststart=:6!:1''
ferase SESSION,'/progress.txt'
workcontrols 0
if. (<x)e.'snapshots';'open' do.
 pageids=:i.0
 wd 'set files shape 0 ',(":5+statecolumn),';set folders items'
 'totals' settext 'Loading the explicitly selected catalogue snapshot...'
 'selection' settext cataloguedescription''
 'coverage' settext 'No live source files are accessed.'
end.
(3!:1 serial;x;<y) fwrite SESSION,'/request.bin'
'ready' fwrite SESSION,'/request.ready'
'status' settext 'Working in separate J engine process...'
)
get=:3 :0
if. (<y)e.;:'output target operation' do. wd 'psel scanplan' else. wd 'psel catalogue' end.
wd 'get ',y,' text'
)
NB. JQt dateedit values are YYYYMMDD; the browser query uses YYYY-MM-DD.
filterdate=:3 :0
'field enabled'=.y
if. 0=0".wd 'get ',enabled,' value' do. '' return. end.
date=._8{.'00000000',wd 'get ',field,' value'
(4{.date),'-',(4 5{date),'-',6}.date
)
NB. DC4: the filter/sort/page arguments sent to the worker (also used by CSV export). Path and size-range filters
NB. need the database-backed engine; the previous in-memory engine ignores the path argument.
queryargs=:3 :0
statevalue=.get 'state'
if. statevalue-:'All file states' do. statevalue=.'' end.
startdate=.filterdate 'start';'usefrom'
finishdate=.filterdate 'finish';'useto'
folderpath;(effrecursive'');(get 'name');(get 'extension');(get 'minsize');(get 'maxsize');startdate;finishdate;statevalue;(get 'sort');(0".wd 'get descending value');page;(0".wd 'get hide value');pagecapacity;get 'pathfilter'
)
query=:3 :0
if. crossmode do.
 querysort=:sortstate''   NB. keep the Sort-box change detector current (otherwise re-selecting the previous sort is ignored)
 msquery''
 return.
end.
if. -.loaded do. return. end.
querysort=:sortstate''
'query' request queryargs''
)
NB. One entry per database; snapshot selection retains all recorded scans/scopes.
addcatalogue=:3 :0
'path kind'=.y
label=.'Catalogue | ',path
paths=.tolower each (0{"1 cataloguechoices) rplc each (< '\'),each <'/'
key=.tolower path rplc '\';'/'
idx=.paths i.<key
row=.path;kind;label
if. idx=#cataloguechoices do.
 cataloguechoices=:cataloguechoices,row
else.
 cataloguechoices=:row idx}cataloguechoices
end.
)
refreshcatalogues=:3 :0
'saved' wditems 2{"1 cataloguechoices
paths=.tolower each (0{"1 cataloguechoices) rplc each (< '\'),each <'/'
idx=.paths i.<tolower currentdatabase rplc '\';'/'
if. idx=#paths do. idx=._1 end.
wd 'set saved select ',":idx
if. #currentdatabase do. wd 'set saved tooltip *',display currentdatabase end.
)
setfolder=:3 :0
folderpath=:y
text=.y
if. 0=#text do. text=.'(root)' end.
'directory' settext text
if. dbui do.
 treeselected=:y
 treeallmode=:y-:''
 treeexpandto y
 if. treeloaded*.-.treeskiprefresh do. treerefresh'' end.   NB. a click in the tree already shows the right row; redrawing would swallow a double-click
end.
i.0 0
)
NB. Loading identity stays visible while the worker reports changing phases.
cataloguedescription=:3 :0
path=.currentdatabase rplc '\';'/'
name=.>{:fpathname path
'Selected catalogue: ',name,LF,'Path: ',path
)
opendatabase=:3 :0
if. busy do. return. end.
loaded=:0
currentdatabase=:y
addcatalogue y;'auto'
options=:0$a:
wd 'set snapshot items'
setfolder ''
refreshcatalogues''
NB. Detect the recorded schema in the worker; never guess from a UI mode/filename.
'snapshots' request 'auto';y;ARCHIVE_UUID
)
NB. ---- Catalogue chooser: lists only catalogue databases -----------------------------------------------------------
NB. The native open dialog cannot hide files by name, so "Browse for catalogue" uses this small chooser instead. It lists
NB. sub-folders and *.sqlite, *.sqlite3 and *.db files, and never the derived *.browser-index.sqlite indexes (nor -wal,
NB. -shm, lock or journal files). Opening an index as a catalogue is additionally refused by the helper.
CHOOSEFORM=:0 :0
pc chooser;pn "Browse for catalogue";
bin v;
bin h;cc cdrivelabel static;cn "Drive";cc cdrive combobox;set cdrive sizepolicy expanding fixed;bin z;
bin h;cc cpathlabel static;cn "Folder";cc cpath edit;cc cup button;cn "Up";cc cgo button;cn "Go";bin z;
minwh 600 320;cc clist listbox;
bin h;cc cinfo static;bin s;cc cregister button;cn "Register all catalogues in this folder...";cc copen button;cn "Open";cc cclose button;cn "Cancel";bin z;
bin z;
)
chooserdir=:''
chooseritems=:0$a:
chooserdrives=:0$a:
endswith=:4 :0
x-:(-#x){.y
)
iscataloguefile=:3 :0
n=.tolower y
if. '.browser-index.sqlite' endswith n do. 0 return. end.
+./('.sqlite' endswith n),('.sqlite3' endswith n),('.db' endswith n)
)
NB. Available Windows drive roots and their volume labels. GetVolumeInformationA is read-only; drives without
NB. accessible media remain selectable and simply use their drive letter as the label.
chooserdrivelabel=:3 :0
root=.y,'\'
try.
 'rc input label capacity serial maximum flags filesystem fscapacity'=.'kernel32 GetVolumeInformationA i *c *c i *i *i *i *c i' cd root;(256#{.a.);256;(,0);(,0);(,0);(64#{.a.);64
 if. rc do.
  label=.({.~ i.&({.a.)) label
  if. #label do. y,'  -  ',label return. end.
 end.
catch. end.
y
)
chooserloaddrives=:3 :0
roots=.0$a:
labels=.0$a:
mask=.'kernel32 GetLogicalDrives > i' cd ''
for_i. i.26 do.
 if. 1=2|<.mask%2^i do.
  root=.(i{'ABCDEFGHIJKLMNOPQRSTUVWXYZ'),':'
  roots=.roots,<root
  labels=.labels,<chooserdrivelabel root
 end.
end.
chooserdrives=:roots
wd 'psel chooser'
wd 'set cdrive items ',; (DEL,each display each labels),each DEL
i.0 0
)
NB. y: directory ('' lists the drives). Returns boxed items, each a box holding (kind;name), kind d (folder) or f (file).
choosercatalogues=:3 :0
dirsl=.0$a:
filesl=.0$a:
if. 0=#y do.
 mask=.'kernel32 GetLogicalDrives > i' cd ''
 for_i. i.26 do.
  if. 1=2|<.mask%2^i do. dirsl=.dirsl,<'d';(i{'ABCDEFGHIJKLMNOPQRSTUVWXYZ'),':' end.
 end.
 dirsl return.
end.
listing=.1!:0 <jpathsep y,'/*'
if. 0=#listing do. i.0 return. end.
dirflags=.'d'=4{"1 >4{"1 listing
names=.{."1 listing
for_i. i.#names do.
 name=.>i{names
 if. i{dirflags do.
  if. -.(name-:,'.')+.name-:'..' do. dirsl=.dirsl,<'d';name end.
 elseif. iscataloguefile name do.
  filesl=.filesl,<'f';name
 end.
end.
dirsl,filesl
)
chooserpath=:3 :0
if. '/'={:chooserdir do. chooserdir else. chooserdir,'/' end.
)
choosershow=:3 :0
dir=.y
if. (3<#dir)*.'/'={:dir do. dir=.}:dir end.
chooserdir=:dir
items=.choosercatalogues dir
chooseritems=:items
labels=.0$a:
for_i. i.#items do.
 it=.>i{items
 labels=.labels,<(((>0{it)-:'d'){::'      ';'[dir]  '),>1{it
end.
wd 'psel chooser'
wd 'set cpath text *',display dir
 drive=.2{.dir
 dix=.chooserdrives i.<drive
 if. dix<#chooserdrives do. wd 'set cdrive select ',":dix end.
wd 'set clist items ',; (DEL,each display each labels),each DEL
wd 'set cinfo text *',(":#items),' item(s); only catalogue databases are listed'
i.0 0
)
chooseropenselected=:3 :0
wd 'psel chooser'
idx=.0".wd 'get clist select'
if. (idx<0)+.idx>:#chooseritems do. i.0 0 return. end.
it=.>idx{chooseritems
name=.>1{it
if. (>0{it)-:'d' do.
 if. 0=#chooserdir do. choosershow name else. choosershow (chooserpath''),name end.
else.
 path=.(chooserpath''),name
 wd 'psel chooser;pclose;psel catalogue'
 lastbrowse=:parentdir path
 savepreferences''
 opendatabase path
end.
i.0 0
)
chooser_copen_button=:chooseropenselected
chooser_clist_button=:chooseropenselected
chooser_cup_button=:3 :0
d=.chooserdir
if. 0=#d do. i.0 0 return. end.
if. (3=#d)*.'/'={:d do.
 choosershow ''
 i.0 0 return.
end.
pos=.d i:'/'
if. pos<0 do. choosershow '' else. choosershow pos{.d end.
i.0 0
)
chooser_cgo_button=:3 :0
wd 'psel chooser'
choosershow wd 'get cpath text'
i.0 0
)
chooser_cdrive_select=:3 :0
wd 'psel chooser'
idx=.0".wd 'get cdrive select'
if. (idx<0)+.idx>:#chooserdrives do. i.0 0 return. end.
choosershow (>idx{chooserdrives),'/'
i.0 0
)
chooser_cregister_button=:3 :0
folder=.chooserdir
if. 0=#folder do.
 wd 'psel chooser'
 idx=.0".wd 'get cdrive select'
 if. -. (idx<0)+.idx>:#chooserdrives do. folder=.(>idx{chooserdrives),'/' end.
end.
if. 0=#folder do. i.0 0 return. end.
wd 'psel chooser;pclose;psel catalogue'
syncopen folder
i.0 0
)
chooser_cclose_button=:3 :0
wd 'psel chooser;pclose;psel catalogue'
i.0 0
)
chooser_close=:chooser_cclose_button
catalogue_browse_button=:3 :0
if. busy do. return. end.
try.
 if. wdisparent 'chooser' do. wd 'psel chooser;pclose;msgs' end.
 wd CHOOSEFORM
 chooserloaddrives''
 start=.browsedirectory''
 choosershow start
 wd 'pshow;'
catch.
 (13!:12'') fwrite SESSION,'/browse-error.txt'
 'status' settext 'Could not open the catalogue chooser. See browse-error.txt in the private session.'
end.
)
catalogue_saved_select=:3 :0
if. busy do. return. end.
wd 'psel catalogue'
idx=.0".wd 'get saved select'
if. (idx<0)+.idx>:#cataloguechoices do. return. end.
opendatabase >(<idx,0){cataloguechoices
)
catalogue_snapshot_select=:3 :0
if. busy do. return. end.
idx=.0".snapshot_select
if. (idx<0)+.idx>:#options do. return. end.
currentoption=:>idx{options
loaded=:0
'open' request >{.currentoption
)
catalogue_search_button=:3 :0
page=:0
query''
)
catalogue_root_button=:3 :0
if. busy do. return. end.
setfolder ''
catalogue_search_button''
)
catalogue_up_button=:3 :0
if. busy do. return. end.
path=.folderpath
pos=.path i:'/'
if. pos=#path do. path=.'' else. path=.pos{.path end.
setfolder path
catalogue_search_button''
)
NB. Index into `children` of the highlighted child folder (_1 when none). The folder table may be shown in a
NB. different (sorted) order from `children`, so selection is mapped back through folderorder.
selectedfolderindex=:3 :0
if. usefoldertable do.
 if. (foldersel<0)+.foldersel>:#folderorder do. _1 else. foldersel{folderorder end.
else.
 0".folders_select
end.
)
catalogue_folders_button=:3 :0
if. busy+.modalactive'' do. return. end.
idx=.selectedfolderindex''
if. (idx<0)+.idx>:#children do. return. end.
setfolder >(<idx,0){children
catalogue_search_button''
)
catalogue_openfolder_button=:catalogue_folders_button
catalogue_foldertable_mark=:3 :0
try.
 cell=.0".'foldertable' wdget wd 'qd'
 foldersel=:{.cell
catch. end.
)
catalogue_foldertable_mbldbl=:3 :0
catalogue_foldertable_mark''
catalogue_folders_button''
)
catalogue_recursive_button=:catalogue_search_button
NB. Sort box and Descending box: query only when the sort really changed (header clicks set both boxes first).
sortstate=:3 :0
wd 'psel catalogue'
(0".wd 'get sort select'),0".wd 'get descending value'
)
catalogue_sort_select=:3 :0
if. (sortstate'')-.@-:querysort do. catalogue_search_button'' end.
)
catalogue_descending_button=:catalogue_sort_select
catalogue_clear_button=:3 :0
invdrillclear''
for_name.;:'name extension pathfilter minsize maxsize' do. (>name) settext '' end.
wd 'set state select 0;set hide value 0;set usefrom value 0;set useto value 0'
catalogue_search_button''
)
catalogue_previous_button=:3 :0
if. busy do. return. end.
page=:0>.page-1
query''
)
catalogue_next_button=:3 :0
if. busy do. return. end.
if. (pagecapacity*>:page)<matchcount do.
 page=:>:page
 query''
end.
)
catalogue_pagesize_select=:3 :0
pagecapacity=:100 500 1000{~0".wd 'get pagesize select'
catalogue_search_button''
)
NB. ---- DC3: directory tree (database-backed engine only) -------------------------------------------------------------
NB. A lazy Explorer-style tree in a listbox: each line is indented by depth with '+' (collapsed) or '-' (expanded) in front
NB. of directories that have sub-directories. Children are fetched from the Python helper only when a node is expanded.
NB. The first line, "All files", is List All (the whole catalogue); any other line shows that directory's own files, plus
NB. its sub-directories' files when "Include descendants" is ticked.
dbui=:0
treeloaded=:0
treeparents=:0$a:
treekids=:0$a:
treeexpanded=:0$a:
treeselected=:''
treeallmode=:1
treerows=:(0,7)$a:
treepending=:''
treetarget=:_1
rootfiles=:0
treereset=:3 :0
treeloaded=:0
treeparents=:0$a:
treekids=:0$a:
treeexpanded=:0$a:
treeselected=:''
treeallmode=:1
treerows=:(0,7)$a:
treepending=:''
treetarget=:_1
i.0 0
)
effrecursive=:3 :0
if. dbui do. (treeallmode*.treeselected-:'')+.0".wd 'get recursive value' else. 0".wd 'get recursive value' end.
)
treekidsof=:3 :0
i=.treeparents i. <y
if. i<#treeparents do. >i{treekids else. (0,7)$a: end.
)
treestore=:4 :0
i=.treeparents i. <x
if. i<#treeparents do.
 treekids=:(<y) i}treekids
else.
 treekids=:treekids,<y
 treeparents=:treeparents,<x
end.
i.0 0
)
NB. y: table of kids rows (any parents): store each parent's rows
treestoreall=:3 :0
if. 0=#y do. i.0 0 return. end.
for_p. ~.0{"1 y do.
 pp=.>p
 (pp) treestore ((<pp) -:&> 0{"1 y)#y
end.
i.0 0
)
treenode=:3 :0
i=.(0{"1 treerows) i. <y
if. i<#treerows do. i{treerows else. '' end.
)
treewalk=:3 :0
'p d'=.y
k=.treekidsof p
for_r. k do.
 path=.>1{r
 treerows=:treerows,(<path),(<d),2 3 4 5 6{r
 if. (<path) e. treeexpanded do. treewalk path;d+1 end.
end.
i.0 0
)
NB. The tree is a two-column table: column 0 holds the + / - marker, column 1 the indented folder name and file count.
NB. Clicking a marker cell expands or collapses that folder; clicking the name selects it and lists its files;
NB. double-clicking a row does what its marker does.
treecells=:3 :0
cells=.(0,2)$a:
cells=.cells,'';'All files  (',(":rootfiles),')'
for_r. treerows do.
 'path depth name sn bytes hc dn'=.r
 marker=.''
 if. 0<0".>hc do. marker=.(((<>path) e. treeexpanded){::'+';'-') end.
 cells=.cells,marker;((2*>depth)#' '),(>name),'  (',(>sn),')'
end.
cells
)
treedisplay=:3 :0
wd 'psel catalogue'
cells=.treecells''
wd 'set dirtree shape ',(":#cells),' 2'
wd 'set dirtree hdr "" "Directory tree (files below)"'
wd 'set dirtree protect 1'
wd 'set dirtree data ',; (DEL,each display each ,cells),each DEL
try. wd 'set dirtree colsizing interactive stretchlast' catch. end.   NB. enhanced JQt only; others keep stretch
wd 'set dirtree colwidth 30 400'
idx=.0
if. #treeselected do.
 hit=.(0{"1 treerows) i. <treeselected
 if. hit<#treerows do. idx=.>:hit end.
end.
wd 'set dirtree select ',(":idx),' 1'
i.0 0
)
treerefresh=:3 :0
treerows=:(0,7)$a:
treewalk '';0
treedisplay''
)
NB. Make the ancestors of y expanded (y itself is left as it is).
treeexpandto=:3 :0
if. 0=#y do. i.0 0 return. end.
parts=.}:<;._1 '/',y
acc=.''
for_p. parts do.
 if. #acc do. acc=.acc,'/' end.
 acc=.acc,>p
 if. -.(<acc) e. treeexpanded do. treeexpanded=:treeexpanded,<acc end.
end.
i.0 0
)
treeskiprefresh=:0
treeselectpath=:3 :0
treeselected=:y
treeallmode=:y-:''
treeskiprefresh=:1
setfolder y
treeskiprefresh=:0
catalogue_search_button''
i.0 0
)
NB. Row 0 is All files; row n is treerows row n-1.
treepathat=:3 :0
if. (y<1)+.y>#treerows do. '' else. >0{(y-1){treerows end.
)
treeselectrow=:3 :0
if. busy+.-.dbui do. i.0 0 return. end.
if. (y<0)+.y>#treerows do. i.0 0 return. end.
path=.treepathat y
if. (path-:treeselected)*.(0<#path)+.treeallmode do. i.0 0 return. end.   NB. same folder, or root already showing All files
treeselectpath path
)
catalogue_dirtree_select=:3 :0
treeselectrow {.0".dirtree_select
)
NB. Cell clicked in the tree table: marker column toggles, name column selects.
treecell=:3 :0
cell=.0".'dirtree' wdget wd 'qd'
2{.cell
)
NB. mbldown is raised for every click (even on the already-selected cell); mark only when the current cell changes
NB. (arrow keys, first click). Marker cells toggle on mbldown; name cells select (on either event; selecting is idempotent).
NB. A click that arrives while a query is still running (a double-click right after the first click) is remembered
NB. and carried out as soon as the worker is idle, so no click is ever lost.
treedefer=:''
treedeferrun=:3 :0
if. (0=#treedefer)+.busy+.-.dbui do. i.0 0 return. end.
d=.treedefer
treedefer=:''
'act path'=.d
if. act-:'toggle' do. treetogglepath path else. treeselectpath path end.
i.0 0
)
catalogue_dirtree_mbldown=:3 :0
if. -.dbui do. i.0 0 return. end.
'row col'=.treecell''
if. col=0 do.
 if. busy do. treedefer=:'toggle';treepathat row else. treetogglerow row end.
else.
 if. busy do. treedefer=:'select';treepathat row else. treeselectrow row end.
end.
i.0 0
)
catalogue_dirtree_mark=:3 :0
if. busy+.-.dbui do. i.0 0 return. end.
'row col'=.treecell''
if. (col>0)*.-.busy do. treeselectrow row end.
i.0 0
)
catalogue_dirtree_mbldbl=:3 :0
NB. the marker already toggled on its own click; a double-click anywhere else on the row acts like the marker
if. -.dbui do. i.0 0 return. end.
'row col'=.treecell''
if. col>0 do.
 if. busy do. treedefer=:'toggle';treepathat row else. treetogglerow row end.
end.
i.0 0
)
NB. Expand the selected node (fetch its children the first time).
NB. Expand (fetching the children the first time) / collapse the folder at `path`.
treeexpandpath=:3 :0
path=.y
if. (0=#path)+.busy do. i.0 0 return. end.
node=.treenode path
if. 0=#node do. i.0 0 return. end.
if. 0=0".>5{node do. i.0 0 return. end.
if. -.(<path) e. treeexpanded do. treeexpanded=:treeexpanded,<path end.
if. (treeparents i. <path)<#treeparents do.
 treerefresh''
else.
 treepending=:path
 'tree' request path
end.
i.0 0
)
treecollapsepath=:3 :0
if. (0=#y)+.busy do. i.0 0 return. end.
treeexpanded=:treeexpanded-.<y
treerefresh''
)
treetogglepath=:3 :0
if. 0=#y do. i.0 0 return. end.
if. (<y) e. treeexpanded do. treecollapsepath y else. treeexpandpath y end.
i.0 0
)
treetogglerow=:3 :0
treetogglepath treepathat y
)
treeexpandnode=:3 :0
treeexpandpath treeselected
)
treecollapsenode=:3 :0
treecollapsepath treeselected
)
catalogue_expand_button=:treeexpandnode
catalogue_collapse_button=:treecollapsenode
catalogue_collapseall_button=:3 :0
if. busy do. i.0 0 return. end.
treeexpanded=:0$a:
treerefresh''
)
catalogue_dirtree_button=:3 :0
if. busy+.-.dbui do. i.0 0 return. end.
if. (<treeselected) e. treeexpanded do. treecollapsenode'' else. treeexpandnode'' end.
)
treereply=:3 :0
'kids rf rb'=.y
if. (treepending-:'')*.#rf do. rootfiles=:{.rf end.
treestoreall kids
if. -.(treeparents i. <treepending)<#treeparents do. treepending treestore (0,7)$a: end.
treerefresh''
)
locatereply=:3 :0
'dir position direct kids'=.y
treestoreall kids
treeexpandto dir
treeselected=:dir
if. discexplorepending do.
 discexplorepending=:0
 wd 'set recursive value 0'
else.
 for_name.;:'name extension pathfilter minsize maxsize' do. (>name) settext '' end.
 wd 'set state select 0;set hide value 0;set usefrom value 0;set useto value 0;set recursive value 0'
end.
setfolder dir
treeallmode=:0
treerefresh''
page=:0>. <.position%pagecapacity
treetarget=:(position>:0){::_1;pagecapacity|position
query''
)
catalogue_locate_button=:3 :0
if. busy+.((-.dbui)*.-.crossmode)+.0=#pageids do. i.0 0 return. end.
cell=.0".'files' wdget wd 'qd'
row=.{.cell
if. (row<0)+.row>:#pageids do.
 'status' settext 'Select a file in the list first, then Locate in tree.'
 i.0 0 return.
end.
if. crossmode do. mslocate row return. end.
'locate' request (row{pageids);(get 'sort');0".wd 'get descending value'
)
catalogue_files_mbldbl=:3 :0
try. catalogue_files_mark'' catch. end.
catalogue_locate_button''
)
NB. Switch between the directory-tree layout (database-backed engine) and the previous child-folder layout.
setuimode=:3 :0
dbui=:y
wd 'psel catalogue'
wd 'set dirtree visible ',(":y),';set dirlabel visible ',(":y),';set expand visible ',(":y),';set collapse visible ',(":y),';set collapseall visible ',(":y),';set locate visible ',":y
wd 'set recursive value ',":-.y   NB. tree: a folder shows its own files unless "Include descendants" is ticked
wd 'set folders visible ',(":(-.y)*.-.usefoldertable),';set foldertable visible ',(":(-.y)*.usefoldertable),';set childlabel visible ',(":-.y),';set openfolder visible ',":-.y
i.0 0
)
NB. ---- DC5: cross-drive search ---------------------------------------------------------------------------------------
NB. A third view beside "Directory tree" and single-catalogue List All. It searches the portable index of every registered
NB. catalogue (or the checked subset) with the same filters, and merges the results in the Python helper, globally sorted,
NB. one page at a time. Nothing is loaded wholesale and no master index exists. 20,000 or more matches first open a summary
NB. (per-catalogue counts with check boxes); that threshold is only a user-interface decision, never a result limit.
crossmode=:0
msthreshold=:20000
msreg=:0$a:
mssel=:0$a:
msaccepted=:''
msdlgitems=:0$a:
mspendingop=:''
msrefs=:0$a:
msdbsused=:0$a:
msloc=:''
msshowonly=:0
mskey=:''
msU=:0$a:
NB. DC6A: spec of the Inventory row being explored in the cross-drive view ('' when none) and its readable description.
msinventory=:''
msinvdesc=:''
NB. hex decoding of helper text (the model has its own copy; the GUI needs one for the catalogue lists)
hexdigitsapp=:'0123456789ABCDEF'
unhex=:3 :0
if. 0=#y do. '' return. end.
a.{~16 #."1 (_2 ]\ hexdigitsapp i. y)
)
msget=:4 :0
i=.({."1 y) i. <x
if. i<#y do. >(<i,1){y else. '' end.
)
mscommas=:3 :0
t=.":y
r=.''
while. 3<#t do.
 r=.',',(_3{.t),r
 t=.}:}:}:t
end.
t,r
)
msfilterkey=:3 :0
a=.queryargs''
3!:1 ((0 1 2 3 4 5 6 7 8 12 14{a),<msinventory)
)
msdbtext=:3 :0
if. 0=#y do. '' return. end.
}.;LF,each y
)
msregistered=:3 :0
r=.0$a:
for_f. msreg do.
 q=.>f
 if. (>5{q)-:'ok' do. r=.r,<unhex >1{q end.
end.
r
)
mssend=:3 :0
NB. y: operation;database text;extra (key;value) pairs. Sends it with the current filters.
'op dbs extra'=.y
mspendingop=:op
'ms' request (<op),(<(queryargs''),<msinventory),(<dbs),<extra
)
setcrossmode=:3 :0
crossmode=:y
wd 'psel catalogue'
wd 'set mscat visible ',(":y),';set mssumbtn visible ',(":y),';set selmark visible ',":y
tree=.(-.y)*.dbui
wd 'set dirtree visible ',(":tree),';set dirlabel visible ',(":tree),';set expand visible ',(":tree),';set collapse visible ',(":tree),';set collapseall visible ',":tree
if. y do. wd 'set locate visible 1' end.
i.0 0
)
catalogue_viewmode_select=:3 :0
if. busy do. i.0 0 return. end.
want=.0".wd 'get viewmode select'
if. want=crossmode do. i.0 0 return. end.
if. -.want do. invdrillclear'' end.
if. want do.
 setcrossmode 1
 msaccepted=:''
 'status' settext 'Cross-drive search: set the filters and press Apply filters. Catalogues... chooses which catalogues are searched.'
 if. 0=#msreg do.
  mssend 'mscatalogues';'';0$a:
 else.
  catalogue_search_button''
 end.
else.
 setcrossmode 0
 if. loaded do. catalogue_search_button'' else. 'status' settext 'Choose a catalogue to browse.' end.
end.
i.0 0
)
msquery=:3 :0
if. 0=#msreg do. i.0 0 return. end.
if. 0=#mssel do.
 'status' settext 'No catalogue is selected. Use Catalogues... to choose at least one.'
 i.0 0 return.
end.
key=.msfilterkey''
if. (key-:msaccepted)*.0=msshowonly do.
 msdbsused=:mssel
 mssend 'mspage';(msdbtext mssel);0$a:
else.
 mskey=:key
 mssend 'mscount';(msdbtext msregistered'');0$a:
end.
i.0 0
)
NB. Reply to a helper 'ms' request: texts;nums;rows;U lines;Q lines (boxed)
msreply=:3 :0
'texts nums rows ulines qlines'=.y
select. mspendingop
case. 'mscatalogues' do.
 msreg=:qlines
 mssel=:msregistered''
 if. #msprefer do.
  mssel=:(mssel e. msprefer)#mssel
  msprefer=:0$a:
 end.
 if. 0=#mssel do.
  'status' settext 'No registered catalogue is available. Scan or open a catalogue first.'
 else.
  catalogue_search_button''
 end.
case. 'mscount' do.
 msU=:ulines
 mscountreply''
case. 'mspage' do.
 mspagereply y
case. 'msdetail' do.
 showdetails 'text' msget texts
case. 'msexport' do.
 'status' settext display 'text' msget texts
end.
i.0 0
)
mscountfor=:3 :0
for_u. msU do.
 f=.>u
 if. (unhex >1{f)-:y do.
  if. (>2{f)-:'ok' do. 0".>3{f return. end.
 end.
end.
0
)
msstatusfor=:3 :0
for_u. msU do.
 f=.>u
 if. (unhex >1{f)-:y do.
  if. -.(>2{f)-:'ok' do. 'UNAVAILABLE: ',unhex >2{f return. end.
 end.
end.
''
)
mscountreply=:3 :0
total=.+/>mscountfor each mssel
if. msshowonly+.(total>:msthreshold)*.-.msaccepted-:mskey do.
 mssummaryshow''
else.
 msaccepted=:mskey
 msdbsused=:mssel
 mssend 'mspage';(msdbtext mssel);0$a:
end.
i.0 0
)
mspagereply=:3 :0
'texts nums rows ulines qlines'=.y
msU=:ulines
msrefs=:0{"1 rows
pageids=:i.#rows
shown=.(0,5)$a:
for_r. rows do. shown=.shown,}.r end.
matches=.0".'matchcount' msget nums
render (<shown),(<(0,3)$a:),(<'totaltext' msget texts),(<'selectiontext' msget texts),(<'coverage' msget texts),(<pageids),(<matches),<0 2$a:
'status' settext 'Cross-drive search • ',(":#mssel),' catalogue(s) selected • ',(":pagecapacity),' results per page • Summary... shows the per-catalogue counts'
i.0 0
)
NB. ---- summary / catalogue selection dialog ----
MSFORM=:0 :0
pc mssum;pn "Cross-drive search: catalogues";
bin v;
cc mstitle static;
minwh 720 280;cc mslist listbox;
bin h;cc mssync button;cn "Synchronize Catalogue Folder...";cc mstoggle button;cn "Check / uncheck";cc msall button;cn "Select all";cc msnone button;cn "Deselect all";bin s;cc mstotal static;bin z;
bin h;cc mspagelabel static;cn "Results per page";cc mspagesel combobox;set mspagesel items 100 500 1000;bin s;cc msrefine button;cn "Refine filters";cc msview button;cn "View selected results";bin z;
bin z;
)
msdlgrefresh=:3 :0
items=.0$a:
for_f. msreg do.
 q=.>f
 db=.unhex >1{q
 label=.unhex >2{q
 where=.(unhex >3{q),' ',unhex >4{q
 bad=.msstatusfor db
 if. -.(>5{q)-:'ok' do. bad=.'UNAVAILABLE: the catalogue file is missing' end.
 if. #bad do.
  items=.items,<'[ ] ',label,'   ',bad
 else.
  mark=.(<db) e. mssel
  items=.items,<((mark{::'[ ] ';'[x] '),label,'   (',where,')   ',(mscommas mscountfor db),' matches')
 end.
end.
msdlgitems=:items
total=.+/>mscountfor each mssel
wd 'psel mssum'
wd 'set mslist items ',; (DEL,each display each items),each DEL
wd 'set mstotal text *',(mscommas total),' matching records in ',(":#mssel),' selected catalogue(s)'
wd 'set mstitle text *',(mscommas total),' matches. ',((total>:msthreshold){::'They are shown directly.';'That is 20,000 or more: review the catalogues, refine the filters, or view all of them.')
i.0 0
)
mssummaryshow=:3 :0
if. wdisparent 'mssum' do. wd 'psel mssum;pclose;msgs' end.
wd MSFORM
wd 'set mspagesel select ',":100 500 1000 i. pagecapacity
msdlgrefresh''
wd 'pshow;'
i.0 0
)
mssum_mslist_button=:3 :0
wd 'psel mssum'
idx=.0".wd 'get mslist select'
if. (idx<0)+.idx>:#msreg do. i.0 0 return. end.
q=.>idx{msreg
if. -.(>5{q)-:'ok' do. i.0 0 return. end.
db=.unhex >1{q
if. 0<#msstatusfor db do. i.0 0 return. end.
if. (<db) e. mssel do. mssel=:mssel-.<db else. mssel=:mssel,<db end.
msdlgrefresh''
wd 'set mslist select ',":idx
i.0 0
)
mssum_mstoggle_button=:mssum_mslist_button
mssum_msall_button=:3 :0
r=.0$a:
for_d. msregistered'' do.
 if. 0=#msstatusfor >d do. r=.r,d end.
end.
mssel=:r
msdlgrefresh''
)
mssum_msnone_button=:3 :0
mssel=:0$a:
msdlgrefresh''
)
mssum_mspagesel_select=:3 :0
wd 'psel mssum'
pagecapacity=:100 500 1000{~0".wd 'get mspagesel select'
i.0 0
)
mssum_msrefine_button=:3 :0
wd 'psel mssum;pclose;psel catalogue'
msshowonly=:0
'status' settext 'Refine the filters and press Apply filters. Your search criteria are kept; Summary... returns to the catalogue counts.'
i.0 0
)
mssum_close=:mssum_msrefine_button
mssum_msview_button=:3 :0
wd 'psel mssum;pclose;psel catalogue'
wd 'set pagesize select ',":100 500 1000 i. pagecapacity
msshowonly=:0
if. 0=#mssel do.
 'status' settext 'No catalogue is selected.'
 i.0 0 return.
end.
msaccepted=:mskey
page=:0
msdbsused=:mssel
mssend 'mspage';(msdbtext mssel);0$a:
i.0 0
)
catalogue_mscat_button=:3 :0
if. busy+.-.crossmode do. i.0 0 return. end.
if. 0=#msreg do. syncopen'' return. end.   NB. nothing registered yet: offer to register a whole catalogue folder
msshowonly=:1
mskey=:msfilterkey''
mssend 'mscount';(msdbtext msregistered'');0$a:
i.0 0
)
catalogue_mssumbtn_button=:catalogue_mscat_button
NB. Locate from a cross-drive result: open that catalogue as a single catalogue and show the file in its tree.
mslocate=:3 :0
ref=.>y{msrefs
p=.<;._1 ':',ref
db=.>(0".>0{p){msdbsused
msloc=:(0".>1{p);(get 'sort');0".wd 'get descending value'
wd 'psel catalogue;set viewmode select 0'
setcrossmode 0
opendatabase db
i.0 0
)
NB. Browser-index progress (catalogue_indexer.py runs as its own process after a scan, a Refresh or a registration).
NB. Status line format: state|catalogue|phase|done|total|snapshot|snapshots|message.
lastindexstatus=:''
indexstatus=:3 :0
f=.SESSION,'/index-status.txt'
if. fexist f do.
 t=.fread f
 if. 2=3!:0 t do.
  p=.<;._1 '|',t
  if. 8=#p do.
   state=.>0{p
   if. state-:'running' do.
    'status' settext 'Building the browser index for ',(display >1{p),' (',(>2{p),' ',(>3{p),' of ',(>4{p),'; snapshot ',(>5{p),' of ',(>6{p),'). Cancel calculation stops it; the catalogue is not affected.'
    lastindexstatus=:t
   elseif. -.t-:lastindexstatus do.
    lastindexstatus=:t
    'status' settext 'Browser index for ',(display >1{p),': ',state,'. ',display >7{p
   end.
  end.
 end.
end.
i.0 0
)
catalogue_cancel_button=:3 :0
'cancel' fwrite SESSION,'/cancel'
'cancel' fwrite SESSION,'/index-cancel'
'status' settext 'Cancellation requested; awaiting engine checkpoint. Reopen snapshot after cancellation.'
)
catalogue_details_button=:3 :0
if. busy+.0=#pageids do. return. end.
cell=.0".'files' wdget wd 'qd'
row=.{.cell
if. (row<0)+.row>:#pageids do. return. end.
if. crossmode do.
 mssend 'msdetail';(msdbtext msdbsused);<'ref';>row{msrefs
 return.
end.
'detail' request row{pageids
)
exportchooser=:3 :0
folder=.2!:5 'USERPROFILE'
if. 2~:3!:0 folder do. folder=.manageddirectory else. folder=.folder,'/Documents' end.
DEL,y,DEL,' ',DEL,folder,DEL,' ',DEL,'CSV (*.csv)|All files (*)',DEL
)
NB. Exports every matching row (not just the page) to a CSV chosen by the owner; never touches source drives.
catalogue_export_button=:3 :0
if. busy+.-.loaded+.crossmode do. return. end.
try.
 filename=.mbsave exportchooser 'Export all matching files to CSV'
 if. #filename do.
  if. -.'.csv'-:tolower _4{.filename do. filename=.filename,'.csv' end.
  querysort=:sortstate''
  if. crossmode do.
   mssend 'msexport';(msdbtext mssel);<'destination';filename
  else.
   'export' request (queryargs''),<filename
  end.
 end.
catch.
 (13!:12'') fwrite SESSION,'/export-error.txt'
 'status' settext 'Could not open the export dialog. See export-error.txt in the private session.'
end.
)
catalogue_errors_button=:3 :0
if. -.loaded do. return. end.
'errors' request ''
)
NB. Offline Help works without a browser, network or extra Qt modules. OFFLINE_HELP.txt stays the plain-text source (readable
NB. on its own); it is shown in a rich-text (QTextEdit) viewer for a comfortable reading width, spacing and heading hierarchy.
NB. Blank lines separate paragraphs, a line with no lower-case letters is a heading, the first heading is the title.
HELPCSS=:'<style>body{font-family:"Segoe UI",Arial,sans-serif;font-size:11pt;color:#1b1b1b;}h1{font-size:20pt;font-weight:600;margin-top:6px;margin-bottom:4px;}h2{font-size:14pt;font-weight:600;color:#1f4e79;margin-top:28px;margin-bottom:8px;}p{margin-top:0px;margin-bottom:12px;line-height:140%;}</style>'
helpesc=:3 :0
('>';'&gt;') rplc~ ('<';'&lt;') rplc~ ('&';'&amp;') rplc~ y
)
helphtml=:3 :0
t=.y-.CR
if. LF~:{:t do. t=.t,LF end.
out=.''
text=.''
nlines=.0
title=.1
lns=.(<;._2 t),<''
for_i. i.#lns do.
 s=.>i{lns
 s=.s#~+./\.s~:' '
 head=.(0<#s)*.(s-:toupper s)*.(+./s e.'ABCDEFGHIJKLMNOPQRSTUVWXYZ')*.80>#s
 if. (0=#s)+.head do.
  if. nlines>0 do.
   out=.out,'<p>',(helpesc text),'</p>'
   text=.''
   nlines=.0
  end.
  if. head do.
   tag=.title{::'h2';'h1'
   title=.0
   out=.out,'<',tag,'>',(helpesc s),'</',tag,'>'
  end.
 else.
  if. nlines>0 do. text=.text,' ' end.
  text=.text,s
  nlines=.nlines+1
 end.
end.
HELPCSS,'<body><table width="680" align="center" cellpadding="0" cellspacing="0"><tr><td>',out,'</td></tr></table></body>'
)
HELPFORM=:0 :0
pc cataloguehelp;
pn "Drive Catalogue Help";
bin v;
minwh 760 450;cc body edith;set body sizepolicy expanding expanding;
cc done button;cn "Close";
bin z;
)
NB. DC6D: contextual Help. helpopen 'TOPIC' shows the same document with the section whose heading contains TOPIC first (after the
NB. title); helpopen '' shows it unchanged. Every consolidation window opens its own topic with F1 or its Help button.
helpishead=:3 :0
s=.y-.CR
s=.s#~+./\.s~:' '
(0<#s)*.(s-:toupper s)*.(+./s e.'ABCDEFGHIJKLMNOPQRSTUVWXYZ')*.80>#s
)
helpreorder=:4 :0
if. 0=#x do. y return. end.
t=.y-.CR
if. LF~:{:t do. t=.t,LF end.
lns=.<;._2 t
hi=.I. helpishead@> lns
pick=._1
for_i. hi do.
 if. (pick<0)*.+./x E. toupper >i{lns do. pick=.i end.
end.
if. (pick<1)+.2>#hi do. y return. end.
after=.hi#~hi>pick
stop=.(#lns)
if. #after do. stop=.{.after end.
section=.pick+i.stop-pick
head=.i.1{hi
order=.head,section,((i.#lns)-.head,section)
;LF,~each order{lns
)
helpopen=:3 :0
topic=.y
if. (0=#topic)*.wdisparent 'cataloguehelp' do. wd 'psel cataloguehelp;pshow' return. end.
if. wdisparent 'cataloguehelp' do. wd 'psel cataloguehelp;pclose' end.
wd HELPFORM
text=.fread APPROOT,'/OFFLINE_HELP.txt'
if. _1-:text do. text=.'Offline Help is missing. Restore OFFLINE_HELP.txt beside catalogue_app.ijs from the distribution ZIP.' end.
wd 'set body text *',helphtml topic helpreorder text
wd 'pmove 80 80 900 680;pshow'
)
catalogue_help_button=:3 :0
helpopen ''
)
catalogue_f1_fkey=:catalogue_help_button
consol_f1_fkey=:3 :0
helpopen 'CONSOLIDATION PROJECTS'
)
conproj_f1_fkey=:consol_f1_fkey
connew_f1_fkey=:consol_f1_fkey
conname_f1_fkey=:consol_f1_fkey
consrc_f1_fkey=:consol_f1_fkey
conmark_f1_fkey=:consol_f1_fkey
repo_f1_fkey=:3 :0
helpopen 'REPOSITORY CREATION'
)
inventory_f1_fkey=:3 :0
helpopen 'INVENTORY'
)
invcat_f1_fkey=:inventory_f1_fkey
catsel_f1_fkey=:3 :0
helpopen 'CATALOGUES, REGISTRATION'
)
consync_f1_fkey=:catsel_f1_fkey
scanplan_f1_fkey=:catalogue_help_button
detailsview_f1_fkey=:catalogue_help_button
cataloguehelp_f1_fkey=:catalogue_help_button
cataloguehelp_close=:3 :0
wd 'psel cataloguehelp;pclose;psel catalogue'
)
cataloguehelp_done_button=:cataloguehelp_close

DETAILFORM=:0 :0
pc detailsview;
pn "Recorded metadata / scan errors";
bin v;
minwh 850 500;cc body editm readonly;
cc done button;cn "Close";
bin z;
)
showdetails=:3 :0
if. wdisparent 'detailsview' do. wd 'psel detailsview;pclose;msgs' end.
wd DETAILFORM
NB. Plain text editor: recorded paths/messages never become HTML or file links.
wd 'set body text *',y
wd 'pshow;psel catalogue'
)
detailsview_close=:3 :0
wd 'psel detailsview;pclose;psel catalogue'
)
detailsview_done_button=:detailsview_close
render=:3 :0
renderclock=.6!:1''
'rows children totaltext selectiontext cover pageids matchcount provenance'=:y
'totals' settext totaltext
'selection' settext selectiontext
'coverage' settext cover
showtable''
showfolders''
bridgeattach''
showrowinfo _1
showorigin''
try.
 (('GUI control population',TAB,(":(6!:1'')-renderclock),LF)) fappend SESSION,'/load-timings.tsv'
catch. end.
'status' settext 'Metadata only • Snapshot is pinned until another is selected • ',(":pagecapacity),' records per page'
)
NB. Packaged launch only (the launcher sets DRIVE_CATALOGUE_EXIT_ON_CLOSE): the JQt Term window is hidden
NB. and closing the application ends this launch's own JQt event loop. JQt shows Term only after the startup
NB. script returns, so Term cannot be hidden at startup: the application timer finds it afterwards. Windows are
NB. matched by title AND by this process id, so other J sessions are never touched.
exitonclose=:(,'1')-:2!:5 'DRIVE_CATALOGUE_EXIT_ON_CLOSE'
termhidden=:0
termtries=:0
cdvalue=:3 :0
>{.y
)
hideterm=:3 :0
mypid=.cdvalue 'kernel32 GetCurrentProcessId > i' cd ''
title=.(u:'Term'),u:0
h=.0
hid=.0
for. i.32 do.
 h=.cdvalue 'user32 FindWindowExW > x x x x *w' cd 0;h;0;title
 if. h=0 do. break. end.
 r=.'user32 GetWindowThreadProcessId i x *i' cd h;,0
 if. mypid=>{:r do.
  'user32 ShowWindow > i x i' cd h;0
  hid=.1
 end.
end.
hid
)
lifecyclelog=:3 :0
try. (y,LF) fappend SESSION,'/term-lifecycle.txt' catch. end.
i.0 0
)
quitjqt=:3 :0
lifecyclelog 'orderly shutdown complete; ending this JQt session'
2!:55 ]0
i.0 0
)
NB. Presentation only: the 'File state' column is optional and hidden by default; the rows keep all five fields.
NB. JQt's table control forces equal-width, non-draggable columns (QHeaderView::Stretch in its constructor). With the
NB. verified runtime the Qt bridge (catalogue_qtbridge.ijs) makes the header interactive and fits the columns; without it
NB. (unknown runtime, opt-out, or any bridge failure) this is exactly the r7 table and hiding a column gives the rest
NB. more room.
filecolumntitles=:3 :0
(<'Filename'),(<'Folder'),(<'Logical size'),(<'Modified'),(statecolumn#<'File state'),<'Extension'
)
NB. DC4: visible, sortable Extension column (derived from the file name, as the Extension filter sees it), placed after
NB. Modified and the optional File state column so existing column indices are unchanged. colsort maps a table column
NB. to its Sort-box index (Filename Folder Size Modified State Extension).
fileext=:3 :0
i=.y i: '.'
if. (i>:#y)+.i<:0 do. '' else. i}.y end.
)
colsort=:3 :0
0 1 2 3,(statecolumn#4),5
)
filedisplay=:3 :0
shown=.(0,5+statecolumn)$a:
for_row. rows do.
 shown=.shown,(4{.row),(statecolumn#4{row),<fileext >0{row
end.
shown
)
showtable=:3 :0
wd 'psel catalogue'
n=.5+statecolumn
wd 'set files shape ',(":#rows),' ',":n
wd 'set files hdr Filename Folder "Logical size" Modified',(statecolumn#' "File state"'),' Extension'
wd 'set files protect 1'
wd 'set files data ',; (DEL,each display each ,filedisplay''),each DEL
hoverfile=:_2
if. filesattached do. applyfilesbridge'' end.
)

NB. ---- r8: columns, sorting, hover (all behind the Qt bridge; every path below is skipped when it is off) ----------
NB. Fit one table's columns: saved user widths win; the remaining columns are content-sized (JQt already did that
NB. on `set data`), capped, then grown/shrunk to the viewport. Returns the widths set.
FITCAP=:560
fitcolumns=:4 :0
NB. x: table id; y: column titles (boxed)
isfiles=.x-:'files'
prefix=.isfiles{::'folders|';'files|'
auto=.widths_catalogueqt_ x
if. 0=#auto do. i.0 return. end.
n=.#y
auto=.n{.auto
saved=.n$0
for_i. i.n do. saved=.((prefix,>i{y) getpref_catalogueqt_ colprefs) i}saved end.
user=.saved>0
cap=.auto<.FITCAP
if. isfiles do. flex=.n{.3 2 0 0 0 [ textmin=.n{.120 120 0 0 0 else. flex=.n{.1 0 0 [ textmin=.n{.160 0 0 end.
minw=.((flex>0)*textmin<.cap)+(flex<:0)*cap
w=.cap
view=.viewwidth_catalogueqt_ x
free=.-.user
if. (view>0)*.+./free do.
 avail=.view-+/user#saved
 fitted=.fitwidths_catalogueqt_ (free#cap);avail;(free#flex);(free#minw)
 w=.fitted (I.free)}w
end.
w=.(user#saved) (I.user)}w
setwidths_catalogueqt_ x;w
w
)
NB. Sort-arrow synchronisation. The Sort box and Descending box are the single source of truth for the files table.
syncfilesindicator=:3 :0
if. -.filesattached do. return. end.
wd 'psel catalogue'
s=.0".wd 'get sort select'
d=.0".wd 'get descending value'
s=.(colsort'') i. s
if. s>:#colsort'' do. s=._1 end.
setindicator_catalogueqt_ 'files';s;d
lastfilesind=:getindicator_catalogueqt_ 'files'
)
syncfoldersindicator=:3 :0
if. -.foldersattached do. return. end.
setindicator_catalogueqt_ 'foldertable';foldersortcol;foldersortdesc
lastfoldersind=:getindicator_catalogueqt_ 'foldertable'
)
applyfilesbridge=:3 :0
fitcontents_catalogueqt_ 'files'
'files' fitcolumns filecolumntitles''
lastwidths=:(<widths_catalogueqt_ 'files') 0}lastwidths
lastscales=:(scalefor_catalogueqt_ 'files') 0}lastscales
syncfilesindicator''
settips 'files'
)
applyfoldersbridge=:3 :0
fitcontents_catalogueqt_ 'foldertable'
'foldertable' fitcolumns FOLDERTITLES
lastwidths=:(<widths_catalogueqt_ 'foldertable') 1}lastwidths
lastscales=:(scalefor_catalogueqt_ 'foldertable') 1}lastscales
syncfoldersindicator''
settips 'foldertable'
)

NB. wd backend: per-cell tooltips (the same text for every cell of a row), set when the table is filled.
NB. The file-information panel below the list stays as well.
settips=:3 :0
if. -.backendwd do. return. end.
if. y-:'files' do. n=.5+statecolumn [ t=.filetip each i.#rows else. n=.3 [ t=.foldertip each i.#folderorder end.
if. 0=#t do. return. end.
idx=.,(i.#t)*/n#1
wd 'set ',y,' tooltips ',; (DEL,each (idx{t)),each DEL
)
NB. wd backend events replace the 100 ms polling: a header click or a user column resize is reported by JQt itself.
catalogue_files_hdrclick=:3 :0
if. backendwd *. filesattached+.foldersattached do. pollheaders'' end.
)
catalogue_foldertable_hdrclick=:catalogue_files_hdrclick
catalogue_files_colresize=:3 :0
if. backendwd *. filesattached+.foldersattached do. pollwidths'' end.
)
catalogue_foldertable_colresize=:catalogue_files_colresize

NB. Child folders. Table mode (bridge verified): Folder / Files / Size columns, sorted by the clicked header on the
NB. complete list of child folders (numbers compare as numbers, names case-insensitively). List mode (r7): one text
NB. line per folder, in the worker's order.
foldersortorder=:3 :0
n=.#children
if. n=0 do. i.0 return. end.
select. foldersortcol
case. 1 do. keys=.0".&> 1{"1 children
case. 2 do. keys=.0".&> 2{"1 children
case. do. keys=.ciranks_cataloguearrayutils_ 0{"1 children
end.
if. foldersortdesc do. \:keys else. /:keys end.
)
showfolders=:3 :0
if. dbui do. i.0 0 return. end.
wd 'psel catalogue'
hoverfolder=:_2
foldersel=:_1
n=.#children
if. usefoldertable do.
 folderorder=:foldersortorder''
 wd 'set foldertable shape ',(":n),' 3'
 wd 'set foldertable hdr Folder Files Size'
 wd 'set foldertable protect 1'
 if. n do.
  c=.folderorder{children
  cells=.,(0{"1 c),.(1{"1 c),.(humanbytes each 0&". each 2{"1 c)
  wd 'set foldertable data ',; (DEL,each display each cells),each DEL
 end.
 if. foldersattached do. applyfoldersbridge'' end.
else.
 folderorder=:i.n
 labels=.0$a:
 for_row.children do.
  'path count bytes'=.row
  noun=.'file records'
  labels=.labels,<path,' | ',count,' ',noun,'; ',humanbytes 0".bytes
 end.
 'folders' wditems labels
end.
)
NB. Back to the r7 list view (bridge unavailable or lost). Safe to call at any time.
folderfallback=:3 :0
try. (y,LF) fappend SESSION,'/qt-fallback.txt' catch. end.
usefoldertable=:0
foldersattached=:0
wd 'psel catalogue'
wd 'set foldertable visible 0;set folders visible 1'
showfolders''
)
bridgelost=:3 :0
filesattached=:0
foldersattached=:0
hoverfile=:hoverfolder=:_2
if. usefoldertable do. folderfallback 'bridge lost' end.
)
NB. Attach once the tables hold their first data (the header is then visible and still in JQt's Stretch mode, which
NB. is how the screen scale is measured). A few attempts, then the stock behaviour stays.
bridgeattach=:3 :0
if. -.(filesattached*.foldersattached+.-.usefoldertable) do.
 if. -.active_catalogueqt_'' do. if. usefoldertable do. folderfallback 'bridge inactive at attach' end. return. end.
 if. attachtries>:3 do. return. end.
 attachtries=:>:attachtries
 wd 'psel catalogue'
 if. -.filesattached do.
  filesattached=:attach_catalogueqt_ 'files';5 6;mainhandle ''
  if. filesattached do. makeinteractive_catalogueqt_ 'files' end.
 end.
 if. usefoldertable *. -.foldersattached do.
  foldersattached=:attach_catalogueqt_ 'foldertable';(,3);mainhandle ''
  if. foldersattached do. makeinteractive_catalogueqt_ 'foldertable' end.
 end.
 if. -.active_catalogueqt_'' do. bridgelost'' return. end.
 if. usefoldertable *. (-.foldersattached) *. attachtries>:3 do. folderfallback 'folder table could not be attached: ',WHY_catalogueqt_ end.
 if. filesattached do. applyfilesbridge'' end.
 if. foldersattached do. applyfoldersbridge'' end.
 setheaderclicks''
 ((status_catalogueqt_ ''),LF) fwrite SESSION,'/qt-bridge.txt'
end.
)
filetip=:3 :0
v=.display each y{rows
folder=.>1{v
'File information',LF,'Name: ',(>0{v),LF,'Folder: ',folder,LF,'Size: ',(>2{v),LF,'Modified: ',(>3{v),LF,'State: ',>4{v
)
foldertip=:3 :0
c=.(y{folderorder){children
path=.display >0{c
count=.>1{c
bytes=.>2{c
'Folder information',LF,'Path: ',path,LF,'File records (all descendants): ',count,LF,'Logical size: ',(humanbytes 0".bytes),' (',bytes,' bytes)'
)
NB. Header clicks arrive as a change of the header's sort indicator (polled). The Sort/Descending boxes follow, so the
NB. worker re-sorts the COMPLETE filtered result and returns page 1; folders sort in J on the full child list.
pollheaders=:3 :0
wd 'psel catalogue'
blocked=.busy+.modalactive''
if. filesattached do.
 cur=.getindicator_catalogueqt_ 'files'
 if. cur -.@-: lastfilesind do.
  if. blocked do.
   syncfilesindicator''
  else.
   lastfilesind=:cur
   wd 'set sort select ',":(colsort'') {~ {.cur
   wd 'set descending value ',":{:cur
   catalogue_sort_select''
  end.
 end.
end.
if. foldersattached do.
 cur=.getindicator_catalogueqt_ 'foldertable'
 if. cur -.@-: lastfoldersind do.
  if. blocked do.
   syncfoldersindicator''
  else.
   lastfoldersind=:cur
   foldersortcol=:{.cur
   foldersortdesc=:{:cur
   showfolders''
  end.
 end.
end.
)
NB. Every width change the application makes itself updates lastwidths in the same call, so a difference found here is the
NB. owner's (a drag, or a double-click on a border). It is remembered once the primary mouse button is released, so the
NB. widths in mid-drag are never saved, and never when the screen scale changed (a monitor move rescales the layout).
NB. The new width is written about a second later.
pollwidthsfor=:4 :0
'id titles prefix'=.y
cur=.widths_catalogueqt_ id
if. 0=#cur do. return. end.
last=.x{::lastwidths
scale=.scalefor_catalogueqt_ id
if. 0.001<|scale-x{lastscales do.
 lastscales=:scale x}lastscales
 lastwidths=:(<cur) x}lastwidths
 return.
end.
if. cur-:last do. return. end.
if. (#cur)~:#last do. lastwidths=:(<cur) x}lastwidths return. end.
if. leftbuttondown_catalogueqt_'' do. return. end.
for_c. I.cur~:last do.
 colprefs=:((prefix,>c{titles);c{cur) setpref_catalogueqt_ colprefs
end.
colprefsdirty=:1
colprefschanged=:6!:1''
lastwidths=:(<cur) x}lastwidths
)
pollwidths=:3 :0
wd 'psel catalogue'
if. filesattached do. 0 pollwidthsfor 'files';(filecolumntitles'');'files|' end.
if. foldersattached do. 1 pollwidthsfor 'foldertable';FOLDERTITLES;'folders|' end.
if. colprefsdirty *. (-.leftbuttondown_catalogueqt_'') *. 1<(6!:1'')-colprefschanged do. flushcolprefs'' end.
)
NB. Hover: the row under the pointer decides the table's tooltip text (one tooltip per control in JQt, so it is
NB. updated whenever the hovered row changes). The first line never starts with markup, so the text stays plain.
pollhover=:3 :0
wd 'psel catalogue'
if. filesattached do.
 r=.{.hover_catalogueqt_ 'files'
 if. r~:hoverfile do.
  hoverfile=:r
  tip=.''
  if. (r>:0)*.r<#rows do. tip=.filetip r end.
  lasttip=:tip
  wd 'set files tooltip *',tip
 end.
end.
if. foldersattached do.
 r=.{.hover_catalogueqt_ 'foldertable'
 if. r~:hoverfolder do.
  hoverfolder=:r
  tip=.''
  if. (r>:0)*.r<#folderorder do. tip=.foldertip r end.
  lasttip=:tip
  wd 'set foldertable tooltip *',tip
 end.
end.
)
bridgepoll=:3 :0
if. closingwindow+.-.(filesattached+.foldersattached) do. return. end.
if. -.active_catalogueqt_'' do. bridgelost'' return. end.
if. backendwd do.
 NB. events do the work; only the debounced write of changed widths is timer driven
 if. colprefsdirty *. 1<(6!:1'')-colprefschanged do. flushcolprefs'' end.
 return.
end.
pollheaders''
pollwidths''
pollhover''
)
NB. JQt tables and list boxes have one tooltip per control, not per row. With the bridge the tooltip text follows the
NB. hovered row (above); in every case the selected file's complete values are also shown in a persistent line below
NB. the list (updated by the table's mark event: click or arrow keys), which keyboard users and copying rely on.
showrowinfo=:3 :0
wd 'psel catalogue'
if. (y<0)+.y>:#rows do.
 'rowinfo' settext 'Select a file to see its complete values here (name, full folder, size, modified, state).'
 return.
end.
r=.display each y{rows
'rowinfo' settext 'Selected file: ',(>0{r),LF,'Folder: ',(>1{r),' | Size: ',(>2{r),' | Modified: ',(>3{r),' | State: ',>4{r
)
catalogue_files_mark=:3 :0
try.
 cell=.0".'files' wdget wd 'qd'
 showrowinfo {.cell
catch. end.
)
catalogue_showstate_button=:3 :0
statecolumn=:0".wd 'get showstate value'
showtable''
)
NB. Where this catalogue came from, from the recorded registration metadata only (nothing inferred).
oget=:4 :0
if. (<x)e.{.y do. x jget y else. '' end.
)
originjoin=:3 :0
if. 0=#y do. '' return. end.
if. 32=3!:0 y do. 2}.;(<', '),each y else. y end.
)
describeorigin=:3 :0
r=.y
drive=.originjoin 'drive_labels' oget r
if. 0=#drive do. drive=.'not recorded' end.
guid=.originjoin 'volume_guid' oget r
if. 0=#guid do. guid=.originjoin 'owner_volume_guid' oget r end.
if. 0=#guid do. guid=.'not recorded' end.
serial=.originjoin 'serial' oget r
mount=.originjoin 'old_mount' oget r
rel=.originjoin 'relative_root' oget r
letter=.3{.mount
root=.mount
if. #rel do. root=.root,((('\'~:{:root)*.#root)#'\'),rel rplc '/';'\' end.
if. (0=#rel)*.3>:#mount do. root=.root,' (whole volume)' end.
ser=.''
if. #serial do. ser=.' serial ',serial end.
'Physical drive: ',drive,' | Recorded volume: ',guid,ser,' | Recorded drive letter ',letter,' (may differ now) | Scan root: ',root
)
showorigin=:3 :0
try.
 wd 'psel catalogue'
 if. 0=#currentdatabase do. 'origin' settext '' return. end.
 key=.scanpath currentdatabase
 lines=.0$a:
 for_r.registry_rows do.
  r=.>r
  if. key-:scanpath 'database' oget r do. lines=.lines,<describeorigin r end.
 end.
 if. 0=#lines do. lines=.<'Origin: no recorded origin for this catalogue (historical, not yet registered, or older format). Nothing is inferred.' end.
 'origin' settext ('File: ',currentdatabase,LF),; ((3<.#lines){.lines),each LF
catch.
 'origin' settext 'File: ',currentdatabase
end.
)
catalogue_timer=:3 :0
if. closingwindow do. return. end.
if. exitonclose *. -.termhidden do.
 termtries=:>:termtries
 try. termhidden=:hideterm'' catch. termhidden=:0 [ lifecyclelog 'hideterm error: ',(13!:12'') end.
 if. termhidden do. lifecyclelog 'Term hidden after ',(":termtries),' timer tick(s)' end.
 if. termtries>:300 do. termhidden=:1 [ lifecyclelog 'Term not found; left unchanged' end.
end.
try.
 if. foregroundpending do.
  foregroundpending=:0
  if. wdisparent 'scanplan' do.
   wd 'psel scanplan;pshow;pactive'
  else.
   wd 'psel catalogue;pshow;ptop;pactive'
  end.
 end.
 if. 3=4!:0<'native_poll_z_' do. native_poll_z_'' end.
 if. -.wdisparent 'catalogue' do.
  catalogue_close'' return.
 end.
 if. fexist SESSION,'/quit' do. catalogue_close'' return. end.
 if. fexist SESSION,'/reply.ready' do.
  'id operation ok value'=.3!:2 fread SESSION,'/reply.bin'
  ferase SESSION,'/reply.ready'
  if. id=serial do.
   busy=:0
   workcontrols 1
   if. -.ok do.
    if. operation-:'inv' do.
     invfail value
    else.
    loaded=:0
    'status' settext 'Catalogue operation failed: ',display 400{.value
    'totals' settext 'Could not load the requested catalogue or query. Select a catalogue to retry.'
    'coverage' settext 'Read-only operation failed for ',currentdatabase,'. Details: ',SESSION,'/last-error.txt'
    value fwrite SESSION,'/last-error.txt'
    end.
   else.
    select. operation
    case. 'snapshots' do.
     options=:value
     if. #options do.
      args=.>{.>{.options
      kind=.>0{args
      selectedkind=:kind-:'active'
      catalogues=:(<currentdatabase) selectedkind}catalogues
      addcatalogue currentdatabase;kind
      refreshcatalogues''
     end.
     'snapshot' wditems 1{::each options
     wd 'set snapshot visible ',":1<#options
     wd 'set snapshotlabel visible ',":1<#options
     if. #options do.
      wd 'set snapshot select 0'
      currentoption=:>{.options
      'open' request >{.currentoption
     else.
      'totals' settext 'No finalized snapshots recorded in this catalogue.'
      'status' settext 'Select another catalogue. Existing catalogue data has not been changed.'
     end.
    case. 'open' do.
     remembercurrent''
     loaded=:1
     page=:0
     NB. the database-backed engine answers open with a text description; the previous engine with a table
     treereset''
     setuimode 2=3!:0 value
     setfolder ''
     query''
    case. 'query' do.
     render value
     if. dbui do.
      if. #msloc do.
       'locate' request msloc
       msloc=:''
       return.
      end.
      if. treetarget>:0 do.
       wd 'set files select ',(":treetarget),' 0'
       showrowinfo treetarget
       treetarget=:_1
      end.
      if. -.treeloaded do.
       treeloaded=:1
       treepending=:''
       'tree' request ''
      end.
     end.
    case. 'tree' do. treereply value
    case. 'ms' do. msreply value
    case. 'inv' do. invreply value
    case. 'locate' do. locatereply value
    case. 'detail' do. showdetails value
    case. 'errors' do. showdetails value
    case. 'export' do. 'status' settext display value
    end.
   end.
  end.
 end.
 if. -.busy do.
  treedeferrun''
  indexstatus''
  if. 3=4!:0<'dcrefreshrun' do. dcrefreshrun'' end.
  if. 3=4!:0<'discidle' do. discidle'' end.
 end.
 if. busy do.
  phase=.'Starting J worker (catalogue rows have not been loaded yet)'
  if. fexist SESSION,'/worker-ready' do. phase=.'Waiting for worker to accept request' end.
  if. fexist SESSION,'/progress.txt' do.
   note=.fread SESSION,'/progress.txt'
   if. 2=3!:0 note do. phase=.note end.
  end.
  'status' settext phase,' • ',(":<.(6!:1'')-requeststart),' seconds elapsed • Cancel calculation remains available'
  if. 3=4!:0<'invprogress' do. invprogress phase,' • ',(":<.(6!:1'')-requeststart),' seconds elapsed' end.
  if. fexist SESSION,'/worker-state.json' do.
   healthtext=.fread SESSION,'/worker-state.json'
   if. 2=3!:0 healthtext do.
    health=.dec_json healthtext
    if. 'exited'-:>'status' gethash_json health do.
     busy=:0
     loaded=:0
     workcontrols 1
     'status' settext 'J worker exited (code ',(":>'exit_code' gethash_json health),'). Restart the application; see worker.log in the private runtime session.'
    end.
   end.
  end.
 end.
 bridgepoll''
 if. 3=4!:0<'discpollheaders' do.
  if. (-.backendwd)+.-.discattached do. discpollheaders'' end.
 end.
 scan_poll''
 if. fexist SESSION,'/smoke' do. smoke'' end.
catch.
 (13!:12'') fwrite SESSION,'/gui-error.txt'
 busy=:0
 loaded=:0
 try.
  workcontrols 1
  'status' settext 'GUI response handling failed. Reopen snapshot; see gui-error.txt in the private runtime session.'
 catch.
  'quit' fwrite SESSION,'/quit'
 end.
end.
)
catalogue_close=:3 :0
if. closingwindow do. return. end.
NB. r8: the window can be closed while the Scan / Refresh dialog is open (it is no longer modal), but never while a
NB. scan is running or stopping: cancel it safely first, so a scan is never ended by an accidental close.
if. (scanrunning+.scancancelling) *. wdisparent 'catalogue' do.
 'status' settext 'A scan is running. Use "Cancel scan safely" in the Scan / Refresh dialog and wait for it to finish before closing the application.'
 if. wdisparent 'scanplan' do. wd 'psel scanplan;pshow;pactive' end.
 i.0 0 return.
end.
if. wdisparent 'inventory' do. wd 'psel inventory;pclose' end.
if. wdisparent 'invcat' do. wd 'psel invcat;pclose' end.
if. 3=4!:0<'cslclosewindow' do. cslclosewindow'' end.
if. 3=4!:0<'syncclosewindow' do. syncclosewindow'' end.
if. 3=4!:0<'cselclosewindow' do. cselclosewindow'' end.
if. 3=4!:0<'discclosewindow' do. discclosewindow'' end.
if. wdisparent 'catalogue' do. savepreferences'' end.
flushcolprefs''
NB. Forget every native Qt pointer before any window is destroyed.
detachall_catalogueqt_''
filesattached=:foldersattached=:0
closingwindow=:1
NB. Stop callbacks before shutdown pumps Qt messages; repeated close is harmless.
wd 'timer 0'
if. 0=4!:0<'timersaved' do.
 if. timersaved do. sys_timer_z_=:previoustimer f. else. 4!:55 <'sys_timer_z_' end.
end.
'quit' fwrite SESSION,'/quit'
'cancel' fwrite SESSION,'/cancel'
'cancel' fwrite SESSION,'/scan-cancel'
if. 3=4!:0<'native_shutdown_z_' do. native_shutdown_z_'' end.
for_window.'cataloguehelp';'detailsview';'scanplan';'catalogue' do.
 if. wdisparent >window do. wd 'psel ',(>window),';pclose' end.
end.
wd 'msgs'
NB. Packaged launch only: after the orderly shutdown above (scans/workers cancelled, services closed, windows
NB. closed), end this launch's own JQt event loop. Without it (development, tests, -ShowTerm) J stays open.
if. exitonclose do. quitjqt'' return. end.
try. wd 'sm focus term' catch. end.
busy=:loaded=:scanrunning=:0
pageids=:i.0
rows=:(0,5)$a:
children=:(0,3)$a:
options=:0$a:
NB. Return to the caller/Qt event loop. JQt owns its normal Exit command.
i.0 0
)
catalogue_closeapp_button=:catalogue_close
NB. Small real Qt smoke: launch, snapshot load, filtering, hierarchy, pagination, totals.
NB. Large-catalogue smoke (DRIVE_CATALOGUE_SMOKE=large): independent of the data. The first file name on the first
NB. page becomes the search needle; folders, up, details and a normal close are exercised on the real catalogue.
largestep=:0
smokelarge=:3 :0
if. busy+. -.loaded do. return. end.
select. largestep
case. 0 do.
 assert. 0<#pageids
 assert. 100>:#pageids
 assert. matchcount>:#pageids
 ((get 'totals'),LF,get 'selection') fwrite SESSION,'/smoke-totals-large.txt'
 smokeneedle=:>0{0{rows
 assert. 0<#smokeneedle
 largestep=:1
 'name' settext smokeneedle
 page=:0
 query''
case. 1 do.
 assert. 1<:matchcount
 assert. *./ +./&> (<smokeneedle) E.&.> {."1 rows
 'matches' fwrite SESSION,'/smoke-large-search.txt'
 largestep=:2
 catalogue_folders_button''
case. 2 do.
 assert. 0<#get 'directory'
 largestep=:3
 catalogue_up_button''
case. 3 do.
 assert. 0=#folderpath
 largestep=:4
 wd 'set files select 0 0'
 catalogue_details_button''
case. 4 do.
 assert. 2=#wdforms''
 wd 'psel detailsview'
 assert. 1 e.'Snapshot provenance:' E.wd 'get body text'
 detailsview_close''
 wd 'msgs'
 'passed' fwrite SESSION,'/smoke-pass'
 catalogue_close''
 exit 0
end.
)
NB. Cancellation smoke (DRIVE_CATALOGUE_SMOKE=cancel): cancel a running snapshot load, check the window stays
NB. usable, re-open the snapshot and continue with the large smoke.
cancelstep=:0
cancelclock=:0
smokecancel=:3 :0
if. (cancelstep<2) *. loaded *. -.busy do.
 NB. The load finished before a cancel could be requested (small catalogue): record it and continue.
 'load finished before cancellation was requested' fwrite SESSION,'/smoke-cancel-missed'
 'large' fwrite SESSION,'/smoke'
 smokelarge''
 return.
end.
select. cancelstep
case. 0 do.
 if. busy *. (-.loaded) *. fexist SESSION,'/progress.txt' do.
  NB. What the window shows while the snapshot is still loading (selected catalogue name and full path).
  ((get 'selection'),LF,get 'totals') fwrite SESSION,'/smoke-loading-selection.txt'
  cancelclock=:6!:1'' [ cancelstep=:1
 end.
case. 1 do.
 if. 1.5<(6!:1'')-cancelclock do.
  catalogue_cancel_button''
  cancelstep=:2
 end.
case. 2 do.
 if. -.busy do.
  assert. -.loaded
  assert. 1=#wdforms''
  'cancel observed; window responsive' fwrite SESSION,'/smoke-cancel-ok'
  cancelstep=:3
  opendatabase currentdatabase
 end.
case. 3 do.
 if. loaded *. -.busy do.
  'large' fwrite SESSION,'/smoke'
  smokelarge''
 end.
end.
)
smoke=:3 :0
mode=.fread SESSION,'/smoke'
if. mode-:'cancel' do. smokecancel'' return. end.
if. mode-:'large' do. smokelarge'' return. end.
if. busy+. -.loaded do. return. end.
select. smokestep
case. 0 do.
 assert. 20<#get 'snapshot'
 assert. 1 e.' | ' E.get 'snapshot'
 assert. 100=#pageids
 assert. 0<#children
 assert. (1 e.'Direct:' E.get 'totals')
 ((get 'totals'),LF,get 'selection') fwrite SESSION,'/smoke-totals-',(":selectedkind),'.txt'
 smokestep=:1
 page=:1
 query''
case. 1 do.
 assert. 100=#pageids
 smokestep=:5
 folders_select=:'0'
 foldersel=:0
 catalogue_folders_button''
case. 5 do.
 assert. 0<#get 'directory'
 assert. 100=#pageids
 smokestep=:6
 catalogue_up_button''
case. 6 do.
 assert. 0=#folderpath
 smokestep=:2
 'name' settext 'file-0000'
 page=:0
 query''
case. 2 do.
 assert. 1=matchcount
 assert. 1=#pageids
 assert. 1=#wdforms''
 wd 'set files select 0 0'
 assert. 0={.0".'files' wdget wd 'qd'
 catalogue_scan_button''
 assert. 2=#wdforms''
 assert. -.fexist SESSION,'/scan-request.ready'
 scanplan_close''
 wd 'msgs'
 assert. 1=#wdforms''
 smokestep=:7
 catalogue_details_button''
case. 7 do.
 assert. 2=#wdforms''
 wd 'psel detailsview'
 assert. 1 e.'Snapshot provenance:' E.wd 'get body text'
 detailsview_close''
 wd 'msgs'
 other=.> (-.selectedkind){catalogues
 if. #other do.
  smokestep=:3
  catalogue_clear_button''
  NB. Clear schedules a query; switch after its result in the next smoke step.
 else.
  'passed' fwrite SESSION,'/smoke-pass'
  catalogue_close''
  exit 0
 end.
case. 3 do.
 smokestep=:4
 opendatabase >(-.selectedkind){catalogues
case. 4 do.
 ((get 'totals'),LF,get 'selection') fwrite SESSION,'/smoke-totals-',(":selectedkind),'.txt'
 assert. 100=#pageids
 assert. 1=#wdforms''
 'passed' fwrite SESSION,'/smoke-pass'
 catalogue_close''
 exit 0
end.
)
run=:3 :0
NB. Decide first whether the verified-runtime Qt bridge may be used; nothing native is touched if not.
usefoldertable=:init_catalogueqt_ ''
filesattached=:foldersattached=:0
attachtries=:0
((status_catalogueqt_ ''),LF) fwrite SESSION,'/qt-bridge.txt'
wd FORM
wd 'set folders visible ',":-.usefoldertable
wd 'set foldertable visible ',":usefoldertable
loadpreferences''
wd 'pmove ',(":windowrect),';pshow'
mainhwnd=:ownhwnd MAINTITLE
'ready' fwrite SESSION,'/form-ready'
if. fexist SESSION,'/startup.bin' do.
 'kind database archive active'=.3!:2 fread SESSION,'/startup.bin'
elseif. fexist SESSION,'/startup.json' do.
 startup=.dec_json fread SESSION,'/startup.json'
 archive=.>'archive' gethash_json startup
 active=.>'active' gethash_json startup
 kind=.>'kind' gethash_json startup
 database=.>'database' gethash_json startup
else. return.
end.
catalogues=:archive;active
if. #archive do. addcatalogue archive;'archive' end.
if. #active do. addcatalogue active;'active' end.
refreshcatalogues''
opendatabase database
)
load APPROOT,'/catalogue_scan_dialog.ijs'
cocurrent 'catalogueapp'
load APPROOT,'/catalogue_inventory_ui.ijs'
cocurrent 'catalogueapp'
load APPROOT,'/catalogue_consolidation_ui.ijs'
cocurrent 'catalogueapp'
load APPROOT,'/catalogue_sync_ui.ijs'
cocurrent 'catalogueapp'
load APPROOT,'/catalogue_catsel_ui.ijs'
cocurrent 'catalogueapp'
load APPROOT,'/catalogue_repository_ui.ijs'
cocurrent 'catalogueapp'
load APPROOT,'/catalogue_acquire_ui.ijs'
load APPROOT,'/catalogue_discovery_ui.ijs'
cocurrent 'catalogueapp'
run''

NB. Return to Qt: user input and timers must run while J is idle.
3 :0 ''
timersaved=:3=4!:0<'sys_timer_z_'
if. timersaved do. previoustimer=:sys_timer_z_ f. end.
sys_timer_z_=:catalogue_timer_catalogueapp_
i.0 0
)
wd 'timer 100'
cocurrent 'base'
