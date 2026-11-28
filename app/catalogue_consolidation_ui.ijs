NB. DC6B Consolidation window: selection rules (Include / Exclude / Review), consolidation projects, exact metadata-based preview,
NB. duplicate candidates and drill-down into the cross-drive browser. All calculation happens in the Python browse helper
NB. (SQLite over each catalogue's portable index, decisions stored in a separate project file); this file only shows results and
NB. sends the owner's choices. Nothing here scans a drive, copies a file or changes a catalogue or browser index.
cocurrent 'catalogueapp'
cslproj=:''
cslprojstatus=:'No project is open.'
cslplist=:0$a:
cslprofiles=:0$a:
cslreg=:0$a:
cslsrc=:0$a:
cslsrcextra=:0$a:
cslnewsel=:0$a:
cslnewitems=:0$a:
cslsrcitems=:0$a:
cslprojitems=:0$a:
cslprofnames=:0$a:
cslnamemode=:''
cslorigin=:'consol'
cslpending=:''
cslwaiting=:0
cslattached=:0
csldimix=:0
csldimid=:'state'
csldims=:;:'state catalogue content context category rule rules overrides sources dup dupg_size dupg_name_size dupg_name_size_mtime dupg_path'
CSLDIMTITLES=:'Selection summary (Include / Exclude / Review)';'By catalogue';'By content type';'By storage context (primary)';'By DC6A category (advisory)';'By effective rule';'Rules (profile and owner) - priority order';'Individual occurrence decisions';'Catalogues, coverage and snapshot status';'Duplicate candidates - summary (metadata only)';'Candidate groups: identical size (largest first)';'Candidate groups: identical name and size (largest first)';'Candidate groups: identical name, size and time (largest first)';'Candidate groups: repeated relative path (largest first)'
cslsortcol=:_1
cslsortdesc=:0
cslpage=:0
cslpages=:1
cslpagecap=:100
cslfilter=:''
cslkeys=:0$a:
cslrowlabels=:0$a:
cslshown=:(0,6)$a:
cslhdr=:6$<''
cslcompute=:1
cslrefresh=:0
cslbackshown=:0
lastcslind=:_1 0
cslscopeix=:0
cslstateix=:0
cslscopes=:'include';'include+review';'all'
cslstates=:'';'include';'exclude';'review'
CSLBUSY=:;:'cslview cslprojects cslsources cslrepo cslrecalc cslfilter cslapply cslclearf cstable cslprev cslnext cslpagesize cslscope cslstate cssdrill cslinc cslexc cslrev cslundo cslaccept csldel cslup csldown csltoggle'
cslmarkref=:''
dcrecalc=:0
consol_cslwork_button=:3 :0
acqopenwindow''
)
consol_cslhelp_button=:3 :0
helpopen 'CONSOLIDATION PROJECTS'
)

CSLFORM=:0 :0
pc consol;pn "Drive Catalogue — Consolidation";
bin v;
bin h;
cc cslprojlabel static;cn "Project: none";set cslprojlabel sizepolicy expanding fixed;
cc cslprojects button;cn "Projects...";
cc cslsources button;cn "Catalogues...";
cc cslrepo button;cn "Repository...";
cc cslwork button;cn "Workspace...";
cc cslrecalc button;cn "Recalculate preview";
cc cslcancel button;cn "Cancel calculation";
cc cslhelp button;cn "Help (F1)";
cc cslclose button;cn "Close";
bin z;
bin h;
cc cslviewlabel static;cn "Show";
cc cslview combobox;set cslview sizepolicy expanding fixed;
cc cslscopelabel static;cn "Duplicate scope";
cc cslscope combobox;set cslscope items "Included only" "Included and Review" "All participating";set cslscope select 0;
cc cslstatelabel static;cn "Show files that are";
cc cslstate combobox;set cslstate items "In any state" Include Exclude Review;set cslstate select 0;
bin z;
bin h;
cc cslfilterlabel static;cn "Filter rows (* and ? allowed)";
cc cslfilter edit;
cc cslapply button;cn "Apply filter";
cc cslclearf button;cn "Clear filter";
bin z;
cc csltotals static;
cc cslselection static;
cc cslcoverage static;
minwh 820 320;cc cstable table 0 6 selectrows;set cstable sizepolicy expanding expanding;
bin h;
cc cslprev button;cn "Previous";
cc cslnext button;cn "Next";
cc cslpagelabel static;cn "Per page";
cc cslpagesize combobox;set cslpagesize items 100 500 1000;set cslpagesize select 0;
bin s;
cc cssdrill button;cn "Show these files in the browser";
bin z;
bin h;
cc cslactionlabel static;cn "Selected row:";
cc cslinc button;cn "Include";
cc cslexc button;cn "Exclude";
cc cslrev button;cn "Review";
cc csltoggle button;cn "Turn rule on/off";
cc cslup button;cn "Move up";
cc csldown button;cn "Move down";
cc csldel button;cn "Delete / clear";
bin s;
cc cslundo button;cn "Undo last change";
cc cslaccept button;cn "Accept selection";
bin z;
cc cslstatus static;cn "Open or create a project with Projects...";
bin z;
)

