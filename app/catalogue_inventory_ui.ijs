NB. DC6A Inventory window: exact statistics over the registered catalogues, advisory classification, metadata-only duplicate
NB. candidates, and drill-down into the existing cross-drive browser. All calculation happens in the Python browse helper
NB. (SQLite aggregation over each catalogue's portable index); this file only shows results. Nothing here scans a drive,
NB. writes a catalogue or changes a browser index.
cocurrent 'catalogueapp'
invreg=:0$a:
invsel=:0$a:
invdimid=:'category'
invdimix=:1
invdims=:;:'catalogue category rule extension extclass toplevel dirname year size quality state dup'
INVDIMTITLES=:'Catalogues (files and size per catalogue)';'Classification (advisory, one category per file)';'Classification rules and why each applies';'File extensions (including files without one)';'Extension classes (advisory: recognised, plausible unknown, unusual, none)';'Top-level directories';'Directory names (files directly inside)';'Modification year';'File size ranges';'Missing or invalid metadata';'Recorded file state';'Duplicate candidates (catalogue metadata only)'
invsortcol=:_1
invsortdesc=:0
invpage=:0
invpages=:1
invpagecap=:100
invfilter=:''
invkeys=:0$a:
invlabels=:0$a:
invshown=:(0,5)$a:
invhdr=:5$<''
invU=:0$a:
invpending=:''
invwaiting=:0
invattached=:0
lastinvind=:_1 0
invforce=:0
invbackshown=:0
invcatitems=:0$a:
INVBUSY=:;:'invdimbox invcats invrefresh invfilter invapply invclearf invtable invprev invnext invpagesize invdrill invinc invexc invrev invcons'

INVFORM=:0 :0
pc inventory;pn "Drive Catalogue — Inventory";
bin v;
bin h;
cc invdimlabel static;cn "Statistics";
cc invdimbox combobox;set invdimbox sizepolicy expanding fixed;
cc invcats button;cn "Catalogues...";
cc invrefresh button;cn "Recalculate";
cc invcancel button;cn "Cancel calculation";
cc invhelp button;cn "Help (F1)";
cc invclose button;cn "Close";
bin z;
bin h;
cc invfilterlabel static;cn "Filter rows (* and ? allowed)";
cc invfilter edit;
cc invapply button;cn "Apply filter";
cc invclearf button;cn "Clear filter";
bin z;
cc invtotals static;
cc invselection static;
cc invcoverage static;
minwh 760 320;cc invtable table 0 5 selectrows;set invtable sizepolicy expanding expanding;
bin h;
cc invprev button;cn "Previous";
cc invnext button;cn "Next";
cc invpagelabel static;cn "Per page";
cc invpagesize combobox;set invpagesize items 100 500 1000;set invpagesize select 0;
bin s;
cc invdrill button;cn "Show these files in the browser";
bin z;
bin h;
cc invprojlabel static;cn "Decide for the selected row, in the open consolidation project:";
cc invinc button;cn "Include";
cc invexc button;cn "Exclude";
cc invrev button;cn "Review";
bin s;
cc invcons button;cn "Consolidation...";
bin z;
cc invstatus static;cn "Opening the Inventory";
bin z;
)

INVCATFORM=:0 :0
pc invcat;pn "Inventory: choose catalogues";
bin v;
cc invcattitle static;cn "Check the catalogues to include. Unavailable catalogues are listed with the reason and cannot be checked.";
minwh 720 260;cc invcatlist listbox;
bin h;cc invcatsync button;cn "Synchronize Catalogue Folder...";cc invcattoggle button;cn "Check / uncheck";cc invcatall button;cn "Select all";cc invcatnone button;cn "Deselect all";bin s;cc invcatok button;cn "Use selection";bin z;
bin z;
)

NB. ---- small helpers -------------------------------------------------------------------------------------------------
invtext=:4 :0
if. wdisparent 'inventory' do.
 wd 'psel inventory'
 wd 'set ',x,' text *',y
 wd 'psel catalogue'
