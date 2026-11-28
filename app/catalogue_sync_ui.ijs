NB. DC6B feedback 1: Synchronize Catalogue Folder... (registration only).
NB. Discovers the catalogue databases directly inside one folder, shows what is new, already registered, missing, incompatible or possibly
NB. redundant, registers the checked new ones in bulk and (after the owner confirms) removes registrations whose file is missing from THAT
NB. folder. Portable browser indexes are prepared through the existing DC4 mechanism; valid ones are kept. This never scans a physical drive,
NB. never changes a catalogue database and never touches consolidation projects. Refreshing the contents of a physical drive's catalogue is a
NB. different function (Scan / Refresh...).
cocurrent 'catalogueapp'
syncfolder=:''
syncitems=:0$a:
synclabels=:0$a:
syncchecked=:0$0
syncwaiting=:0
syncpending=:''
syncadded=:0$a:
syncunrelated=:0
syncnote=:''
syncarmed=:0$a:
syncinitialfolder=:''

SYNCFORM=:0 :0
pc consync;pn "Synchronize Catalogue Folder";
bin v;
cc synchelp static;cn "Registers the catalogues stored directly in one folder. This only updates the list of registered catalogues (and prepares missing or outdated browser indexes). It does not scan or refresh any physical drive; use Scan / Refresh for that.";
bin h;
cc syncfolderlabel static;cn "Catalogue folder";
cc syncfolderedit edit;
cc syncbrowse button;cn "Browse...";
cc syncscan button;cn "Scan folder";
bin z;
minwh 820 300;cc synclist listbox;
bin h;
cc synctoggle button;cn "Check / uncheck";
cc syncregister button;cn "Register new, prepare indexes";
cc syncremove button;cn "Remove checked missing registrations...";
bin s;
cc synccancel button;cn "Cancel";
cc syncclose button;cn "Close";
bin z;
cc syncsummary static;
cc syncstatus static;cn "Choose a folder and press Scan folder.";
bin z;
)

syncsay=:3 :0
if. wdisparent 'consync' do.
 wd 'psel consync'
 wd 'set syncstatus text *',display y
 wd 'psel catalogue'
end.
i.0 0
)
syncprogress=:3 :0
if. syncwaiting do. syncsay y end.
i.0 0
)
syncworkcontrols=:3 :0
if. wdisparent 'consync' do.
 wd 'psel consync'
 for_c.;:'syncbrowse syncscan synclist synctoggle syncregister syncremove syncfolderedit' do. wd 'set ',(>c),' enable ',":y end.
 wd 'set synccancel enable ',":-.y
 wd 'psel catalogue'
end.
i.0 0
)
syncfolderget=:3 :0
wd 'psel consync'
r=.wd 'get syncfolderedit text'
wd 'psel catalogue'
r
)
syncopen=:3 :0
if. busy do. i.0 0 return. end.
if. wdisparent 'consync' do. wd 'psel consync;pshow;ptop' return. end.
syncinitialfolder=:y
wd SYNCFORM
wd 'psel consync'
wd 'set synccancel enable 0'
wd 'pshow'
wd 'psel catalogue'
syncpending=:'sync_state'
syncwaiting=:1
invpending=:'sync_state'
'inv' request ,<'op';'sync_state'
)
syncclosewindow=:3 :0
if. wdisparent 'consync' do. wd 'psel consync;pclose' end.
wd 'psel catalogue'
i.0 0
)
consync_close=:syncclosewindow
consync_syncclose_button=:syncclosewindow
consync_synccancel_button=:3 :0
catalogue_cancel_button''
)

NB. ---- replies ---------------------------------------------------------------------------------------------------------------
syncfail=:3 :0
syncwaiting=:0
syncsay 'Stopped: ',400{.y
i.0 0
)
syncreply=:3 :0
'texts nums rows ulines qlines'=.y
syncwaiting=:0
select. syncpending
case. 'sync_state' do.
 f=.'folder' msget texts
 if. #syncinitialfolder do.
  f=.syncinitialfolder
  syncinitialfolder=:''
 end.
 wd 'psel consync'
 wd 'set syncfolderedit text *',f
 wd 'psel catalogue'
 if. #f do. syncscanrun f else. syncsay 'Choose a folder and press Scan folder.' end.