CSLPROJFORM=:0 :0
pc conproj;pn "Consolidation projects";
bin v;
cc cslprojhelp static;cn "A project keeps its selection rules, individual decisions, catalogues and previews in its own file. Nothing is ever deleted from here.";
minwh 640 220;cc cslprojlist listbox;
bin h;
cc cslprojopen button;cn "Open";
cc cslprojnew button;cn "New project...";
cc cslprojdup button;cn "Duplicate...";
cc cslprojprof button;cn "Save rules as profile...";
bin s;
cc cslprojclose button;cn "Close";
bin z;
bin z;
)

CSLNEWFORM=:0 :0
pc connew;pn "New consolidation project";
bin v;
bin h;cc cslnewnamelabel static;cn "Project name";cc cslnewname edit;bin z;
bin h;cc cslnewproflabel static;cn "Starting profile";cc cslnewprofile combobox;set cslnewprofile sizepolicy expanding fixed;bin z;
cc cslnewtitle static;cn "Check the catalogues to include. Others can be added later; unavailable ones are listed with the reason.";
minwh 720 220;cc cslnewlist listbox;
bin h;cc cslnewtoggle button;cn "Check / uncheck";cc cslnewall button;cn "Select all";cc cslnewnone button;cn "Deselect all";bin s;cc cslnewok button;cn "Create project";cc cslnewcancel button;cn "Cancel";bin z;
bin z;
)

CSLNAMEFORM=:0 :0
pc conname;pn "Drive Catalogue — name";
bin v;
cc cslnamelabel static;cn "Name";
cc cslname edit;
bin h;bin s;cc cslnameok button;cn "OK";cc cslnamecancel button;cn "Cancel";bin z;
bin z;
)

CSLSRCFORM=:0 :0
pc consrc;pn "Project catalogues";
bin v;
cc cslsrctitle static;cn "Catalogues in this project. Excluding a catalogue only removes it from the estimates (for example a second registration of the same drive); nothing is deleted or renamed.";
minwh 820 260;cc cslsrclist listbox;
bin h;
cc cslsrcsync button;cn "Synchronize Catalogue Folder...";
cc cslsrctoggle button;cn "In estimates / not in estimates (or add to project)";
cc cslsrcaccept button;cn "Accept new snapshot";
bin s;
cc cslsrcclose button;cn "Close";
bin z;
bin z;
)

CSLMARKFORM=:0 :0
pc conmark;pn "Selection decision for the selected file";
bin v;
cc cslmarktitle static;cn "Decide for the selected result. The decision is stored in the open consolidation project only; no file is touched.";
cc cslmarkscope combobox;set cslmarkscope items "This file occurrence only" "This directory and everything below it" "Only the files directly in this directory";set cslmarkscope select 0;
bin h;
cc cslmarkinc button;cn "Include";
cc cslmarkexc button;cn "Exclude";
cc cslmarkrev button;cn "Review";
bin s;
cc cslmarkclose button;cn "Close";
bin z;
bin z;
)

NB. ---- small helpers -------------------------------------------------------------------------------------------------------
csltext=:4 :0
if. wdisparent 'consol' do.
 wd 'psel consol'
 wd 'set ',x,' text *',y
 wd 'psel catalogue'
end.
i.0 0
)
cslsay=:3 :0
NB. Message to whichever window the owner acted in.
if. (cslorigin-:'main')+.-.wdisparent 'consol' do.
 'status' settext display y
else.
 'cslstatus' csltext display y
 if. cslorigin-:'inventory' do. 'invstatus' invtext display y end.
end.
i.0 0
)
cslprogress=:3 :0
if. cslwaiting do. 'cslstatus' csltext display y end.
i.0 0
)
cslworkcontrols=:3 :0
if. wdisparent 'consol' do.
 wd 'psel consol'
 for_c. CSLBUSY do. wd 'set ',(>c),' enable ',":y end.
 wd 'set cslcancel enable ',":-.y
 if. cslattached do. setclickable_catalogueqt_ 'cstable';y end.
 wd 'psel catalogue'