end.
i.0 0
)
invget=:3 :0
wd 'psel inventory'
r=.wd 'get ',y,' text'
wd 'psel catalogue'
r
)
invprogress=:3 :0
if. 3=4!:0<'ckprogress' do. ckprogress y end.
if. 3=4!:0<'syncprogress' do. syncprogress y end.
if. 3=4!:0<'repprogress' do. repprogress y end.
if. 3=4!:0<'acqprog' do. acqprog y end.
if. 3=4!:0<'discprog' do. discprog y end.
if. invwaiting do. 'invstatus' invtext display y end.
if. 3=4!:0<'cslprogress' do. cslprogress y end.
i.0 0
)
invworkcontrols=:3 :0
if. wdisparent 'inventory' do.
 wd 'psel inventory'
 for_c. INVBUSY do. wd 'set ',(>c),' enable ',":y end.
 wd 'set invcancel enable ',":-.y
 if. invattached do. setclickable_catalogueqt_ 'invtable';y end.
 wd 'psel catalogue'
end.
i.0 0
)
invstatusfor=:3 :0
NB. y: database path -> '' when the catalogue was readable in the last calculation, else the reason
for_u. invU do.
 f=.>u
 if. (unhex >1{f)-:y do.
  if. -.(>2{f)-:'ok' do. unhex >2{f return. end.
 end.
end.
''
)
invregistered=:3 :0
r=.0$a:
for_f. invreg do.
 q=.>f
 if. (>5{q)-:'ok' do. r=.r,<unhex >1{q end.
end.
r
)

NB. ---- opening and closing ---------------------------------------------------------------------------------------------
catalogue_invshow_button=:3 :0
if. busy do. i.0 0 return. end.
invshowwindow''
)
invshowwindow=:3 :0
if. wdisparent 'inventory' do.
 wd 'psel inventory;pshow;ptop;pactive'
 i.0 0 return.
end.
wd 'psel catalogue'
rect=.wdqform''
wd INVFORM
wd 'psel inventory'
wd 'set invdimbox items ',; (DEL,each INVDIMTITLES),each DEL
wd 'set invdimbox select ',":invdimix
wd 'set invpagesize select ',":100 500 1000 i. invpagecap
wd 'set invfilter text *',invfilter
wd 'set invcancel enable 0'
pos=.(30+2{.rect),(800>.(2{rect)-60),(560>.(3{rect)-60)
wd 'pmove ',(":pos),';pshow'
invattached=:0
lastinvind=:_1 0
wd 'psel catalogue'
if. 0=#invreg do.
 invstart 'inv_catalogues'
else.
 invrequest''
end.
i.0 0
)
invclosewindow=:3 :0
if. wdisparent 'invcat' do. wd 'psel invcat;pclose' end.
if. wdisparent 'inventory' do. wd 'psel inventory;pclose' end.
invattached=:0
wd 'psel catalogue'
i.0 0
)
inventory_close=:invclosewindow
inventory_invclose_button=:invclosewindow
inventory_invhelp_button=:3 :0
helpopen 'INVENTORY'
)
catalogue_invback_button=:3 :0
invshowwindow''
)
invdrillclear=:3 :0
if. 3=4!:0<'cslclearbrowse' do. cslclearbrowse'' end.
msinventory=:''
msinvdesc=:''
invbackshown=:0
wd 'psel catalogue;set invback visible 0'
i.0 0
)

NB. ---- requests --------------------------------------------------------------------------------------------------------
invstart=:3 :0
NB. y: operation that needs no statistics arguments (inv_catalogues)
if. busy do. i.0 0 return. end.
invpending=:y
invwaiting=:1
'invstatus' invtext 'Reading the list of registered catalogues'
'inv' request ,<'op';y
)
invrequest=:3 :0
if. busy do. i.0 0 return. end.
if. 0=#invsel do.
 'invstatus' invtext 'No catalogue is selected. Use Catalogues... to choose at least one.'
 i.0 0 return.
