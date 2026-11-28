NB. DC6D2A Discovery window: the natural starting point for exploring historical information.  Search every registered catalogue (or the ones
NB. chosen in Catalogues...), see the results as individual occurrences or grouped by filename / filename and exact size / filename, size and
NB. modified time / source catalogue, see which catalogues hold the highlighted information (or the information of interest collected
NB. from several searches) ranked by occurrence count, information groups covered or logical bytes, and open the containing directory of any
NB. occurrence in the ordinary catalogue browser with a button that returns here.  Nothing needs the original drives.  All work happens in
NB. the browse helper (catalogue_discovery*.py, J calculation in catalogue_discover.ijs); this file shows results and sends the owner's choices.
cocurrent 'catalogueapp'
discwaiting=:0
discpending=:''
discq=:0$a:
discdirty=:''
discreg=:0$a:
discglist=:0$a:
discglabels=:0$a:
discgkeys=:0$a:
discslist=:0$a:
discsdb=:0$a:
discodb=:0$a:
discorow=:0$a:
discgrp=:_1
discsrc=:_1
discinterest=:0$a:
discilab=:0$a:
   discinterestkeys=:0$a:
 discinterestkeys=:0$a:
discinterestkeys=:0$a:
disclastkey=:''
discpage=:0
discpages=:1
discresults=:0
discattached=:0
discattachtries=:0
discgind=:0 0
discsind=:1 1
discoind=:_1 0
discssort=:_1
discsdesc=:0
discosort=:_1
discodesc=:0
discselkey=:_1
discoccdbkeep=:''
discoccrowkeep=:_1
discpreservesort=:0
discexplorepending=:0
discbackshown=:0
discquiet=:0
discstale=:0
discsearchkey=:''
discsetkey=:0
discclearint=:0
discmodes=:;:'occ name namesize namesizedate catalogue'
discsorts=:;:'name count sources size modified bytes'
discranks=:;:'occ groups bytes'
DISCGHDR=:'Name';'Size';'Occurrences';'Catalogues';'Modified';'Logical size / where'
DISCSHDR=:'Catalogue';'Occurrences';'Groups';'Logical size';'Modified';'Availability';'Computer / recorded drive'
DISCOHDR=:'Name';'Catalogue';'Folder';'Size';'Modified'
DISCBUSY=:;:'discsrcall discscope disccats discavail discname discpath discext discmin discmax discfrom discto discmode discsort discdesc discsearch discclear discgroups discprev discnext discaddint discsources discrank discoccs discexplore discint discintremove discintclear'