end.
i.0 0
)
cslgetdb=:3 :0
NB. registered catalogue paths whose files exist
r=.0$a:
for_f. cslreg do.
 q=.>f
 if. (>5{q)-:'ok' do. r=.r,<unhex >1{q end.
end.
r
)
cslrow=:3 :0
wd 'psel consol'
row=.{.0".'cstable' wdget wd 'qd'
wd 'psel catalogue'
if. (row<0)+.row>:#cslkeys do. _1 else. row end.
)

NB. ---- generic requests -----------------------------------------------------------------------------------------------------
cslcall=:4 :0
NB. x: busy text; y: boxed (key;value) pairs including op
if. busy do. i.0 0 return. end.
op=.>1{>0{y
cslpending=:op
invpending=:op
cslwaiting=:1
'cslstatus' csltext display x
if. cslorigin-:'inventory' do. 'invstatus' invtext display x end.
if. cslorigin-:'main' do. 'status' settext display x end.
'inv' request y
)
cslopen=:3 :0
NB. opens (or raises) the window; first use asks the helper for the project state
cslorigin=:'consol'
if. wdisparent 'consol' do.
 wd 'psel consol;pshow;ptop;pactive'
 i.0 0 return.
end.
wd 'psel catalogue'
rect=.wdqform''
wd CSLFORM
wd 'psel consol'
wd 'set cslview items ',; (DEL,each CSLDIMTITLES),each DEL
wd 'set cslview select ',":csldimix
wd 'set cslpagesize select ',":100 500 1000 i. cslpagecap
wd 'set cslscope select ',":cslscopeix
wd 'set cslstate select ',":cslstateix
wd 'set cslfilter text *',cslfilter
wd 'set cslcancel enable 0'
wd 'set cslprojlabel text *',display 'Project: ',(cslproj-:''){::cslproj;'(none)'
pos=.(40+2{.rect),(860>.(2{rect)-60),(600>.(3{rect)-60)
wd 'pmove ',(":pos),';pshow'
cslattached=:0
lastcslind=:_1 0
wd 'psel catalogue'
cslrequestprojects''
i.0 0
)
cslrequestprojects=:3 :0
'Reading the list of consolidation projects' cslcall ,<'op';'cons_projects'
)
cslrequest=:3 :0
if. busy do. i.0 0 return. end.
if. ''-:cslproj do.
 'cslstatus' csltext 'No project is open. Use Projects... to create or open one.'
 i.0 0 return.
end.
wd 'psel consol'
cslfilter=:wd 'get cslfilter text'
cslpagecap=:100 500 1000{~0".wd 'get cslpagesize select'
cslscopeix=:0".wd 'get cslscope select'
cslstateix=:0".wd 'get cslstate select'
wd 'psel catalogue'
pairs=.(<'op';'cons_view'),(<'dim';csldimid),(<'ifilter';cslfilter),(<'isort';":cslsortcol),(<'idesc';":cslsortdesc),(<'ipage';":cslpage),(<'ipagesize';":cslpagecap),(<'dupscope';>cslscopeix{cslscopes),(<'compute';":cslcompute),<'refresh';":cslrefresh
cslrefresh=:0
cslcompute=:1
'Calculating: exact counts come from the portable indexes of the catalogues; no drive is read' cslcall pairs
)

NB. ---- opening, closing -----------------------------------------------------------------------------------------------------
catalogue_cslshow_button=:3 :0
if. busy do. i.0 0 return. end.
cslopen''
)
catalogue_cslback_button=:3 :0
cslopen''
)
cslclosewindow=:3 :0
for_f.;:'conmark consrc conname connew conproj consol' do.
 if. wdisparent >f do. wd 'psel ',(>f),';pclose' end.
end.
cslattached=:0
wd 'psel catalogue'
i.0 0
)
consol_close=:cslclosewindow
consol_cslclose_button=:cslclosewindow
consol_cslrepo_button=:3 :0
repopenwindow''
)
conproj_close=:3 :0
wd 'psel catalogue'
i.0 0
)
conproj_cslprojclose_button=:3 :0
wd 'psel conproj;pclose;psel catalogue'
i.0 0
)
cslclearbrowse=:3 :0
cslbackshown=:0
wd 'psel catalogue;set cslback visible 0'
i.0 0
)