case. 'sync_scan' do.
 syncitems=:qlines
 syncchecked=:(#qlines)$0
 for_i. i.#qlines do. syncchecked=:(('new'-:>3{>i{qlines)) i} syncchecked end.
 wd 'psel consync'
 wd 'set syncfolderedit text *','folder' msget texts
 wd 'psel catalogue'
 syncunrelated=:".'unrelated' msget nums
 syncshow syncunrelated
 if. #syncnote do.
  syncsay syncnote
  syncnote=:''
 else.
  syncsay 'Scan finished. Nothing has been registered or changed yet. New catalogues are checked; missing registrations are not.'
 end.
 if. ckwin'' do. cklist'' end.
case. 'sync_apply' do.
 if. 3=4!:0<'dcnotify' do. dcnotify 'catsel' end.
 NB. every list that shows registered catalogues is refreshed; saved consolidation projects are not touched
 msreg=:qlines
 mssel=:(mssel e. msregistered'')#mssel
 for_d. syncadded do. if. -.(<>d) e. mssel do. mssel=:mssel,<>d end. end.
 if. 0=#invsel do.
  invreg=:0$a:
 else.
  invreg=:qlines
  invsel=:(invsel e. invregistered'')#invsel
  for_d. syncadded do. if. -.(<>d) e. invsel do. invsel=:invsel,<>d end. end.
 end.
 cslreg=:qlines
 if. wdisparent 'mssum' do. msdlgrefresh'' end.
 if. wdisparent 'invcat' do. invcatrefresh'' end.
 if. wdisparent 'consrc' do. cslsrcrequest'' end.
 syncnote=:'message' msget texts
 syncsay syncnote
 syncscanrun syncfolderget''
end.
i.0 0
)
syncscanrun=:3 :0
if. busy do. i.0 0 return. end.
syncfolder=:y
syncpending=:'sync_scan'
invpending=:'sync_scan'
syncwaiting=:1
syncsay 'Reading the folder (catalogues are opened read-only)'
'inv' request (<'op';'sync_scan'),<'folder';y
)
syncshow=:3 :0
unrelated=.y
items=.0$a:
nn=.nm=.ni=.nr=.0
for_q. syncitems do.
 f=.>q
 st=.>3{f
 label=.unhex >2{f
 detail=.unhex >4{f
 red=.unhex >5{f
 i=.q_index
 tag=.''
 select. st
 case. 'new' do. tag=.((i{syncchecked){::'[ ] ';'[x] '),'NEW           ' [ nn=.nn+1
 case. 'missing' do. tag=.((i{syncchecked){::'[ ] ';'[x] '),'MISSING       ' [ nm=.nm+1
 case. 'registered' do. tag=.'    ALREADY REGISTERED ' [ nr=.nr+1
 case. 'incompatible' do. tag=.'    INCOMPATIBLE  ' [ ni=.ni+1
 case. do. tag=.'    ',st,' '
 end.
 ix=.>6{f
 items=.items,<tag,label,((0<#detail){.'   - ',detail),(0<#ix){.'   [index: ',ix,']'
 if. #red do. items=.items,<'        possible redundancy: ',red end.
end.
synclabels=:items
wd 'psel consync'
wd 'set synclist items ',; (DEL,each display each items),each DEL
wd 'set syncsummary text *',display (":nn),' new, ',(":nr),' already registered, ',(":nm),' missing, ',(":ni),' incompatible; ',(":unrelated),' unrelated database(s) ignored. Browser indexes and auxiliary files are never listed.'
wd 'psel catalogue'
i.0 0
)
NB. the list shows one line per catalogue plus optional redundancy lines; map a list row back to the catalogue
syncrowitem=:3 :0
NB. y: list row; result: catalogue index or _1 (a catalogue takes one row, plus one more when a redundancy note follows it)
r=.0
for_q. syncitems do.
 if. y=r do. q_index return. end.
 r=.r+1
 if. 0<#unhex >5{>q do. r=.r+1 end.
end.
_1
)
consync_synclist_button=:3 :0
syncarmed=:0$a:
wd 'psel consync'
ix=.0".wd 'get synclist select'
wd 'psel catalogue'
c=.syncrowitem ix
if. c<0 do. i.0 0 return. end.
st=.>3{>c{syncitems
if. (st-:'new')+.st-:'missing' do.
 syncchecked=:(-.c{syncchecked) c} syncchecked
 syncshow syncunrelated
 wd 'psel consync;set synclist select ',(":ix)
 wd 'psel catalogue'
end.
i.0 0
)
consync_synctoggle_button=:consync_synclist_button
consync_syncbrowse_button=:3 :0
start=.(syncfolderget'') rplc '"';''
d=.wd 'mb dir "Choose the folder that holds the catalogue databases" "',start,'"'
if. #d do.
 wd 'psel consync'
 wd 'set syncfolderedit text *',d
 wd 'psel catalogue'
 syncscanrun d
end.
i.0 0
)
consync_syncscan_button=:3 :0
syncarmed=:0$a:
if. busy do. i.0 0 return. end.
f=.syncfolderget''
if. 0=#f -. ' ' do. syncsay 'Type or browse to a folder first.' return. end.
syncscanrun f
)
syncchosen=:3 :0
NB. y: status; databases of the checked items with that status
r=.0$a:
for_q. syncitems do.
 if. (q_index{syncchecked)*.(y-:>3{>q) do. r=.r,<unhex >1{>q end.
end.
r
)
consync_syncregister_button=:3 :0
syncarmed=:0$a:
if. busy do. i.0 0 return. end.
add=.syncchosen 'new'
syncadded=:add
syncpending=:'sync_apply'
invpending=:'sync_apply'
syncwaiting=:1
syncsay 'Registering checked new catalogues, then checking the portable index of every registered catalogue in this folder (valid indexes are reused)'
'inv' request (<'op';'sync_apply'),(<'folder';syncfolderget''),(<'add';msdbtext add),(<'remove';''),<'prepare';'1'
)
consync_syncremove_button=:3 :0
if. busy do. i.0 0 return. end.
rem=.syncchosen 'missing'
if. 0=#rem do.
 syncarmed=:0$a:
 syncsay 'No missing registration is checked.'
 i.0 0 return.
end.
if. -.syncarmed-:rem do.
 syncarmed=:rem
 syncsay 'CONFIRM: press "Remove checked missing registrations..." again to remove ',(":#rem),' registration(s) whose file is missing from this folder. Only the registrations are removed; no file is deleted and other folders are not touched. Any other action cancels.'
 i.0 0 return.
end.
syncarmed=:0$a:
syncadded=:0$a:
syncpending=:'sync_apply'
invpending=:'sync_apply'
syncwaiting=:1
syncsay 'Removing the confirmed registrations'
'inv' request (<'op';'sync_apply'),(<'folder';syncfolderget''),(<'add';''),(<'remove';msdbtext rem),<'prepare';'0'
)

NB. entry points from the three catalogue chooser dialogs
mssum_mssync_button=:3 :0
syncopen''
)
invcat_invcatsync_button=:3 :0
syncopen''
)
consrc_cslsrcsync_button=:3 :0
syncopen''
)