DISCFORM=:0 :0
pc disc;pn "Drive Catalogue — Discover historical information";
bin v;
cc discintro static;cn "Find historical information in every catalogue, see which sources hold it and explore the directories around it. Nothing here needs the original drives.";
bin h;cc discscopelabel static;cn "Search in";cc discscope combobox;set discscope items "All registered catalogues" "Only the catalogues chosen in Catalogues...";set discscope select 0;set discscope sizepolicy expanding fixed;cc disccats button;cn "Catalogues...";cc discavail button;cn "Which sources are connected?";bin z;
cc discscopetext static;cn "Catalogues: reading the list";
bin h;cc discnamelabel static;cn "Filename contains";cc discname edit;cc discpathlabel static;cn "Path contains";cc discpath edit;cc discextlabel static;cn "Extension";maxwh 85 16777215;cc discext edit;bin z;
bin h;cc discsizelabel static;cn "Size (bytes) from";maxwh 110 16777215;cc discmin edit;cc discsizeto static;cn "to";maxwh 110 16777215;cc discmax edit;cc discfromlabel static;cn "Modified from (YYYY-MM-DD)";maxwh 110 16777215;cc discfrom edit;cc disctolabel static;cn "through";maxwh 110 16777215;cc discto edit;bin z;
bin h;cc discmodelabel static;cn "Show results";cc discmode combobox;set discmode items "Individual occurrences" "Grouped by filename" "Grouped by filename and exact size" "Grouped by filename, exact size and modified time" "Grouped by source catalogue";set discmode select 1;set discmode sizepolicy expanding fixed;cc discsortlabel static;cn "Order by";cc discsort combobox;set discsort items Filename Occurrences Catalogues Size Modified "Logical bytes";set discsort select 0;cc discdesc checkbox;cn "Descending";cc discsearch button;cn "Search";cc discclear button;cn "Clear filters";cc disccancel button;cn "Cancel";bin z;
minwh 900 44;cc disctotals editm readonly;
bin h;
splith;
bin v;
cc discglabel static;cn "Results";
minwh 520 150;cc discgroups table 0 6 selectrows;set discgroups sizepolicy expanding expanding;
bin h;cc discprev button;cn "Previous";cc discnext button;cn "Next";cc discpagelabel static;cn "";bin s;cc discaddint button;cn "Add to information of interest";bin z;
cc discoctext static;cn "Occurrences of the highlighted group";
minwh 520 110;cc discoccs table 0 5 selectrows;set discoccs sizepolicy expanding expanding;
bin h;cc discexplore button;cn "Explore this folder in the catalogue browser";bin s;bin z;
bin z;
splitsep;
bin v;
cc discslabel static;cn "Which catalogues hold it?";
bin h;cc discranklabel static;cn "Rank catalogues by";cc discrank combobox;set discrank items "Most matching occurrences" "Most information groups covered" "Most logical bytes";set discrank select 0;set discrank sizepolicy expanding fixed;cc discsrcall button;cn "Occurrences on all catalogues";bin z;
cc discranknote static;cn "";
minwh 480 130;cc discsources table 0 7 selectrows;set discsources sizepolicy expanding expanding;
minwh 480 40;cc discsrctext editm readonly;
cc discilabel static;cn "Information of interest (collected from any number of searches; the catalogues above are ranked by how much of it they hold)";
minwh 480 56;cc discint listbox;set discint sizepolicy expanding fixed;
bin h;cc discintremove button;cn "Remove selected";cc discintclear button;cn "Clear";bin s;bin z;
bin z;
splitend;
bin z;
bin h;cc dischelp button;cn "Help (F1)";bin s;cc discclose button;cn "Close";bin z;
cc discstatus static;cn "Enter what to look for and press Search.";
bin z;
)

NB. ---- helpers ----------------------------------------------------------------------------------------------------------------
discwin=:3 :0
wdisparent 'disc'
)
discset=:4 :0
if. discwin '' do.
 wd 'psel disc'
 wd 'set ',x,' text *',display y
 wd 'psel catalogue'
end.
i.0 0
)
discsetm=:4 :0
if. discwin '' do.
 t=.utf8 y
 t=.' ' (I.t e.(0 1 9 13 127){a.)}t
 wd 'psel disc'
 wd 'set ',x,' text *',t
 wd 'psel catalogue'
end.
i.0 0
)
discsay=:3 :0
'discstatus' discset y
)
discget=:3 :0
wd 'psel disc'
r=.dtb dltb wd 'get ',y,' text'
wd 'psel catalogue'
r
)
discidx=:3 :0
wd 'psel disc'
r=.{.(0".wd 'get ',y,' select'),_1
wd 'psel catalogue'
r
)
discchecked=:3 :0
wd 'psel disc'
r=.0".wd 'get ',y,' value'
wd 'psel catalogue'
r
)
discrow=:3 :0
NB. y: table control -> selected row or _1
wd 'psel disc'
state=.wd 'qd'
r=._1
NB. A table header event supplies header fields in place of its row field.
if. (<y) e. {."1 state do. r=.{.(0".y wdget state),_1 end.
wd 'psel catalogue'
r
)
discfilltable=:4 :0
NB. x: control;header cells   y: boxed matrix of cell texts (the window must be selected)
'ctrl hdr'=.x
n=.#hdr
hdrtext=.''
for_h. hdr do. hdrtext=.hdrtext,' "',(display >h),'"' end.
wd 'set ',ctrl,' shape ',(":#y),' ',":n
wd 'set ',ctrl,' hdr',hdrtext
wd 'set ',ctrl,' protect 1'
wd 'set ',ctrl,' data ',; (DEL,each display each ,y),each DEL
i.0 0
)
discfit=:4 :0
NB. x: table control   y: flex weights (one per column)
if. -.backendwd do. return. end.
if. -.active_catalogueqt_'' do. return. end.
wd 'psel disc'
newattach=.0
if. -.discattached do.
 ok=.1
 for_c. ;:'discgroups discsources discoccs' do.
  n=.>c
  cnt=.6
  if. n-:'discsources' do. cnt=.7 end.
  if. n-:'discoccs' do. cnt=.5 end.
  ok=.ok*.attach_catalogueqt_ n;(,cnt);ownhwnd 'Drive Catalogue — Discover historical information'
  makeinteractive_catalogueqt_ n
 end.
 discattached=:ok
 newattach=.ok
 if. ok do. discattachtries=:0 end.