NB. ---- replies ---------------------------------------------------------------------------------------------------------------
cslfail=:3 :0
cslwaiting=:0
cslsay 'Stopped: ',400{.y
i.0 0
)
cslheader=:3 :0
'texts nums rows ulines qlines'=.y
p=.'project' msget texts
if. #p do. cslproj=:p else. cslproj=:'' end.
cslprojstatus=:'projectstatus' msget texts
if. wdisparent 'consol' do.
 wd 'psel consol'
 wd 'set cslprojlabel text *',display 'Project: ',((cslproj-:''){::cslproj;'(none)'),'   [',cslprojstatus,']'
 wd 'psel catalogue'
end.
i.0 0
)
cslreply=:3 :0
'texts nums rows ulines qlines'=.y
cslwaiting=:0
cslheader y
msg=.'message' msget texts
select. cslpending
case. 'cons_projects' do.
 cslplist=:qlines
 cslprofiles=:ulines
 cslprofnames=:0$a:
 for_u. ulines do. cslprofnames=:cslprofnames,<unhex >1{>u end.
 if. wdisparent 'conproj' do. cslprojrefresh'' end.
 if. cslorigin-:'consol' do.
  if. #cslproj do. cslrequest'' else. cslsay 'Open or create a project with Projects... Choose a catalogue set and a starting profile.' end.
 end.
case. 'cons_catalogues' do.
 cslreg=:qlines
 cslnewopen''
case. 'cons_create' do.
 cslinfo ulines
 csldimid=:'state'
 csldimix=:0
 cslsortcol=:_1
 cslpage=:0
 cslcompute=:1
 if. wdisparent 'connew' do. wd 'psel connew;pclose;psel catalogue' end.
 cslrequest''
case. 'cons_open';'cons_duplicate' do.
 csldimid=:'state'
 csldimix=:0
 cslsortcol=:_1
 cslpage=:0
 if. wdisparent 'conproj' do. wd 'psel conproj;pclose;psel catalogue' end.
 if. wdisparent 'conname' do. wd 'psel conname;pclose;psel catalogue' end.
 wd 'psel consol'
 wd 'set cslview select 0'
 wd 'psel catalogue'
 cslrequest''
case. 'cons_view' do.
 cslviewreply y
 if. dcrecalc do.
  dcrecalc=:0
  if. -.dcquiet do. dcnotify 'consol' end.
 end.
case. 'cons_sources' do.
 cslsrc=:qlines
 cslsrcextra=:ulines
 cslsrcrefresh''
case. 'cons_drill' do.
 cslbrowsereply y
case. 'cons_rule';'cons_rule_action';'cons_undo';'cons_mark';'cons_accept' do.
 cslsay msg
 NB. decisions changed: show the previous figures marked out of date; the owner presses Recalculate preview
 if. -.(cslpending-:'cons_accept')+.(cslpending-:'cons_mark') do.
  if. wdisparent 'consol' do.
   cslcompute=:0
   cslrequest''
  end.
 end.
case. 'cons_participate';'cons_add_sources';'cons_refresh_sources' do.
 cslsay msg
 cslsrcrequest''
 NB. the catalogue list reply follows; the table is refreshed after it (see cslsrcrefresh)
case. 'cons_save_profile' do.
 if. wdisparent 'conname' do. wd 'psel conname;pclose;psel catalogue' end.
 cslsay 'Profile saved. It is offered when creating a new project.'
 cslrequestprojects''
end.
NB. DC6D: tell the other windows (workspace, repository) about a change; a refresh they asked for themselves is quiet
if. -.dcquiet do.
 if. (<cslpending) e. 'cons_create';'cons_open';'cons_duplicate';'cons_rule';'cons_rule_action';'cons_undo';'cons_mark';'cons_accept';'cons_participate';'cons_add_sources';'cons_refresh_sources' do. dcnotify 'consol' end.
end.
dcquiet=:0
i.0 0
)
cslinfo=:3 :0
NB. catalogues that could not be added to a new project: say so
if. 0<#y do.
 txt=.''
 for_u. y do. txt=.txt,(>unhex >2{>u),'; ' end.
 cslsay 'Some catalogues were not added (unavailable): ',txt
end.
i.0 0
)
cslviewreply=:3 :0
'texts nums rows ulines qlines'=.y
cslhdr=:<;._1 '|','hdr' msget texts
if. 6~:#cslhdr do. cslhdr=:6$<'' end.
cslsortcol=:0".'sortcol' msget nums
cslsortdesc=:0".'sortdesc' msget nums
cslpages=:0".'pages' msget nums
cslkeys=:0$a:
cslrowlabels=:0$a:
shown=.(0,6)$a:
for_r. rows do.
 cslkeys=:cslkeys,<}.unhex >0{r
 cslrowlabels=:cslrowlabels,1{r
 shown=.shown,}.r
end.
cslshown=:shown
wd 'psel consol'
wd 'set csltotals text *',display 'totaltext' msget texts
wd 'set cslselection text *',display 'selectiontext' msget texts
wd 'set cslcoverage text *',display 'coverage' msget texts
hdrtext=.''
for_h. cslhdr do. hdrtext=.hdrtext,' "',(display >h),'"' end.
wd 'set cstable shape ',(":#shown),' 6'
wd 'set cstable hdr',hdrtext
wd 'set cstable protect 1'
wd 'set cstable data ',; (DEL,each display each ,shown),each DEL
wd 'set cslprev enable ',":cslpage>0
wd 'set cslnext enable ',":(cslpage+1)<cslpages
wd 'psel catalogue'
csltableattach''
cslsay 'Ready. Click a column heading to sort. Select a row, then press Include, Exclude or Review, or show its files in the browser.'
i.0 0
)
cslfit=:3 :0
auto=.widths_catalogueqt_ 'cstable'
if. 0=#auto do. return. end.
auto=.6{.auto
cap=.auto<.FITCAP
flex=.2 0 0 1 1 1
if. csldimid-:'rules' do. flex=.0 0 2 3 0 1 end.
if. (<csldimid) e. 'sources';'overrides' do. flex=.2 0 0 0 0 3 end.
if. 'dup'-:3{.csldimid do. flex=.2 1 1 1 1 1 end.
minw=.((flex>0)*120<.cap)+(flex<:0)*cap
view=.viewwidth_catalogueqt_ 'cstable'
w=.cap
if. view>0 do. w=.fitwidths_catalogueqt_ cap;view;flex;minw end.
setwidths_catalogueqt_ 'cstable';w
i.0 0
)
csltableattach=:3 :0
if. -.backendwd do. return. end.
if. -.active_catalogueqt_'' do. return. end.
wd 'psel consol'
if. -.cslattached do.
 cslattached=:attach_catalogueqt_ 'cstable';(,6);0
 if. cslattached do. makeinteractive_catalogueqt_ 'cstable' end.
end.
if. cslattached do.
 fitcontents_catalogueqt_ 'cstable'
 cslfit''
 setindicator_catalogueqt_ 'cstable';cslsortcol;cslsortdesc
 lastcslind=:getindicator_catalogueqt_ 'cstable'
end.
wd 'psel catalogue'
i.0 0
)

NB. ---- events ------------------------------------------------------------------------------------------------------------------
consol_cstable_hdrclick=:3 :0
if. -.cslattached do. i.0 0 return. end.
wd 'psel consol'
cur=.getindicator_catalogueqt_ 'cstable'
if. busy do.
 setindicator_catalogueqt_ 'cstable';cslsortcol;cslsortdesc
 lastcslind=:getindicator_catalogueqt_ 'cstable'
elseif. cur -.@-: lastcslind do.
 lastcslind=:cur
 cslsortcol=:{.cur
 cslsortdesc=:{:cur
 cslpage=:0
 wd 'psel catalogue'
 cslcompute=:0
 cslrequest''
end.
wd 'psel catalogue'
i.0 0
)
consol_cslview_select=:3 :0
if. busy do. i.0 0 return. end.
wd 'psel consol'
ix=.0".wd 'get cslview select'
wd 'set cslfilter text *'
wd 'psel catalogue'
if. (ix<0)+.ix>:#csldims do. i.0 0 return. end.
csldimix=:ix
csldimid=:>ix{csldims
cslsortcol=:_1
cslsortdesc=:0
cslpage=:0
cslcompute=:1
cslrequest''
)
consol_cslscope_select=:3 :0
if. busy do. i.0 0 return. end.
if. 'dup'-:3{.csldimid do.
 cslpage=:0
 cslrequest''
end.
i.0 0
)
consol_cslapply_button=:3 :0
if. busy do. i.0 0 return. end.
cslpage=:0
cslcompute=:0
cslrequest''
)
consol_cslclearf_button=:3 :0
if. busy do. i.0 0 return. end.
wd 'psel consol;set cslfilter text *'
wd 'psel catalogue'
cslpage=:0
cslcompute=:0
cslrequest''
)
consol_cslrecalc_button=:3 :0
if. busy do. i.0 0 return. end.
dcrecalc=:1
cslrefresh=:1
cslcompute=:1
cslrequest''
)
consol_cslcancel_button=:3 :0
catalogue_cancel_button''
)
consol_cslprev_button=:3 :0
if. busy+.cslpage<:0 do. i.0 0 return. end.
cslpage=:cslpage-1
cslcompute=:0
cslrequest''
)
consol_cslnext_button=:3 :0
if. busy+.(cslpage+1)>:cslpages do. i.0 0 return. end.
cslpage=:cslpage+1
cslcompute=:0
cslrequest''
)
consol_cslpagesize_select=:3 :0
if. busy do. i.0 0 return. end.
cslpage=:0
cslcompute=:0
cslrequest''
)