end.
wd 'psel inventory'
invfilter=:wd 'get invfilter text'
invpagecap=:100 500 1000{~0".wd 'get invpagesize select'
wd 'psel catalogue'
invpending=:'inv_view'
invwaiting=:1
'invstatus' invtext 'Calculating: statistics come from the portable indexes of the catalogues; no drive is read'
pairs=.(<'op';'inv_view'),(<'dbs';msdbtext invsel),(<'dim';invdimid),(<'ifilter';invfilter),(<'isort';":invsortcol),(<'idesc';":invsortdesc),(<'ipage';":invpage),(<'ipagesize';":invpagecap),<'force';":invforce
invforce=:0
'inv' request pairs
)
invfail=:3 :0
if. 'csel_'-:5{.invpending do. cselfail y return. end.
if. 'sync_'-:5{.invpending do. syncfail y return. end.
if. 'cons_'-:5{.invpending do. cslfail y return. end.
if. 'repo_'-:5{.invpending do. repfail y return. end.
if. 'acq_'-:4{.invpending do. acqfail y return. end.
if. 'disc_'-:5{.invpending do. discfail y return. end.
invwaiting=:0
'invstatus' invtext 'Stopped: ',display 400{.y
i.0 0
)

NB. ---- replies ---------------------------------------------------------------------------------------------------------
invreply=:3 :0
if. 'csel_'-:5{.invpending do. cselreply y return. end.
if. 'sync_'-:5{.invpending do. syncreply y return. end.
if. 'cons_'-:5{.invpending do. cslreply y return. end.
if. 'repo_'-:5{.invpending do. reporeply y return. end.
if. 'acq_'-:4{.invpending do. acqreply y return. end.
if. 'disc_'-:5{.invpending do. discreply y return. end.
'texts nums rows ulines qlines'=.y
invwaiting=:0
select. invpending
case. 'inv_catalogues' do.
 invreg=:qlines
 invsel=:invregistered''
 if. 0=#invsel do.
  'invstatus' invtext 'No registered catalogue is available. Scan or open a catalogue first.'
 else.
  invrequest''
 end.
case. 'inv_view' do.
 invviewreply y
case. 'inv_drill' do.
 invdrillreply y
end.
i.0 0
)
invviewreply=:3 :0
'texts nums rows ulines qlines'=.y
invU=:ulines
invhdr=:<;._1 '|','hdr' msget texts
if. 5~:#invhdr do. invhdr=:5$<'' end.
invsortcol=:0".'sortcol' msget nums
invsortdesc=:0".'sortdesc' msget nums
invpages=:0".'pages' msget nums
invkeys=:0$a:
invlabels=:0$a:
shown=.(0,5)$a:
for_r. rows do.
 invkeys=:invkeys,<}.unhex >0{r
 invlabels=:invlabels,1{r
 shown=.shown,}.r
end.
invshown=:shown
wd 'psel inventory'
wd 'set invtotals text *',display 'totaltext' msget texts
wd 'set invselection text *',display 'selectiontext' msget texts
wd 'set invcoverage text *',display 'coverage' msget texts
hdrtext=.''
for_h. invhdr do. hdrtext=.hdrtext,' "',(display >h),'"' end.
wd 'set invtable shape ',(":#shown),' 5'
wd 'set invtable hdr',hdrtext
wd 'set invtable protect 1'
wd 'set invtable data ',; (DEL,each display each ,shown),each DEL
wd 'set invprev enable ',":invpage>0
wd 'set invnext enable ',":(invpage+1)<invpages
wd 'set invdrill enable ',":invdimid-.@-:'dup'
wd 'psel catalogue'
invtableattach''
'invstatus' invtext 'Ready. Click a column heading to sort. Select a row and press "Show these files in the browser" (or double-click it).'
i.0 0
)
invfit=:3 :0
auto=.widths_catalogueqt_ 'invtable'
if. 0=#auto do. return. end.
auto=.5{.auto
cap=.auto<.FITCAP
flex=.2 0 0 0 1
minw=.((flex>0)*140<.cap)+(flex<:0)*cap
view=.viewwidth_catalogueqt_ 'invtable'
w=.cap
if. view>0 do. w=.fitwidths_catalogueqt_ cap;view;flex;minw end.
setwidths_catalogueqt_ 'invtable';w
i.0 0
)
invtableattach=:3 :0
if. -.backendwd do. return. end.
if. -.active_catalogueqt_'' do. return. end.
wd 'psel inventory'
if. -.invattached do.
 invattached=:attach_catalogueqt_ 'invtable';(,5);0
 if. invattached do. makeinteractive_catalogueqt_ 'invtable' end.
end.
if. invattached do.
 fitcontents_catalogueqt_ 'invtable'
 invfit''
 setindicator_catalogueqt_ 'invtable';invsortcol;invsortdesc
 lastinvind=:getindicator_catalogueqt_ 'invtable'
end.
wd 'psel catalogue'
i.0 0
)

NB. ---- events ----------------------------------------------------------------------------------------------------------
inventory_invtable_hdrclick=:3 :0
if. -.invattached do. i.0 0 return. end.
wd 'psel inventory'
cur=.getindicator_catalogueqt_ 'invtable'
if. busy do.
 setindicator_catalogueqt_ 'invtable';invsortcol;invsortdesc
 lastinvind=:getindicator_catalogueqt_ 'invtable'
elseif. cur -.@-: lastinvind do.
 lastinvind=:cur
 invsortcol=:{.cur
 invsortdesc=:{:cur
 invpage=:0
 wd 'psel catalogue'
 invrequest''
end.
wd 'psel catalogue'
i.0 0
)
inventory_invdimbox_select=:3 :0
if. busy do. i.0 0 return. end.
wd 'psel inventory'
ix=.0".wd 'get invdimbox select'
wd 'set invfilter text *'
wd 'psel catalogue'
if. (ix<0)+.ix>:#invdims do. i.0 0 return. end.
invdimix=:ix
invdimid=:>ix{invdims
invsortcol=:_1
invsortdesc=:0
invpage=:0
invrequest''
)
inventory_invapply_button=:3 :0
if. busy do. i.0 0 return. end.
invpage=:0
invrequest''
)
inventory_invfilter_button=:inventory_invapply_button
inventory_invclearf_button=:3 :0
if. busy do. i.0 0 return. end.
wd 'psel inventory;set invfilter text *'
wd 'psel catalogue'
invpage=:0
invrequest''
)
inventory_invrefresh_button=:3 :0
if. busy do. i.0 0 return. end.
invforce=:1
invrequest''
)
inventory_invcancel_button=:3 :0
catalogue_cancel_button''
)
inventory_invprev_button=:3 :0
if. busy+.invpage<:0 do. i.0 0 return. end.
invpage=:invpage-1
invrequest''
)
inventory_invnext_button=:3 :0
if. busy+.(invpage+1)>:invpages do. i.0 0 return. end.
invpage=:invpage+1
invrequest''
)
inventory_invpagesize_select=:3 :0
if. busy do. i.0 0 return. end.
invpage=:0
invrequest''
)
inventory_invdrill_button=:3 :0
if. busy do. i.0 0 return. end.
wd 'psel inventory'
row=.{.0".'invtable' wdget wd 'qd'
wd 'psel catalogue'
if. (row<0)+.row>:#invkeys do.
 'invstatus' invtext 'Select a row first.'
 i.0 0 return.
end.
if. invdimid-:'dup' do.
 'invstatus' invtext 'Duplicate candidates are statistics only in DC6A: they cannot be listed as files yet.'
 i.0 0 return.
end.
invpending=:'inv_drill'
invwaiting=:1
'invstatus' invtext 'Preparing the browser view'
'inv' request (<'op';'inv_drill'),(<'dim';invdimid),(<'key';>row{invkeys),<'label';>row{invlabels
)
NB. A real double-click arrives as mbldbl. Two presses in quick succession on the same row (what scripted or touch input
NB. produces, because Windows only synthesises a double-click message from the physical mouse) count as one as well.
inventory_invtable_mbldbl=:inventory_invdrill_button
invlastdown=:_1 0
inventory_invtable_mbldown=:3 :0
now=.6!:1''
wd 'psel inventory'
row=.{.0".'invtable' wdget wd 'qd'
wd 'psel catalogue'
if. ((now-0{invlastdown)<0.45)*.row=1{invlastdown do.
 invlastdown=:_1 0
 inventory_invdrill_button ''
else.
 invlastdown=:now,row
end.
i.0 0
)
invdrillreply=:3 :0
'texts nums rows ulines qlines'=.y
msinventory=:'spec' msget texts
msinvdesc=:'description' msget texts
wd 'psel catalogue'
for_name.;:'name extension pathfilter minsize maxsize' do. (>name) settext '' end.
wd 'set state select 0;set hide value 0;set usefrom value 0;set useto value 0'
msreg=:invreg
mssel=:invsel
msdbsused=:mssel
wd 'set viewmode select 1'
setcrossmode 1
msshowonly=:0
msaccepted=:msfilterkey''
page=:0
wd 'set invback visible 1'
invbackshown=:1
wd 'pshow;ptop;pactive'
'invstatus' invtext 'Showing the files of the selected row in the browser window.'
'status' settext 'Inventory drill-down: ',msinvdesc,' • "Back to Inventory" returns to the statistics exactly as you left them.'
msquery''
)

NB. ---- catalogue selection ---------------------------------------------------------------------------------------------
invcatrefresh=:3 :0
items=.0$a:
for_f. invreg do.
 q=.>f
 db=.unhex >1{q
 label=.unhex >2{q
 where=.(unhex >3{q),' ',unhex >4{q
 bad=.invstatusfor db
 if. -.(>5{q)-:'ok' do. bad=.'UNAVAILABLE: the catalogue file is missing' end.
 if. #bad do.
  items=.items,<'[ ] ',label,'   UNAVAILABLE: ',bad
 else.
  mark=.(<db) e. invsel
  items=.items,<((mark{::'[ ] ';'[x] '),label,'   (',where,')')
 end.
end.
invcatitems=:items
wd 'psel invcat'
wd 'set invcatlist items ',; (DEL,each display each items),each DEL
wd 'psel catalogue'
i.0 0
)
inventory_invcats_button=:3 :0
if. busy do. i.0 0 return. end.
if. 0=#invreg do. syncopen'' return. end.   NB. nothing registered yet: offer to register a whole catalogue folder
if. wdisparent 'invcat' do. wd 'psel invcat;pclose' end.
wd INVCATFORM
invcatrefresh''
wd 'psel invcat;pshow'
i.0 0
)
invcat_invcatlist_button=:3 :0
wd 'psel invcat'
idx=.0".wd 'get invcatlist select'
wd 'psel catalogue'
if. (idx<0)+.idx>:#invreg do. i.0 0 return. end.
q=.>idx{invreg
if. -.(>5{q)-:'ok' do. i.0 0 return. end.
db=.unhex >1{q
if. 0<#invstatusfor db do. i.0 0 return. end.
if. (<db) e. invsel do. invsel=:invsel-.<db else. invsel=:invsel,<db end.
invcatrefresh''
wd 'psel invcat;set invcatlist select ',":idx
wd 'psel catalogue'
i.0 0
)
invcat_invcattoggle_button=:invcat_invcatlist_button
invcat_invcatall_button=:3 :0
r=.0$a:
for_d. invregistered'' do.
 if. 0=#invstatusfor >d do. r=.r,d end.
end.
invsel=:r
invcatrefresh''
)
invcat_invcatnone_button=:3 :0
invsel=:0$a:
invcatrefresh''
)
invcat_invcatok_button=:3 :0
wd 'psel invcat;pclose;psel catalogue'
invpage=:0
invrequest''
)
invcat_close=:invcat_invcatok_button

NB. DC6B: decisions from the Inventory (the project, rules and preview live in the Consolidation window)
inventory_invinc_button=:3 :0
cslinventorydecide 'include'
)
inventory_invexc_button=:3 :0
cslinventorydecide 'exclude'
)
inventory_invrev_button=:3 :0
cslinventorydecide 'review'
)
inventory_invcons_button=:3 :0
if. busy do. i.0 0 return. end.
cslopen''
)