end.
if. discattached do.
 if. newattach do. discsyncindicators'' end.
 fitcontents_catalogueqt_ x
 auto=.widths_catalogueqt_ x
 if. #auto do.
  cap=.auto<.FITCAP
  flex=.y
  minw=.((flex>0)*120<.cap)+(flex<:0)*cap
  view=.viewwidth_catalogueqt_ x
  w=.cap
  if. view>0 do. w=.fitwidths_catalogueqt_ cap;view;flex;minw end.
  setwidths_catalogueqt_ x;w
 end.
end.
wd 'psel catalogue'
i.0 0
)
discsetindicator=:4 :0
NB. The bridge expects the control, section and direction as three separate items.
setindicator_catalogueqt_ x;({.y);{:y
)
discsyncindicators=:3 :0
if. -.discattached do. i.0 0 return. end.
'discgroups' discsetindicator discgind
'discsources' discsetindicator discsind
'discoccs' discsetindicator discoind
i.0 0
)
discscopedbs=:3 :0
(0>.discidx 'discscope'){::'all';'chosen'
)

NB. ---- controls ---------------------------------------------------------------------------------------------------------------------
discenable=:3 :0
NB. y: 1 = no request running
if. -.discwin '' do. i.0 0 return. end.
wd 'psel disc'
for_c. DISCBUSY do. wd 'set ',(>c),' enable ',":y end.
wd 'set disccancel enable ',":-.y
if. y do.
 wd 'set discprev enable ',":discpage>0
 wd 'set discnext enable ',":(discpage+1)<discpages
 wd 'set discaddint enable ',":0<#discglist
 wd 'set discexplore enable ',":0<#discorow
 wd 'set discintremove enable ',":0<#discinterest
 wd 'set discintclear enable ',":0<#discinterest
 wd 'set discsrcall enable ',":0<#discslist
end.
wd 'psel catalogue'
i.0 0
)
discocc=:3 :0
discrow 'discoccs'
)
discintix=:3 :0
discidx 'discint'
)
discworkcontrols=:3 :0
if. 3=4!:0<'discenable' do. discenable y end.
i.0 0
)

NB. ---- requests ---------------------------------------------------------------------------------------------------------------------
discrequest=:4 :0
NB. x: operation (disc_<x> on the helper); y: boxed key;value pairs
if. busy do. i.0 0 return. end.
discpending=:'disc_',x
invpending=:'disc_',x
discwaiting=:1
'inv' request (<'op';'disc_',x),y
)
discqueue=:4 :0
NB. run a request as soon as the application is idle (replies chain without nesting request calls)
discq=:discq,<x;<y
i.0 0
)
discidle=:3 :0
if. busy+.-.discwin '' do. i.0 0 return. end.
if. #discq do.
 'op args'=.>{.discq
 discq=:}.discq
 if. op-:'focus' do. discfocusrun 1 else. op discrequest args end.
 i.0 0 return.
end.
if. #discdirty do.
 what=.discdirty
 discdirty=:''
 discfocuscheck what
end.
i.0 0
)

NB. ---- window -----------------------------------------------------------------------------------------------------------------------
discopen=:3 :0
if. busy do. i.0 0 return. end.
if. discwin '' do.
 wd 'psel disc;pshow;ptop;pactive'
 wd 'psel catalogue'
 i.0 0 return.