NB. ---- drill-down into the existing browser ---------------------------------------------------------------------------------
consol_cssdrill_button=:3 :0
if. busy do. i.0 0 return. end.
row=.cslrow''
if. row<0 do.
 cslsay 'Select a row first.'
 i.0 0 return.
end.
wd 'psel consol'
cslstateix=:0".wd 'get cslstate select'
wd 'psel catalogue'
'Preparing the browser view' cslcall (<'op';'cons_drill'),(<'dim';csldimid),(<'key';>row{cslkeys),(<'state';>cslstateix{cslstates),<'label';>row{cslrowlabels
)
consol_cstable_mbldbl=:consol_cssdrill_button
csllastdown=:_1 0
consol_cstable_mbldown=:3 :0
now=.6!:1''
row=.cslrow''
if. ((now-0{csllastdown)<0.45)*.(row=1{csllastdown)*.row>:0 do.
 csllastdown=:_1 0
 consol_cssdrill_button ''
else.
 csllastdown=:now,row
end.
i.0 0
)
cslbrowsereply=:3 :0
'texts nums rows ulines qlines'=.y
msinventory=:'spec' msget texts
msinvdesc=:'description' msget texts
wd 'psel catalogue'
for_name.;:'name extension pathfilter minsize maxsize' do. (>name) settext '' end.
wd 'set state select 0;set hide value 0;set usefrom value 0;set useto value 0'
NB. the browser searches exactly the open project's catalogues (qlines: registry format, ulines: project databases)
msreg=:qlines
mssel=:0$a:
for_u. ulines do. mssel=:mssel,<unhex >1{>u end.
msdbsused=:mssel
wd 'set viewmode select 1'
setcrossmode 1
msshowonly=:0
msaccepted=:msfilterkey''
page=:0
wd 'set invback visible 0'
invbackshown=:0
wd 'set cslback visible 1'
cslbackshown=:1
wd 'pshow;ptop;pactive'
cslsay 'Showing the files of the selected row in the browser window.'
'status' settext 'Consolidation drill-down: ',msinvdesc,' • "Back to Consolidation" returns to the preview exactly as you left it.'
msquery''
)

NB. ---- decisions from rows ----------------------------------------------------------------------------------------------------------
cslstateaction=:3 :0
NB. y: include|exclude|review. In a rule list this changes that rule; elsewhere it adds an owner rule for the selected row.
if. busy do. i.0 0 return. end.
row=.cslrow''
if. row<0 do.
 cslsay 'Select a row first.'
 i.0 0 return.
end.
key=.>row{cslkeys
select. csldimid
case. 'rules';'overrides' do.
 cslorigin=:'consol'
 'Saving the decision' cslcall (<'op';'cons_rule_action'),(<'key';key),<'action';'state:',y
case. 'catalogue';'content';'context';'category' do.
 cslorigin=:'consol'
 'Saving the decision' cslcall (<'op';'cons_rule'),(<'dim';csldimid),(<'key';key),(<'label';>row{cslrowlabels),<'state';y
case. do.
 cslsay 'This view cannot be used to decide. Use Catalogue, Content type, Storage context or Category rows, the rule list, or the Inventory window for extensions, directories, years and sizes.'
end.
i.0 0
)
consol_cslinc_button=:3 :0
cslstateaction 'include'
)
consol_cslexc_button=:3 :0
cslstateaction 'exclude'
)
consol_cslrev_button=:3 :0
cslstateaction 'review'
)
cslruleaction=:3 :0
if. busy do. i.0 0 return. end.
row=.cslrow''
if. row<0 do.
 cslsay 'Select a rule first.'
 i.0 0 return.
end.
if. -.(<csldimid) e. 'rules';'overrides' do.
 cslsay 'Open the rule list (Show: Rules) to turn rules on or off, move or delete them.'
 i.0 0 return.
end.
cslorigin=:'consol'
'Saving the change' cslcall (<'op';'cons_rule_action'),(<'key';>row{cslkeys),<'action';y
)
consol_csltoggle_button=:3 :0
cslruleaction 'toggle'
)
consol_cslup_button=:3 :0
cslruleaction 'up'
)
consol_csldown_button=:3 :0
cslruleaction 'down'
)
consol_csldel_button=:3 :0
if. csldimid-:'overrides' do. cslruleaction 'clear' else. cslruleaction 'delete' end.
)
consol_cslundo_button=:3 :0
if. busy do. i.0 0 return. end.
cslorigin=:'consol'
'Undoing the last change' cslcall ,<'op';'cons_undo'
)
consol_cslaccept_button=:3 :0
if. busy do. i.0 0 return. end.
cslorigin=:'consol'
'Recording the acceptance of the previewed selection' cslcall ,<'op';'cons_accept'
)

NB. Inventory window: Include / Exclude / Review for the selected Inventory row, in the open project.
cslinventorydecide=:3 :0
if. busy do. i.0 0 return. end.
wd 'psel inventory'
row=.{.0".'invtable' wdget wd 'qd'
wd 'psel catalogue'
if. (row<0)+.row>:#invkeys do.
 'invstatus' invtext 'Select a row first.'
 i.0 0 return.
end.
cslorigin=:'inventory'
'Saving the decision' cslcall (<'op';'cons_rule'),(<'dim';invdimid),(<'key';>row{invkeys),(<'label';>row{invlabels),<'state';y
)

NB. ---- projects ------------------------------------------------------------------------------------------------------------------
cslprojrefresh=:3 :0
items=.0$a:
for_f. cslplist do.
 q=.>f
 items=.items,<(unhex >1{q),'    (modified ',(unhex >3{q),')'
end.
cslprojitems=:items
wd 'psel conproj'
wd 'set cslprojlist items ',; (DEL,each display each items),each DEL
wd 'psel catalogue'
i.0 0
)
consol_cslprojects_button=:3 :0
if. busy do. i.0 0 return. end.
if. wdisparent 'conproj' do. wd 'psel conproj;pshow;ptop' return. end.
wd CSLPROJFORM
cslprojrefresh''
wd 'psel conproj;pshow'
i.0 0
)
cslprojselected=:3 :0
wd 'psel conproj'
ix=.0".wd 'get cslprojlist select'
wd 'psel catalogue'
if. (ix<0)+.ix>:#cslplist do. _1 else. ix end.
)
conproj_cslprojopen_button=:3 :0
if. busy do. i.0 0 return. end.
ix=.cslprojselected''
if. ix<0 do. i.0 0 return. end.
cslorigin=:'consol'
'Opening the project' cslcall (<'op';'cons_open'),<'path';unhex >2{>ix{cslplist
)
conproj_cslprojlist_button=:conproj_cslprojopen_button
conproj_cslprojnew_button=:3 :0
if. busy do. i.0 0 return. end.
cslorigin=:'consol'
'Reading the registered catalogues' cslcall ,<'op';'cons_catalogues'
)
cslnewopen=:3 :0
if. wdisparent 'connew' do. wd 'psel connew;pclose' end.
wd CSLNEWFORM
wd 'psel connew'
wd 'set cslnewprofile items ',; (DEL,each display each cslprofnames),each DEL
wd 'set cslnewprofile select 0'
cslnewsel=:cslgetdb''
cslnewrefresh''
wd 'psel connew;pshow'
i.0 0
)
cslnewrefresh=:3 :0
items=.0$a:
for_f. cslreg do.
 q=.>f
 db=.unhex >1{q
 label=.unhex >2{q
 where=.(unhex >3{q),' ',unhex >4{q
 if. -.(>5{q)-:'ok' do.
  items=.items,<'[ ] ',label,'   UNAVAILABLE: the catalogue file is missing'
 else.
  mark=.(<db) e. cslnewsel
  items=.items,<((mark{::'[ ] ';'[x] '),label,'   (',where,')')
 end.
end.
cslnewitems=:items
wd 'psel connew'
wd 'set cslnewlist items ',; (DEL,each display each items),each DEL
wd 'psel catalogue'
i.0 0
)
connew_cslnewlist_button=:3 :0
wd 'psel connew'
idx=.0".wd 'get cslnewlist select'
wd 'psel catalogue'
if. (idx<0)+.idx>:#cslreg do. i.0 0 return. end.
q=.>idx{cslreg
if. -.(>5{q)-:'ok' do. i.0 0 return. end.
db=.unhex >1{q
if. (<db) e. cslnewsel do. cslnewsel=:cslnewsel-.<db else. cslnewsel=:cslnewsel,<db end.
cslnewrefresh''
wd 'psel connew;set cslnewlist select ',":idx
wd 'psel catalogue'
i.0 0
)
connew_cslnewtoggle_button=:connew_cslnewlist_button
connew_cslnewall_button=:3 :0
cslnewsel=:cslgetdb''
cslnewrefresh''
)
connew_cslnewnone_button=:3 :0
cslnewsel=:0$a:
cslnewrefresh''
)
connew_cslnewcancel_button=:3 :0
wd 'psel connew;pclose;psel catalogue'
i.0 0
)
connew_close=:connew_cslnewcancel_button
connew_cslnewok_button=:3 :0
if. busy do. i.0 0 return. end.
wd 'psel connew'
name=.wd 'get cslnewname text'
pix=.0".wd 'get cslnewprofile select'
wd 'psel catalogue'
if. 0=#name -. ' ' do.
 'status' settext 'A project needs a name.'
 i.0 0 return.
end.
if. 0=#cslnewsel do.
 'status' settext 'Check at least one catalogue (others can be added later).'
 i.0 0 return.
end.
cslorigin=:'consol'
prof=.(pix<#cslprofnames){::'Lifetime Historical Data';pix{::cslprofnames
'Creating the project: the portable index of each catalogue is prepared if missing; no drive is read' cslcall (<'op';'cons_create'),(<'name';name),(<'profile';prof),<'dbs';msdbtext cslnewsel
)
conproj_cslprojdup_button=:3 :0
if. busy do. i.0 0 return. end.
cslnamemode=:'duplicate'
cslnameopen 'Name for the copy of the open project'
)
conproj_cslprojprof_button=:3 :0
if. busy do. i.0 0 return. end.
cslnamemode=:'profile'
cslnameopen 'Name for the new profile (saved from the open project''s rules)'
)
cslnameopen=:3 :0
if. wdisparent 'conname' do. wd 'psel conname;pclose' end.
wd CSLNAMEFORM
wd 'psel conname'
wd 'set cslnamelabel text *',y
wd 'psel conname;pshow'
i.0 0
)
conname_cslnameok_button=:3 :0
if. busy do. i.0 0 return. end.
wd 'psel conname'
name=.wd 'get cslname text'
wd 'psel catalogue'
if. 0=#name -. ' ' do. i.0 0 return. end.
cslorigin=:'consol'
if. cslnamemode-:'duplicate' do.
 'Copying the project' cslcall (<'op';'cons_duplicate'),<'name';name
else.
 'Saving the profile' cslcall (<'op';'cons_save_profile'),<'name';name
end.
)
conname_cslnamecancel_button=:3 :0
wd 'psel conname;pclose;psel catalogue'
i.0 0
)
conname_close=:conname_cslnamecancel_button