end.
wd 'psel catalogue'
rect=.wdqform''
wd DISCFORM
wd 'psel disc'
wd 'set disccancel enable 0'
pos=.(20+2{.rect),1200 800
wd 'pmove ',(":pos),';pshow'
wd 'psel catalogue'
discattached=:0
discattachtries=:0
discresults=:0
discgrp=:_1
discsrc=:_1
discinterest=:0$a:
discilab=:0$a:
disclastkey=:''
 discglist=:discslist=:discsdb=:discodb=:discorow=:discglabels=:discgkeys=:0$a:
 discgind=:0 0
 discsind=:1 1
 discoind=:_1 0
 discssort=:discosort=:_1
 discsdesc=:discodesc=:0
 discselkey=:_1
 discoccdbkeep=:''
 discoccrowkeep=:_1
 discpreservesort=:0
 discexplorepending=:0
discsetstate 0
'catalogues' discrequest 0$a:
i.0 0
)
discsetstate=:3 :0
NB. empty result tables
if. -.discwin '' do. i.0 0 return. end.
wd 'psel disc'
(('discgroups';<DISCGHDR) discfilltable (0,6)$a:)
(('discsources';<DISCSHDR) discfilltable (0,7)$a:)
(('discoccs';<DISCOHDR) discfilltable (0,5)$a:)
wd 'set discint items'
wd 'psel catalogue'
'discpagelabel' discset ''
'discsrctext' discsetm 'Search first: the catalogues holding the results are listed here.'
'discranknote' discset ''
'disctotals' discsetm 'No search yet.'
i.0 0
)
discclosewindow=:3 :0
if. discwin '' do. wd 'psel disc;pclose' end.
discattached=:0
discbackshown=:0
wd 'psel catalogue;set discback visible 0'
i.0 0
)
disc_close=:discclosewindow
disc_discclose_button=:discclosewindow
disc_f1_fkey=:3 :0
helpopen 'DISCOVERING HISTORICAL INFORMATION'
)
disc_dischelp_button=:disc_f1_fkey
catalogue_discshow_button=:discopen
disc_disccancel_button=:3 :0
catalogue_cancel_button''
)
catalogue_discback_button=:3 :0
if. discwin '' do. wd 'psel disc;pshow;ptop;pactive' end.
wd 'psel catalogue'
i.0 0
)