NB. ---- project catalogues -------------------------------------------------------------------------------------------------------
cslsrcrequest=:3 :0
cslorigin=:'consol'
'Checking the project catalogues' cslcall ,<'op';'cons_sources'
)
consol_cslsources_button=:3 :0
if. busy do. i.0 0 return. end.
if. ''-:cslproj do.
 cslsay 'Open or create a project first.'
 i.0 0 return.
end.
if. wdisparent 'consrc' do. wd 'psel consrc;pshow;ptop' end.
cslsrcrequest''
)
cslsrcrefresh=:3 :0
items=.0$a:
for_f. cslsrc do.
 q=.>f
 label=.unhex >2{q
 state=.>3{q
 inest=.(,'1')-:>4{q
 note=.unhex >5{q
 items=.items,<((inest{::'[ ] ';'[x] '),label,'   ',state,(inest{::'   (not in estimates)';''),(0<#note){.'   ',note)
end.
for_f. cslsrcextra do.
 q=.>f
 items=.items,<'[+] ',(unhex >2{q),'   registered, not in this project'
end.
cslsrcitems=:items
if. -.wdisparent 'consrc' do. wd CSLSRCFORM end.
wd 'psel consrc'
wd 'set cslsrclist items ',; (DEL,each display each items),each DEL
wd 'psel consrc;pshow'
wd 'psel catalogue'
i.0 0
)
cslsrcselected=:3 :0
wd 'psel consrc'
ix=.0".wd 'get cslsrclist select'
wd 'psel catalogue'
ix
)
consrc_cslsrctoggle_button=:3 :0
if. busy do. i.0 0 return. end.
ix=.cslsrcselected''
n=.#cslsrc
if. (ix<0)+.ix>:n+#cslsrcextra do. i.0 0 return. end.
cslorigin=:'consol'
if. ix<n do.
 q=.>ix{cslsrc
 on=.(,'1')-:>4{q
 'Saving' cslcall (<'op';'cons_participate'),(<'key';unhex >1{q),(<'on';":-.on),<'note';(on){::'';'excluded by the owner from the consolidation estimates'
else.
 q=.>(ix-n){cslsrcextra
 'Adding the catalogue (its portable index is prepared if missing)' cslcall (<'op';'cons_add_sources'),<'dbs';unhex >1{q
end.
)
consrc_cslsrclist_button=:consrc_cslsrctoggle_button
consrc_cslsrcaccept_button=:3 :0
if. busy do. i.0 0 return. end.
ix=.cslsrcselected''
if. (ix<0)+.ix>:#cslsrc do. i.0 0 return. end.
q=.>ix{cslsrc
if. -.(>3{q)-:'changed' do.
 cslsay 'Only a catalogue marked "changed" has a new snapshot to accept.'
 i.0 0 return.
end.
cslorigin=:'consol'
'Accepting the new snapshot; decisions are not changed' cslcall (<'op';'cons_refresh_sources'),<'keys';unhex >1{q
)
consrc_cslsrcclose_button=:3 :0
wd 'psel consrc;pclose;psel catalogue'
i.0 0
)
consrc_close=:consrc_cslsrcclose_button

NB. ---- decision for the file selected in the browser -----------------------------------------------------------------------
catalogue_selmark_button=:3 :0
if. busy do. i.0 0 return. end.
if. -.crossmode do. i.0 0 return. end.
cell=.0".'files' wdget wd 'qd'
row=.{.cell
if. (row<0)+.row>:#pageids do.
 'status' settext 'Select a result first.'
 i.0 0 return.
end.
cslmarkref=:>row{msrefs
if. wdisparent 'conmark' do. wd 'psel conmark;pshow;ptop' return. end.
wd CSLMARKFORM
wd 'psel conmark;pshow'
wd 'psel catalogue'
i.0 0
)
cslmarkdo=:3 :0
if. busy do. i.0 0 return. end.
wd 'psel conmark'
scope=.0".wd 'get cslmarkscope select'
wd 'psel catalogue'
cslorigin=:'main'
'Saving the decision' cslcall (<'op';'cons_mark'),(<'dbs';msdbtext msdbsused),(<'ref';cslmarkref),(<'state';y),<'scope';>scope{'file';'tree';'folder'
)
conmark_cslmarkinc_button=:3 :0
cslmarkdo 'include'
)
conmark_cslmarkexc_button=:3 :0
cslmarkdo 'exclude'
)
conmark_cslmarkrev_button=:3 :0
cslmarkdo 'review'
)
conmark_cslmarkclose_button=:3 :0
wd 'psel conmark;pclose;psel catalogue'
i.0 0
)
conmark_close=:conmark_cslmarkclose_button