NB. ---- replies ---------------------------------------------------------------------------------------------------------------------
discprog=:3 :0
if. discwaiting do. discsay y end.
i.0 0
)
discfail=:3 :0
discwaiting=:0
discsay 'Stopped: ',400{.y
discenable 1
i.0 0
)
discregkey=:3 :0
NB. what a search depends on: which catalogues exist and which are chosen
k=.''
for_q. discreg do.
 f=.>q
 k=.k,(unhex >1{f),'|',(>5{f),'|',(>6{f),LF
end.
k
)
discscopeline=:3 :0
n=.#discreg
ok=.ch=.0
for_q. discreg do.
 f=.>q
 ok=.ok+('ok'-:>5{f)
 ch=.ch+((,'1')-:>6{f)
end.
'discscopetext' discset 'Catalogues registered: ',(":n),' (',(":ok),' available); ',(":ch),' chosen in Catalogues.... Availability is only known after "Which sources are connected?".',discstale#'  The catalogue list changed since the last search: press Search to update the results.'
i.0 0
)
discgroupsshow=:3 :0
NB. y: Q lines of the reply
g=.0$a:
disc2=.(0,6)$a:
discglist=:0$a:
discglabels=:0$a:
 discgkeys=:0$a:
for_q. y do.
 f=.>q
 if. (<,'G')-:1{f do.
  discglist=:discglist,<0".>2{f
  discglabels=:discglabels,<(unhex >3{f),'  (',(>5{f),' occurrence(s), ',(>6{f),' catalogue(s))'
   discgkeys=:discgkeys,<0".>9{f
  disc2=.disc2,(unhex each 3 4{f),(5 6{f),(unhex each 7 8{f)
 end.
end.
wd 'psel disc'
(('discgroups';<DISCGHDR) discfilltable disc2)
 pick=.discglist i.<discgrp
 if. pick<#discglist do. wd 'set discgroups select ',(":pick),' 0' end.
wd 'psel catalogue'
'discgroups' discfit 3 0 0 0 0 1
i.0 0
)
discsourcesshow=:3 :0
disc2=.(0,7)$a:
discslist=:0$a:
discsdb=:0$a:
discorow=:0$a:
discodb=:0$a:
occ2=.(0,5)$a:
for_q. y do.
 f=.>q
 if. (<,'S')-:1{f do.
  discslist=:discslist,<0".>2{f
  discsdb=:discsdb,<unhex >10{f
  disc2=.disc2,(<unhex >3{f),(5 6{f),(unhex each 7 8 9 4{f)
 elseif. (<,'O')-:1{f do.
  discodb=:discodb,<unhex >2{f
  discorow=:discorow,<0".>3{f
  occ2=.occ2,unhex each 4 5 6 7 8{f
 end.
end.
wd 'psel disc'
(('discsources';<DISCSHDR) discfilltable disc2)
(('discoccs';<DISCOHDR) discfilltable occ2)
pick=.discslist i. <discsrc
if. (discsrc>:0)*.pick<#discslist do. wd 'set discsources select ',(":pick),' 0' end.
 opick=.#discorow
 for_i. i.#discorow do.
  if. (discoccrowkeep=>i{discorow)*.(discoccdbkeep-:>i{discodb) do. opick=.i break. end.
 end.
 if. opick<#discorow do.
  wd 'set discoccs select ',(":opick),' 0'
 else.
  discoccdbkeep=:''
  discoccrowkeep=:_1
 end.
wd 'psel catalogue'
'discsources' discfit 3 0 0 0 0 2 2
'discoccs' discfit 2 1 3 0 0
i.0 0
)
discapplymaps=:3 :0
old=.new=.0$a:
for_q. y do.
 f=.>q
 if. (<,'M')-:1{f do.
  old=.old,<0".>2{f
  new=.new,<0".>3{f
 end.
end.
if. #old do.
 if. discselkey>:0 do.
  i=.old i.<discselkey
  if. i<#old do. discgrp=:>i{new end.
 end.
 for_i. i.#discinterestkeys do.
  j=.old i.i{discinterestkeys
  if. j<#old do. discinterest=:(j{new) i}discinterest end.
 end.
end.
i.0 0
)
discranknotefor=:3 :0
if. 0=#discinterest do.
 if. discgrp>:0 do. 'This group alone: the catalogue with the most copies often holds the most related material around them.'
 else. 'All results: the catalogue with the most matching occurrences is a good place to explore first.' end.
else.
 'Information of interest: choose "Most information groups covered" to see which catalogue holds the most of what you collected.'
end.
)
discreply=:3 :0
'texts nums rows ulines qlines'=.y
discwaiting=:0
op=.discpending
if. op-:'disc_catalogues' do.
 discreg=:qlines
 key=.discregkey ''
 if. discsetkey do.
  discsearchkey=:key
  discstale=:0
 elseif. discresults*.0<#discsearchkey do.
  discstale=:-.key-:discsearchkey
 end.
 discscopeline''
 discenable 1
 if. -.discquiet+.discsetkey do. discsay 'Ready. Enter what to look for and press Search.' end.
 discquiet=:0
 discsetkey=:0
 i.0 0 return.
end.
if. op-:'disc_avail' do.
 discsay 'message' msget texts
 'catalogues' discqueue 0$a:
 'focus' discqueue 0$a:
 i.0 0 return.
end.
if. (<op) e. 'disc_search';'disc_groups' do.
 discpage=:0".'page' msget nums
 discpages=:0".'pages' msget nums
 discresults=:1
 'disctotals' discsetm ('totaltext' msget texts),LF,'tookline' msget texts
  if. discpreservesort do. discapplymaps qlines end.
 discgroupsshow qlines
 'discpagelabel' discset 'Page ',(":discpage+1),' of ',":discpages
 if. (op-:'disc_search')+.discclearint do.
  discclearint=:0
  discinterest=:0$a:
  discilab=:0$a:
  wd 'psel disc;set discint items'
  wd 'psel catalogue'
 end.
  if. -.discpreservesort do.
   discgrp=:_1
   discsrc=:_1
  end.
  discpreservesort=:0
 disclastkey=:''
 discsay (":0".'groups' msget nums),' group(s). Highlight a group to see where it is; click a catalogue to see its occurrences; double-click an occurrence to explore its folder.'
 discenable 1
 if. op-:'disc_search' do.
  discsetkey=:1
  'catalogues' discqueue 0$a:
 end.
 'focus' discqueue 0$a:
 i.0 0 return.
end.
if. op-:'disc_focus' do.
 discsourcesshow qlines
 'discsrctext' discsetm ('sourcetext' msget texts),LF,'occtext' msget texts
 'discoctext' discset 'occtext' msget texts
 'discranknote' discset discranknotefor ''
 discsay 'Showing where this information is. Click a catalogue to list only its occurrences; double-click an occurrence to explore its folder.'
 discenable 1
 i.0 0 return.
end.
discenable 1
i.0 0
)

NB. ---- search ---------------------------------------------------------------------------------------------------------------------
discsearchrun=:3 :0
if. busy do. i.0 0 return. end.
discstale=:0
discsay 'Searching the catalogues'' browser indexes; no drive is read.'
discgrp=:_1
discsrc=:_1
'search' discrequest discqueryargs ''
)
discqueryargs=:3 :0
mode=.(discidx 'discmode'){discmodes
sort=.(discidx 'discsort'){discsorts
scope=.discscopedbs ''
(<'scope';>scope),(<'name';discget 'discname'),(<'path';discget 'discpath'),(<'extension';discget 'discext'),(<'low';discget 'discmin'),(<'high';discget 'discmax'),(<'start';discget 'discfrom'),(<'finish';discget 'discto'),(<'mode';>mode),(<'sort';>sort),(<'desc';":discchecked 'discdesc'),<'hide';'0'
)
disc_discsearch_button=:discsearchrun
disc_discclear_button=:3 :0
for_c. ;:'discname discpath discext discmin discmax discfrom discto' do. (>c) discset '' end.
wd 'psel disc;set discdesc value 0;set discmode select 1;set discsort select 0;set discscope select 0'
wd 'psel catalogue'
discsay 'Filters cleared. The results shown are those of the last search.'
i.0 0
)
disc_disccats_button=:3 :0
cselopen''
)
disc_discavail_button=:3 :0
discsay 'Looking at connected drives (volume identity only; no file is read)'
'avail' discrequest 0$a:
)
discregroup=:3 :0
if. busy+.-.discresults do. i.0 0 return. end.
discsay 'Regrouping in J (the information of interest is cleared because the groups change)'
discclearint=:1
'groups' discrequest (<'mode';>(discidx 'discmode'){discmodes),(<'sort';>(discidx 'discsort'){discsorts),(<'desc';":discchecked 'discdesc'),<'page';'0'
)
disc_discmode_select=:discregroup
discselectedkey=:3 :0
r=.discrow 'discgroups'
if. (r<0)+.r>:#discgkeys do. _1 else. >r{discgkeys end.
)
discgroupsort=:3 :0
if. busy+.-.discresults do. i.0 0 return. end.
disckeepocc''
discgind=.((discidx 'discsort'){0 2 3 1 4 5),discchecked 'discdesc'
if. discattached do.
 wd 'psel disc'
 'discgroups' discsetindicator discgind
 wd 'psel catalogue'
end.
discselkey=:discselectedkey''
keep=.~.discinterestkeys,((discselkey>:0)#<discselkey)
list=.}.;',',each ":each keep
discpreservesort=:1
discsay 'Sorting all grouped results; the highlighted information and source context will be retained.'
'groups' discrequest (<'sort';>(discidx 'discsort'){discsorts),(<'desc';":discchecked 'discdesc'),(<'keep';list),<'selected';":discselkey
)
disc_discsort_select=:discgroupsort
disc_discdesc_button=:discgroupsort
discpagego=:3 :0
if. busy+.-.discresults do. i.0 0 return. end.
'groups' discrequest (<'page';":y)
)
disc_discprev_button=:3 :0
discpagego 0>.discpage-1
)
disc_discnext_button=:3 :0
discpagego discpage+1
)

NB. ---- focus: which catalogues hold what is highlighted or collected -------------------------------------------------------------------
discgroupnumber=:3 :0
r=.discrow 'discgroups'
if. (r<0)+.r>:#discglist do. _1 else. >r{discglist end.
)
discsourceindex=:3 :0
r=.discrow 'discsources'
if. (r<0)+.r>:#discslist do. _1 else. >r{discslist end.
)
discfocuscheck=:3 :0
NB. read what is highlighted; request a new focus only when it changed
if. -.discresults do. i.0 0 return. end.
if. y-:'g' do.
 g=.discgroupnumber ''
 if. -.g-:discgrp do.
  discgrp=:g
  discsrc=:_1
 end.
end.
if. y-:'s' do.
 s=.discsourceindex ''
 if. s>:0 do. discsrc=:s end.
end.
discfocusrun 0
)
discfocusrun=:3 :0
NB. y: 1 = send even if nothing changed
if. busy do. i.0 0 return. end.
rank=.>(0>.discidx 'discrank'){discranks
hl=.(discgrp>:0)#discgrp
sourcegroups=.(0<#discinterest){::(hl;(;discinterest))
occgroups=.(discgrp>:0){::(sourcegroups;discgrp)
list=.}.;',',each ":each sourcegroups
olist=.}.;',',each ":each occgroups
 key=.rank,'|',list,'|',olist,'|',(":discsrc),'|',":discssort,discsdesc,discosort,discodesc
if. (y=0)*.key-:disclastkey do. i.0 0 return. end.
disclastkey=:key
 'focus' discrequest (<'groups';list),(<'occgroups';olist),(<'rank';rank),(<'source';(discsrc<0){::(":discsrc);'-1'),(<'source_sort';":discssort),(<'source_desc';":discsdesc),(<'occurrence_sort';":discosort),<'occurrence_desc';":discodesc
)
disc_discgroups_mbldown=:3 :0
discdirty=:'g'
i.0 0
)
disc_discgroups_mark=:disc_discgroups_mbldown
disc_discgroups_mbldbl=:3 :0
discgrp=:discgroupnumber ''
disc_discaddint_button ''
)
disc_discsources_mbldown=:3 :0
discdirty=:'s'
i.0 0
)
disc_discsources_mark=:disc_discsources_mbldown
disc_discoccs_mbldown=:3 :0
disckeepocc''
discenable -.busy
i.0 0
)
disc_discoccs_mark=:disc_discoccs_mbldown
disckeepocc=:3 :0
r=.discocc''
if. (r>:0)*.r<#discorow do.
 discoccdbkeep=:>r{discodb
 discoccrowkeep=:>r{discorow
else.
 discoccdbkeep=:''
 discoccrowkeep=:_1
end.
i.0 0
)
disc_discsrcall_button=:3 :0
discsrc=:_1
discfocusrun 1
)
disc_discrank_select=:3 :0
rank=.0>.discidx 'discrank'
discsind=.(rank{1 2 3),1
discssort=:_1
if. discattached do.
 wd 'psel disc'
 'discsources' discsetindicator discsind
 wd 'psel catalogue'
end.
if. discresults do. discfocusrun 1 end.
i.0 0
)

NB. The Discovery tables use the same verified Qt sort indicators as the catalogue browser.  The grouped table
NB. reorders the complete result in J; the two detail tables reorder the complete displayed focus result in the helper.
discpollheaders=:3 :0
if. -.discwin'' do. i.0 0 return. end.
if. (-.discattached)*.discresults*.discattachtries<5 do.
 discattachtries=:>:discattachtries
 'discgroups' discfit 3 0 0 0 0 1
end.
if. -.discattached do. i.0 0 return. end.
if. -.active_catalogueqt_'' do.
 discattached=:0
 i.0 0 return.
end.
wd 'psel disc'
cur=.getindicator_catalogueqt_ 'discgroups'
if. cur -.@-: discgind do.
 if. busy do. 'discgroups' discsetindicator discgind
 else.
  discgind=:cur
  wd 'set discsort select ',":(0 3 1 2 4 5){~{.cur
  wd 'set discdesc value ',":{:cur
  wd 'psel catalogue'
  discgroupsort''
  wd 'psel disc'
 end.
end.
cur=.getindicator_catalogueqt_ 'discsources'
if. cur -.@-: discsind do.
 if. busy do. 'discsources' discsetindicator discsind
 else.
  discsind=:cur
  discssort=:{.cur
  discsdesc=:{:cur
  wd 'psel catalogue'
  disckeepocc''
  discfocusrun 1
  wd 'psel disc'
 end.
end.
cur=.getindicator_catalogueqt_ 'discoccs'
if. cur -.@-: discoind do.
 if. busy do. 'discoccs' discsetindicator discoind
 else.
  discoind=:cur
  discosort=:{.cur
  discodesc=:{:cur
  wd 'psel catalogue'
  NB. The header event has no row field. Use the identity saved by the last row event.
  discfocusrun 1
  wd 'psel disc'
 end.
end.
wd 'psel catalogue'
i.0 0
)
disc_discgroups_hdrclick=:discpollheaders
disc_discsources_hdrclick=:discpollheaders
disc_discoccs_hdrclick=:discpollheaders

NB. ---- information of interest -------------------------------------------------------------------------------------------------------
disc_discaddint_button=:3 :0
g=.discgroupnumber ''
if. g<0 do. discsay 'Highlight a group in the results first.' return. end.
if. (<g)e.discinterest do. discsay 'That information is already in the list.' return. end.
r=.discrow 'discgroups'
discinterest=:discinterest,<g
 discinterestkeys=:discinterestkeys,r{discgkeys
discilab=:discilab,r{discglabels
wd 'psel disc'
wd 'set discint items ',; (DEL,each display each discilab),each DEL
wd 'psel catalogue'
if. 2<:#discinterest do. wd 'psel disc;set discrank select 1' end.
wd 'psel catalogue'
discsay 'Added. The catalogues are now ranked by what they hold of the ',(":#discinterest),' item(s) of interest.'
discgrp=:_1
discfocusrun 1
)
disc_discintremove_button=:3 :0
i=.discintix ''
if. (i<0)+.i>:#discinterest do. discsay 'Select an item of the list first.' return. end.
discinterest=:(<<<i){discinterest
 discinterestkeys=:(<<<i){discinterestkeys
discilab=:(<<<i){discilab
wd 'psel disc'
if. #discilab do. wd 'set discint items ',; (DEL,each display each discilab),each DEL else. wd 'set discint items' end.
wd 'psel catalogue'
discfocusrun 1
)
disc_discintclear_button=:3 :0
discinterest=:0$a:
 discinterestkeys=:0$a:
discilab=:0$a:
wd 'psel disc;set discint items;set discrank select 0'
wd 'psel catalogue'
discfocusrun 1
)
disc_discint_select=:3 :0
discenable -.busy
i.0 0
)

NB. ---- exploring the historical directory ------------------------------------------------------------------------------------------------
disctransferfilters=:3 :0
name=.discget 'discname'
extension=.discget 'discext'
path=.discget 'discpath'
low=.discget 'discmin'
high=.discget 'discmax'
start=.discget 'discfrom'
finish=.discget 'discto'
wd 'psel catalogue'
'name' settext name
'extension' settext extension
'pathfilter' settext path
'minsize' settext low
'maxsize' settext high
if. #start do. wd 'set start value ',":0".start-.'-' end.
if. #finish do. wd 'set finish value ',":0".finish-.'-' end.
wd 'set usefrom value ',":0<#start
wd 'set useto value ',":0<#finish
wd 'set state select 0;set hide value 0;set recursive value 0'
i.0 0
)
disc_discexplore_button=:3 :0
if. busy do. i.0 0 return. end.
r=.discocc ''
if. (r<0)+.r>:#discorow do. discsay 'Select an occurrence in the list first.' return. end.
db=.>r{discodb
rid=.>r{discorow
wd 'psel catalogue;set viewmode select 0'
setcrossmode 0
if. 3=4!:0<'invdrillclear' do. invdrillclear'' end.
disctransferfilters''
start=.filterdate 'start';'usefrom'
finish=.filterdate 'finish';'useto'
descending=.0".wd 'get descending value'
msloc=:rid;(get 'sort');descending;(get 'name');(get 'extension');(get 'pathfilter');(get 'minsize');(get 'maxsize');start;finish;'';'0'
discexplorepending=:1
opendatabase db
wd 'psel catalogue;set discback visible 1;pshow;ptop;pactive'
discbackshown=:1
'status' settext 'Exploring the directory of the selected occurrence. "Back to Discovery" returns to the results exactly as you left them. No original drive is read.'
i.0 0
)
disc_discoccs_mbldbl=:disc_discexplore_button
